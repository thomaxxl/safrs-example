"""Import only the audited fictional export into two independent demo clients."""
import gzip, json, hashlib, re
from pathlib import Path
from argon2 import PasswordHasher
from sqlalchemy import select, text
from db import engine
from practice import add_practice_periods
from models import Base, Role, UserProfile, Client, AccountantAssignment, Account, Task, DemoMeta

fixtures = Path(__file__).resolve().parents[1] / "fixtures"

def load():
    Base.metadata.create_all(engine)
    with engine.begin() as c:
        # create_all does not add constraints to a pre-existing SQLite table.
        c.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_accountant_client ON AccountantAssignment(accountant_id,client_id)"))
        if c.execute(select(Role.id).limit(1)).first():
            if not c.execute(select(DemoMeta.id)).first():
                # Upgrade the session-created v1 synthetic seed without resetting
                # its accounts, assignments, comments or review work.
                from models import Period
                for row in c.execute(select(Period.id,Period.metrics).where(Period.client_id=="sandbox")).all():
                    metrics=json.loads(row.metrics)
                    for key in ("incomeOpen","costsOpen"):
                        for entry in metrics.get(key) or []:
                            entry["id"]=str(int(entry["id"])+1000000)
                    c.execute(Period.__table__.update().where(Period.id==row.id).values(metrics=json.dumps(metrics)))
                c.execute(DemoMeta.__table__.insert().values(id=1,version=2))
            if c.scalar(select(DemoMeta.version).where(DemoMeta.id == 1)) == 2:
                add_practice_periods(c)
                c.execute(DemoMeta.__table__.update().where(DemoMeta.id == 1).values(version=3))
            return
        source = json.loads(gzip.decompress((fixtures / "accounting.json.gz").read_bytes()))
        if source.get("synthetic") is not True: raise RuntimeError("Synthetic fixture required")
        c.execute(Role.__table__.insert(), [{"id":r,"name":r.title()} for r in ("admin","accountant","user")])
        users = [("admin","Demo administrator","admin","DemoAdmin!2026"),
                 ("accountant","Alex · accountant","accountant","DemoAccountant!2026"),
                 ("accountant2","Sam · accountant","accountant","DemoAccountant!2026"),
                 ("client","ACME client","user","DemoClient!2026"),
                 ("client2","Sandbox client","user","DemoClient!2026")]
        ids={row["id"] for row in source["tables"]["Item"]}
        if ids & {id+1000000 for id in ids} or max(ids)+1000000 >= 2**53:
            raise RuntimeError("Synthetic client identifiers must remain disjoint and JS-safe")
        hasher = PasswordHasher()
        for uid,name,role,password in users:
            c.execute(UserProfile.__table__.insert().values(id=uid,username=uid,name=name,role_id=role))
            c.execute(Account.__table__.insert().values(user_id=uid,password_hash=hasher.hash(password),version=1,active=True))
        c.execute(Client.__table__.insert(), [{"id":"acme","name":"ACME Freelance BV · fictional","owner_id":"client"},
                                             {"id":"sandbox","name":"ACME Sandbox B · independent copy","owner_id":"client2"}])
        for index,cid in enumerate(("acme","sandbox")):
            offset = index * 1000000
            codes = {r["code"]: re.sub(r"-[a-f0-9]+$", "-"+hashlib.sha256((cid+r["code"]).encode()).hexdigest()[:16], r["code"]) for r in source["tables"]["Item"]}
            def remap_text(value):
                if isinstance(value,str):
                    # Snapshot details and metrics can refer to stable record codes.
                    return re.sub(r"(?:DOC|BANK|VISA|ACT|FIND)-[a-f0-9]+", lambda m:codes.get(m[0],m[0]),value)
                if isinstance(value,list): return [remap_text(v) for v in value]
                if isinstance(value,dict): return {k:remap_text(v) for k,v in value.items()}
                return value
            for name in ("Period","Item","Supplier","Detail","Comment","MatchSuggestion","links","matched_documents","candidate_documents","movement_links","supplier_items"):
                rows=[]
                for original in source["tables"][name]:
                    row=remap_text(original)
                    if name in {"Period","Item","Detail"}: row["id"] += offset
                    if "period_id" in row: row["period_id"] += offset
                    for fk in ("finding","document","transaction_id","target_id","document_id","item_id"):
                        if fk in row: row[fk] += offset
                    if name == "Supplier": row["id"] = cid+":"+row["id"]
                    if "supplier_id" in row: row["supplier_id"] = cid+":"+row["supplier_id"]
                    if name in {"Period","Comment"}: row["client_id"]=cid
                    if name == "Period":
                        row["private"]=False
                        row["run"]="synthetic-"+row["label"]
                        metrics=json.loads(row["metrics"])
                        for key in ("incomeOpen","costsOpen"):
                            for entry in metrics.get(key) or []:
                                entry["id"]=str(int(entry["id"])+offset)
                        row["metrics"]=json.dumps(metrics,ensure_ascii=False)
                        if index: row["company"]="ACME Sandbox B"
                    rows.append(row)
                if rows: c.execute(Base.metadata.tables[name].insert(),rows)
            c.execute(AccountantAssignment.__table__.insert().values(id=cid+"-accountant",client_id=cid,accountant_id="accountant"+str(index+1) if index else "accountant"))
            c.execute(Task.__table__.insert(), [dict(id=cid+"-review",client_id=cid,title="Review annual accounting",status="open",version=0,parent_id=None),
                                               dict(id=cid+"-bank",client_id=cid,title="Reconcile bank evidence",status="in_progress",version=0,parent_id=cid+"-review")])

        add_practice_periods(c)
        c.execute(DemoMeta.__table__.insert().values(id=1,version=3))
