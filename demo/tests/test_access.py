"""Synthetic end-to-end authorization and workflow tests for each API adapter."""
import os, tempfile, shutil, json, base64, io, zipfile, re
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
state=tempfile.mkdtemp(prefix="folio-test-")
os.environ["DEMO_STATE"]=state
os.environ["DEMO_ORIGIN"]="http://testserver"
from app import app
import auth
from db import engine
from sqlalchemy import select
from models import Account, Item, Period, Task, AccountantAssignment

@pytest.fixture(scope="session",autouse=True)
def cleanup():
    yield
    engine.dispose();shutil.rmtree(state)

@pytest.fixture
def client():
    with TestClient(app,raise_server_exceptions=False) as c:
        c.headers.update({"Origin":"http://testserver","X-Folio-Client":"review"})
        yield c

def login(c,user="accountant"):
    password="DemoAdmin!2026" if user=="admin" else "DemoAccountant!2026" if user.startswith("accountant") else "DemoClient!2026"
    r=c.post("/auth/login",json={"username":user,"password":password,"remember":True})
    assert r.status_code==200,r.text
    c.headers["X-CSRF-Token"]=r.json()["csrf_token"]
    return r.json()

def rpc(c,resource,id,action,args=None,method="POST"):
    return c.request(method,f"/api/{resource}/{id}/{action}",json={"meta":{"args":args or {}}} if method!="GET" else None,headers={"Content-Type":"application/vnd.api+json","Accept":"application/vnd.api+json"})

def mutation(c,method,path,type,attrs=None,id=None,rels=None):
    data={"type":type}
    if attrs is not None:data["attributes"]=attrs
    if id is not None:data["id"]=str(id)
    if rels is not None:data["relationships"]=rels
    return c.request(method,path,json={"data":data},headers={"Content-Type":"application/vnd.api+json","Accept":"application/vnd.api+json"})

def owned_id(cid="acme",category=None):
    with engine.connect() as c:
        q=select(Item.id).join(Period,Period.id==Item.period_id).where(Period.client_id==cid)
        if category:q=q.where(Item.category==category)
        return c.execute(q.order_by(Item.id).limit(1)).scalar_one()

def test_unauthenticated(client):
    for path in ("/api/Period/","/api/Task/","/api/","/api/swagger.json","/api/swagger.html","/jsonapi.json","/ui/admin/admin.yaml","/docs"):
        assert client.get(path).status_code==401
    assert client.get("/auth/session").json()=={"authenticated":False}

@pytest.mark.parametrize("user,expected",[("admin",{"acme","sandbox"}),("accountant",{"acme"}),("accountant2",{"sandbox"}),("client",{"acme"}),("client2",{"sandbox"})])
def test_roles_and_scoped_counts(client,user,expected):
    s=login(client,user);assert {x["id"] for x in s["clients"]}==expected
    r=client.get("/api/Period/?include=client&page[limit]=2")
    assert r.status_code==200,r.text
    doc=r.json();assert len(doc["data"])==2
    assert all(x["attributes"]["client_id"] in expected for x in doc["data"])
    assert doc["meta"]["count"] == (17 + 1) * len(expected)
    # Keep the original snapshot count exact, separately from practice data.
    periods = client.get("/api/Period/?fields[Period]=client_id,run&page[limit]=100").json()["data"]
    assert {r["attributes"]["client_id"] for r in periods} == expected
    for cid in expected:
        runs = [r["attributes"]["run"] for r in periods if r["attributes"]["client_id"] == cid]
        assert sum(name.startswith("synthetic-") for name in runs) == 17
        assert runs.count("practice-reconciliation") == 1
    r=client.get("/api/Client/?include=owner");assert r.status_code==200,r.text
    assert {x["id"] for x in r.json()["data"]}==expected
    assert "password_hash" not in r.text and "_account" not in r.text

@pytest.mark.parametrize("resource",["Item","Document","Detail"])
def test_guessed_ids_denied(client,resource):
    login(client)
    foreign=owned_id("sandbox","document")
    r=client.get(f"/api/{resource}/{foreign}/")
    assert r.status_code in (403,404),r.text
    assert "ACME Sandbox" not in r.text

@pytest.mark.parametrize("action,args",[("annotate",{"mark":"reviewed","note":"attack","version":0}),("correct",{"edit":{"version":0,"values":{"merchant":"attack"}}}),("add_comment",{"body":"attack"}),("accept_match",{"movement":"1"})])
def test_cross_client_rpcs_denied(client,action,args):
    login(client)
    r=rpc(client,"Item",owned_id("sandbox","document"),action,args)
    assert r.status_code in (403,404),r.text

def test_foreign_preview_and_period_note_denied(client):
    login(client)
    assert rpc(client,"Item",owned_id("sandbox","document"),"preview",method="GET").status_code in (403,404)
    assert rpc(client,"Period",1000001,"profile_notes",method="GET").status_code in (403,404)
    assert rpc(client,"Period",1000001,"store_note",{"note":{"scope":"company","target":"","body":"attack","version":0}}).status_code in (403,404)

@pytest.mark.parametrize("user",["client","accountant"])
def test_review_cas_and_rollback(client,user):
    login(client,user);id=owned_id("acme","document")
    before=client.get(f"/api/Item/{id}/").json()["data"]["attributes"]
    v=before["version"]
    r=rpc(client,"Item",id,"annotate",dict(mark="reviewed",note="Synthetic review",version=v));assert r.status_code==200,r.text
    stale=rpc(client,"Item",id,"annotate",dict(mark="flagged",note="stale",version=v));assert stale.status_code==409,stale.text
    after=client.get(f"/api/Item/{id}/").json()["data"]["attributes"]
    assert after["version"]==v+1 and after["mark"]=="reviewed" and after["note"]=="Synthetic review"
    assert rpc(client,"Item",id,"annotate",dict(mark="invalid",note="",version=v+1)).status_code in (400,422)

@pytest.mark.parametrize("user",["client","accountant"])
def test_task_crud_relationships_and_computed(client,user):
    login(client,user)
    r=mutation(client,"POST","/api/Task/","Task",dict(title="Synthetic test work",client_id="acme",status="open",parent_id="acme-review"));assert r.status_code==201,r.text
    id=r.json()["data"]["id"]
    r=client.get(f"/api/Task/{id}/?include=parent.children.client");assert r.status_code==200,r.text
    assert "Synthetic test work" in r.json()["data"]["attributes"]["summary"]
    assert all(i["attributes"].get("client_id","acme")=="acme" for i in r.json().get("included",[]))
    r=mutation(client,"PATCH",f"/api/Task/{id}/","Task",{"status":"in_progress"},id);assert r.status_code==200,r.text
    r=client.patch(f"/api/Task/{id}/parent",json={"data":None},headers={"Content-Type":"application/vnd.api+json"});assert r.status_code in (200,204),r.text
    assert client.get(f"/api/Task/{id}/").json()["data"]["attributes"]["parent_id"] is None
    r=client.patch(f"/api/Task/{id}/parent",json={"data":{"type":"Task","id":"acme-review"}},headers={"Content-Type":"application/vnd.api+json"});assert r.status_code in (200,204),r.text
    assert client.get(f"/api/Task/{id}/").json()["data"]["attributes"]["parent_id"]=="acme-review"
    r=rpc(client,"Task",id,"complete",{"version":0});assert r.status_code==200,r.text
    assert rpc(client,"Task",id,"complete",{"version":0}).status_code==409
    assert client.delete(f"/api/Task/{id}/").status_code in (200,204)
    assert client.get(f"/api/Task/{id}/").status_code==404

def test_task_foreign_create_and_move_denied(client):
    login(client)
    r=mutation(client,"POST","/api/Task/","Task",dict(title="attack",client_id="sandbox",status="open"));assert r.status_code in (403,404),r.text
    r=mutation(client,"PATCH","/api/Task/acme-review/","Task",{"client_id":"sandbox"},"acme-review");assert r.status_code in (403,404),r.text
    assert client.get("/api/Task/acme-review/").json()["data"]["attributes"]["client_id"]=="acme"
    r=mutation(client,"PATCH","/api/Task/acme-review/","Task",{"title":"attack","parent_id":"sandbox-review"},"acme-review");assert r.status_code in (403,404),r.text
    assert client.get("/api/Task/acme-review/").json()["data"]["attributes"]["title"]=="Review annual accounting"

def test_nested_includes_sort_filter_sparse(client):
    login(client)
    for path in ("Document/?include=period.client,suppliers&page[limit]=2&page[offset]=1", "Task/?include=children.children.client&sort=-title&page[limit]=1", "Task/?filter[status]=open&fields[Task]=title,status,client_id&page[limit]=1"):
        r=client.get("/api/"+path);assert r.status_code==200,r.text
        for obj in r.json().get("included",[])+r.json()["data"]:
            if "client_id" in obj["attributes"]: assert obj["attributes"]["client_id"]=="acme"

@pytest.mark.parametrize("query",["page[limit]=bad","page[offset]=-1","sort=nonexistent","include=not_a_relationship"])
def test_invalid_query_not_500(client,query):
    login(client)
    r=client.get("/api/Task/?"+query)
    if query.startswith("page["):
        # SAFRS preserves the established page fallback/clamping contract.
        baseline=client.get("/api/Task/")
        assert r.status_code==baseline.status_code==200,r.text
        assert r.json()["data"]==baseline.json()["data"]
        assert r.json()["meta"]==baseline.json()["meta"]
        assert all(row["attributes"]["client_id"]=="acme" for row in r.json()["data"])
    else:
        assert 400<=r.status_code<500,r.text

def test_csrf_origin_and_logout(client):
    login(client)
    token=client.headers.pop("X-CSRF-Token")
    assert client.post("/auth/logout",json={}).status_code==403
    client.headers["X-CSRF-Token"]=token
    assert client.post("/auth/logout",json={},headers={"Origin":"https://evil.example"}).status_code==403
    assert client.get("/api/Task/",headers={"Sec-Fetch-Site":"same-site"}).status_code==403
    access=client.cookies.get(auth.ACCESS);refresh=client.cookies.get(auth.REFRESH)
    assert client.post("/auth/logout",json={}).status_code==200
    client.cookies.set(auth.ACCESS,access);client.cookies.set(auth.REFRESH,refresh)
    assert client.get("/api/Task/").status_code==401

def test_session_cookies_and_secret_schema(client):
    login(client)
    r=client.get("/jsonapi.json");assert r.status_code==200,r.text
    assert "password_hash" not in r.text
    schema=r.json()
    if schema.get("swagger")=="2.0":
        assert schema["host"]=="testserver" and schema["basePath"]=="/api" and schema["schemes"]==["http"]
    assert not any(path.lower().startswith(("/api/_account","/_account","/api/_review_state","/_review_state")) for path in schema["paths"])
    definitions=schema.get("definitions",schema.get("components",{}).get("schemas",{}))
    assert not any(name.lower() in {"account","_account","reviewstate","_review_state"} for name in definitions)
    assert client.get("/api/_account/").status_code in (404,405)
    assert client.get("/ui/admin/admin.yaml").status_code==200
    r=client.post("/auth/login",json={"username":"client","password":"DemoClient!2026","remember":True})
    assert all("HttpOnly" in v and "SameSite=lax" in v for v in r.headers.get_list("set-cookie"))
    assert "password_hash" not in r.text

def test_regular_admin_actions_rejected(client):
    login(client,"client")
    r=mutation(client,"POST","/api/Client/","Client",{"name":"attack","owner_id":"client"});assert r.status_code==403,r.text
    r=mutation(client,"PATCH","/api/UserProfile/client/","UserProfile",{"role_id":"admin"},"client");assert r.status_code==403,r.text
    r=client.post("/api/UserProfile/provision",json={"meta":{"args":{"username":"attack","name":"attack","password":"ExamplePassword123","role":"admin"}}},headers={"Content-Type":"application/vnd.api+json"});assert r.status_code==403,r.text

def test_admin_client_switch_and_revocation(client):
    login(client,"admin")
    r=client.post("/auth/client",json={"client_id":"sandbox"});assert r.status_code==200,r.text
    client.headers["X-CSRF-Token"]=r.json()["csrf_token"]
    r=client.get("/api/Period/");assert r.status_code==200,r.text
    assert {x["attributes"]["client_id"] for x in r.json()["data"]}=={"sandbox"}
    assert client.get(f"/api/Item/{owned_id('acme')}/").status_code in (403,404)
    r=client.post("/auth/client",json={"client_id":None});assert r.status_code==200,r.text
    client.headers["X-CSRF-Token"]=r.json()["csrf_token"]
    with TestClient(app,raise_server_exceptions=False) as other:
        other.headers.update({"Origin":"http://testserver","X-Folio-Client":"review"});login(other,"accountant2")
        r=client.delete("/api/AccountantAssignment/sandbox-accountant/");assert r.status_code in (200,204),r.text
        r=other.get("/api/Period/");assert r.status_code==200,r.text
        assert r.json()["data"]==[] and r.json()["meta"]["count"]==0
    r=mutation(client,"POST","/api/AccountantAssignment/","AccountantAssignment",{"accountant_id":"accountant2","client_id":"sandbox"});assert r.status_code==201,r.text
    # Restore a stable fixture identifier for repeatable test processes.
    with engine.begin() as c:
        c.execute(AccountantAssignment.__table__.update().where(AccountantAssignment.client_id=="sandbox").values(id="sandbox-accountant"))

def test_notes_corrections_comments_preview(client):
    login(client)
    import actions
    with engine.connect() as c:
        allowed={row.id for row in c.execute(select(Item.id).join(Period,Period.id==Item.period_id).where(Period.client_id=="acme",Item.category=="document"))}
    id=next(int(id) for id,entry in actions.assets().items() if int(id) in allowed and Path(entry["file"]).suffix.lower() in {".jpg",".jpeg",".png",".pdf"})
    r=client.get(f"/api/Item/{id}/");period=r.json()["data"]["attributes"]["period_id"]
    note=dict(scope="company",target="",body="Synthetic policy note",version=0)
    r=rpc(client,"Period",period,"store_note",{"note":note});assert r.status_code==200,r.text
    r=rpc(client,"Period",period,"profile_notes",method="GET");assert r.status_code==200 and "Synthetic policy note" in r.text
    r=rpc(client,"Item",id,"correction",method="GET");assert r.status_code==200,r.text
    result=r.json()["meta"]["result"]
    r=rpc(client,"Item",id,"correct",{"edit":{"version":result["version"],"values":{"merchant":"Synthetic issuer","gross":100}}});assert r.status_code==200,r.text
    r=rpc(client,"Item",id,"add_comment",{"body":"Synthetic test comment"});assert r.status_code==200,r.text
    r=rpc(client,"Item",id,"preview",method="GET");assert r.status_code==200,r.text[:300]
    result=r.json()["meta"]["result"];assert base64.b64decode(result["image"]).startswith(b"\xff\xd8")

def test_reconcile_foreign_target_denied(client):
    login(client)
    r=rpc(client,"Item",owned_id("acme","document"),"accept_match",{"movement":str(owned_id("sandbox","document"))});assert r.status_code==404,r.text

def test_task_cycle_and_fake_version_denied(client):
    login(client)
    r=mutation(client,"PATCH","/api/Task/acme-review/","Task",{"parent_id":"acme-bank"},"acme-review");assert r.status_code==422,r.text
    r=mutation(client,"PATCH","/api/Task/acme-review/","Task",{"version":999},"acme-review");assert r.status_code==422,r.text
    assert client.get("/api/Task/acme-review/").json()["data"]["attributes"]["version"]==0

def test_admin_provision_role_change_revokes_and_last_admin_survives(client):
    login(client,"admin")
    r=client.post("/api/UserProfile/provision",json={"meta":{"args":{"username":"newclient","name":"Synthetic new client","password":"SyntheticPass!2026","role":"user"}}},headers={"Content-Type":"application/vnd.api+json"})
    assert r.status_code==200,r.text
    uid=r.json()["meta"]["result"]["id"]
    with TestClient(app,raise_server_exceptions=False) as other:
        other.headers.update({"Origin":"http://testserver","X-Folio-Client":"review"})
        r=other.post("/auth/login",json={"username":"newclient","password":"SyntheticPass!2026"});assert r.status_code==200,r.text
        r=mutation(client,"PATCH",f"/api/UserProfile/{uid}/","UserProfile",{"role_id":"accountant"},uid);assert r.status_code==200,r.text
        assert other.get("/api/Task/").status_code==401
    r=mutation(client,"PATCH","/api/UserProfile/admin/","UserProfile",{"role_id":"user"},"admin");assert r.status_code==422,r.text
    assert client.get("/api/UserProfile/admin/").json()["data"]["attributes"]["role_id"]=="admin"


def test_idle_tab_must_refresh_before_writing(client):
    initial = login(client)
    # Simulate the browser expiring only the short-lived access cookie.
    del client.cookies[auth.ACCESS]
    assert client.cookies.get(auth.REFRESH)
    assert client.post("/auth/client", json={"client_id": "acme"}).status_code == 403
    renewed = client.get("/auth/session").json()
    assert renewed["device_id"] == initial["device_id"]
    assert renewed["user"] == initial["user"]
    assert renewed["client_id"] == initial["client_id"] is None
    assert renewed["csrf_token"] != initial["csrf_token"]
    # A stale token still fails after the cookies rotate.
    assert client.post("/auth/client", json={"client_id": "acme"}).status_code == 403
    client.headers["X-CSRF-Token"] = renewed["csrf_token"]
    switched = client.post("/auth/client", json={"client_id": "acme"})
    assert switched.status_code == 200
    assert switched.json()["client_id"] == "acme"
    assert switched.json()["device_id"] == initial["device_id"]
    # Another login under the same username must not inherit the open tab.
    assert login(client)["device_id"] != initial["device_id"]


def test_refresh_rotation_and_device_revocation(client):
    login(client)
    import auth
    with auth.store._connect() as c:
        c.execute("UPDATE devices SET access_until=0 WHERE user_id='accountant'")
    old=client.cookies.get(auth.REFRESH)
    r=client.get("/auth/session");assert r.status_code==200 and r.json()["authenticated"]
    assert client.cookies.get(auth.REFRESH)!=old
    client.headers["X-CSRF-Token"]=r.json()["csrf_token"]
    with TestClient(app,raise_server_exceptions=False) as other:
        other.headers.update({"Origin":"http://testserver","X-Folio-Client":"review"});login(other)
        devices=client.get("/auth/devices").json()
        current=next(d for d in devices if d["current"])
        assert client.post(f"/auth/devices/{current['id']}/revoke",json={}).status_code==409
        target=next(d for d in other.get("/auth/devices").json() if d["current"])
        assert client.post(f"/auth/devices/{target['id']}/revoke",json={}).status_code==200
        assert other.get("/api/Task/").status_code==401
        assert client.get("/api/Task/").status_code==200


def test_ubl_export_scoped_and_real_xml(client):
    login(client)
    with engine.connect() as c:
        tx=c.execute(select(Item.id,Item.period_id).join(Period,Period.id==Item.period_id).where(Period.client_id=="acme",Item.kind.in_(["bank","visa"])).limit(1)).first()
        foreign=c.execute(select(Item.id).join(Period,Period.id==Item.period_id).where(Period.client_id=="sandbox",Item.kind.in_(["bank","visa"])).limit(1)).scalar_one()
    r=rpc(client,"Period",tx.period_id,"export_ubl",{"ids":[tx.id],"statements":True});assert r.status_code==200,r.text
    data=base64.b64decode(r.json()["meta"]["result"]["content"])
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert "manifest.json" in z.namelist()
        xml=z.read(f"remittance-{tx.id}.xml")
        assert b"RemittanceAdvice" in xml and b"2.1" in xml and b"FICTIONAL DEMO" in xml
    r=rpc(client,"Period",tx.period_id,"export_ubl",{"ids":[foreign],"statements":True});assert r.status_code in (403,404,422),r.text

def test_reconciliation_updates_evidence_and_stays_in_client(client):
    from models import Detail, matched_documents, candidate_documents
    with engine.begin() as c:
        period=c.execute(select(Period.id).where(Period.client_id=="acme").order_by(Period.id).limit(1)).scalar_one()
        base=dict(c.execute(select(Item.__table__).where(Item.category=="document").limit(1)).mappings().one())
        doc=dict(base,id=900001,period_id=period,code="DOC-synthetic-match",kind="purchase_invoice",bank_status="No match",version=0)
        tx=dict(base,id=900002,period_id=period,code="BANK-synthetic-match",kind="bank",state="Missing support",version=0)
        c.execute(Item.__table__.insert(),[doc,tx])
        c.execute(Detail.__table__.insert(),[dict(id=900001,body="Synthetic invoice",fields=json.dumps({"bank_review":{"status":"No match","matches":[]}}),filename="synthetic",preview=False,page=1),dict(id=900002,body="Synthetic payment",fields=json.dumps({"payment_references":[],"description":"Synthetic payment","payee":"Synthetic supplier"}),filename="synthetic",preview=False,page=1)])
        foreign=dict(base,id=1900001,period_id=1000000+period,code="DOC-synthetic-match",kind="purchase_invoice",bank_status="No match",version=0)
        c.execute(Item.__table__.insert(),[foreign])
        c.execute(Detail.__table__.insert(),[dict(id=1900001,body="Other client",fields=json.dumps({"bank_review":{"status":"No match","matches":[]}}),filename="synthetic",preview=False,page=1)])
        contaminated=dict(base,id=1900002,period_id=1000000+period,code="BANK-foreign-evidence",kind="bank",state="Missing support",version=0)
        c.execute(Item.__table__.insert(),[contaminated])
        c.execute(candidate_documents.insert().values(transaction_id=1900002,target_id=900001))
    login(client)
    r=rpc(client,"Item",900001,"accept_match",{"movement":"BANK-synthetic-match"});assert r.status_code==403,r.text
    with engine.begin() as c:
        assert c.execute(select(Item.version).where(Item.id==900001)).scalar_one()==0
        c.execute(candidate_documents.delete().where(candidate_documents.c.transaction_id==1900002))
    r=rpc(client,"Item",900001,"accept_match",{"movement":"BANK-synthetic-match"});assert r.status_code==200,r.text
    match = r.json()["meta"]["result"]
    assert match == {"id":"900001", "status":"Document matched", "version":1,
                     "movement":{"id":"900002", "state":"Invoice matched"}}
    review = {"note":"Reconciled invoice", "mark":"reviewed", "version":0}
    assert rpc(client,"Item",900001,"annotate",review).status_code == 409
    review["version"] = match["version"]
    saved = rpc(client,"Item",900001,"annotate",review)
    assert saved.status_code == 200, saved.text
    doc=client.get("/api/Item/900001/").json()["data"]
    assert doc["attributes"]["version"] == 2 and doc["attributes"]["mark"] == "reviewed"
    tx=client.get("/api/Item/900002/").json()["data"]
    assert doc["attributes"]["bank_status"]=="Document matched"
    assert tx["attributes"]["state"]=="Invoice matched"
    detail=client.get("/api/Detail/900002/").json()["data"]["attributes"]
    assert json.loads(detail["fields"])["payment_references"][0]["code"]=="DOC-synthetic-match"
    r=rpc(client,"Item",900001,"accept_match",{"movement":"BANK-synthetic-match"});assert r.status_code==409
    with engine.connect() as c:
        assert c.execute(select(Item.bank_status).where(Item.id==1900001)).scalar_one()=="No match"
        assert len(c.execute(select(matched_documents).where(matched_documents.c.transaction_id==900002)).all())==1


@pytest.mark.parametrize("action,args",[("annotate",{"mark":"reviewed","note":"","version":10**100}),
    ("correct",{"edit":{"version":10**100,"values":{}}})])
def test_oversized_rpc_versions_are_client_errors(client,action,args):
    login(client)
    r=rpc(client,"Item",owned_id("acme","document"),action,args)
    assert r.status_code==422,r.text

@pytest.mark.parametrize("id",[["invalid"],{"invalid":True},42])
def test_malformed_note_id_is_not_500(client,id):
    login(client)
    r=rpc(client,"Period",1,"store_note",{"note":{"id":id,"scope":"company","target":"","body":"Synthetic note","version":0}})
    assert r.status_code==422,r.text

def test_nonpersistent_login_does_not_create_persistent_refresh(client):
    r=client.post("/auth/login",json={"username":"client","password":"DemoClient!2026","remember":False})
    assert r.status_code==200,r.text
    assert client.cookies.get(auth.REFRESH) is None
    client.headers["X-CSRF-Token"]=r.json()["csrf_token"]
    r=client.post("/auth/client",json={"client_id":"acme"})
    assert r.status_code==200,r.text
    assert client.cookies.get(auth.REFRESH) is None


@pytest.mark.parametrize("resource",["Item","Period","UserProfile"])
def test_rpc_transport_does_not_enable_collection_writes(client,resource):
    login(client,"admin")
    r=mutation(client,"POST",f"/api/{resource}/",resource,{"name":"attack"})
    assert r.status_code==405,r.text

@pytest.mark.parametrize("method",["POST","PATCH","DELETE"])
def test_ledger_relationship_writes_remain_disabled(client,method):
    login(client,"admin")
    id=owned_id("acme","document")
    r=client.request(method,f"/api/Item/{id}/documents",json={"data":[]},headers={"Content-Type":"application/vnd.api+json"})
    assert r.status_code==405,r.text


@pytest.mark.parametrize("user,cid,offset",[("client","acme",0),("accountant","acme",0),("client2","sandbox",1000000),("accountant2","sandbox",1000000)])
def test_owned_preview_in_both_clients(client,user,cid,offset):
    import actions, pymupdf
    login(client,user)
    with engine.connect() as c:
        allowed={row.id for row in c.execute(select(Item.id).join(Period,Period.id==Item.period_id).where(Period.client_id==cid,Item.category=="document"))}
    id=next(int(id)+offset for id,entry in actions.assets().items() if int(id)+offset in allowed and Path(entry["file"]).suffix.lower() in {".jpg",".jpeg",".png",".pdf"})
    r=client.get(f"/api/Item/{id}/preview?thumbnail=true")
    assert r.status_code==200,r.text[:300]
    result=r.json()["meta"]["result"]
    data=base64.b64decode(result["image"])
    assert data.startswith(b"\xff\xd8")
    with pymupdf.open(stream=data,filetype="jpg") as image:
        assert max(image[0].rect.width,image[0].rect.height)<=421
    foreign=id+1000000 if cid=="acme" else id-1000000
    assert client.get(f"/api/Item/{foreign}/preview").status_code in (403,404)



def test_two_assigned_clients_still_cannot_mix_task_ownership(client):
    login(client,"admin")
    grant=mutation(client,"POST","/api/AccountantAssignment/","AccountantAssignment",{"accountant_id":"accountant","client_id":"sandbox"})
    assert grant.status_code==201,grant.text
    grant_id=grant.json()["data"]["id"]
    try:
        with TestClient(app,raise_server_exceptions=False) as other:
            other.headers.update({"Origin":"http://testserver","X-Folio-Client":"review"})
            session=login(other)
            assert {c["id"] for c in session["clients"]}=={"acme","sandbox"}
            assert other.get("/api/Task/sandbox-review/").status_code==200
            before=other.get("/api/Task/acme-review/").json()["data"]["attributes"]
            r=mutation(other,"PATCH","/api/Task/acme-review/","Task",{"title":"attack","parent_id":"sandbox-review"},"acme-review")
            assert r.status_code==403,r.text
            r=mutation(other,"PATCH","/api/Task/acme-review/","Task",{"client_id":"sandbox"},"acme-review")
            assert r.status_code==403,r.text
            assert other.get("/api/Task/acme-review/").json()["data"]["attributes"]==before
    finally:
        assert client.delete(f"/api/AccountantAssignment/{grant_id}/").status_code in (200,204)


@pytest.mark.parametrize("payload",[b"", b"{", b"null", b"[]", b'{"client_id": false}'])
def test_invalid_client_switch_preserves_scope(client,payload):
    before=login(client)
    response=client.post("/auth/client",content=payload,headers={"Content-Type":"application/json"})
    assert response.status_code==422,response.text
    after=client.get("/auth/session").json()
    assert after["authenticated"] and after["client_id"]==before["client_id"]
    assert after["clients"]==before["clients"]
    assert {row["id"] for row in client.get("/api/Client/").json()["data"]}=={"acme"}


def test_seed_restart_keeps_work_and_restores_assignment_index():
    from sqlalchemy import text
    import seed
    with engine.begin() as connection:
        before=connection.execute(select(Task.id,Task.title,Task.status,Task.version).order_by(Task.id)).all()
        connection.execute(text("DROP INDEX uq_accountant_client"))
    seed.load()
    seed.load()
    with engine.connect() as connection:
        assert connection.execute(select(Task.id,Task.title,Task.status,Task.version).order_by(Task.id)).all()==before
        indexes=connection.execute(text("PRAGMA index_list(AccountantAssignment)")).mappings().all()
        assert any(row["name"]=="uq_accountant_client" and row["unique"]==1 for row in indexes)


@pytest.mark.parametrize("remember",[False,True])
def test_legacy_cookie_migration_preserves_session_and_remember_choice(client,remember):
    response=client.post("/auth/login",json={"username":"client","password":"DemoClient!2026","remember":remember})
    assert response.status_code==200
    access=client.cookies.get(auth.ACCESS);refresh=client.cookies.get(auth.REFRESH)
    client.cookies.clear()
    client.cookies.set("folio_access",access)
    if refresh: client.cookies.set("folio_refresh",refresh)
    migrated=client.get("/auth/session")
    assert migrated.status_code==200 and migrated.json()["user"]["id"]=="client"
    assert client.cookies.get(auth.ACCESS)==access
    assert bool(client.cookies.get(auth.REFRESH)) is remember
    access_header=next(h for h in migrated.headers.get_list("set-cookie") if h.startswith(auth.ACCESS+"="))
    assert ("Max-Age=" in access_header) is remember
    client.headers["X-CSRF-Token"]=migrated.json()["csrf_token"]
    switched=client.post("/auth/client",json={"client_id":"acme"})
    assert switched.status_code==200 and switched.json()["client_id"]=="acme"


def test_other_demo_port_cookies_cannot_replace_local_login(client):
    login(client)
    local_access=client.cookies.get(auth.ACCESS)
    local_refresh=client.cookies.get(auth.REFRESH)
    foreign_access,foreign_refresh=auth.cookie_names("http://testserver:5659")
    assert {foreign_access,foreign_refresh}.isdisjoint({auth.ACCESS,auth.REFRESH})
    client.cookies.set(foreign_access,"invalid-other-demo-access")
    client.cookies.set(foreign_refresh,"invalid-other-demo-refresh")
    assert client.get("/auth/session").json()["user"]["id"]=="accountant"
    client.cookies.clear()
    client.cookies.set(foreign_access,local_access)
    client.cookies.set(foreign_refresh,local_refresh)
    assert client.get("/auth/session").json()=={"authenticated":False}
    assert client.get("/api/Client/").status_code==401


def test_documentation_covers_every_exposed_resource_and_rpc(client):
    from models import EXPOSED
    login(client)
    document=client.get("/jsonapi.json").json()
    paths={path.removeprefix("/api").rstrip("/"):operations for path,operations in document["paths"].items()}
    for model in EXPOSED:
        collection="/"+model._s_collection_name
        assert "get" in paths.get(collection,{}),collection
        assert any(re.fullmatch(re.escape(collection)+r"/\{[^/{}]+\}",path) and "get" in operations for path,operations in paths.items()),collection
    assert "post" not in paths["/Item"]
    assert "post" not in paths["/Period"]
    assert "post" not in paths["/UserProfile"]
    assert "post" in paths["/Task"]
    for collection,action,method in (("Task","complete","post"),("Item","preview","get"),("Item","annotate","post"),("UserProfile","provision","post")):
        assert any(path.startswith("/"+collection+"/") and path.endswith("/"+action) and method in operations for path,operations in paths.items()),(collection,action)


def test_documentation_aliases_use_normalized_same_origin_contract(client):
    login(client)
    for path,target in (("/api/","/docs"),("/api/swagger.html","/docs"),("/api/swagger.json","/jsonapi.json")):
        response=client.get(path,follow_redirects=False)
        assert response.status_code==307 and response.headers["location"]==target
        assert response.headers["cache-control"]=="no-store"
        assert client.get(path).status_code==200


def test_live_adapter_and_relationship_metadata(client):
    import yaml
    session = login(client)
    assert session["backend"] == os.environ.get("DEMO_BACKEND", "fastapi")
    resources = yaml.safe_load(client.get("/ui/admin/admin.yaml").text)["resources"]
    for source, name, target, direction in (
        ("Task", "parent", "Task", "toone"),
        ("Task", "children", "Task", "tomany"),
        ("Period", "client", "Client", "toone"),
        ("Document", "suppliers", "Supplier", "tomany"),
        ("Client", "periods", "Period", "tomany"),
    ):
        groups = {g["name"]: g for g in resources[source]["tab_groups"]}
        assert name in groups, (source, groups.keys())
        assert (groups[name]["resource"], groups[name]["direction"]) == (target, direction)


def test_profile_record_note_resolves_codes_in_target_client(client):
    # Even an administrator reading both books must not mix their records.
    login(client, "admin")
    with engine.connect() as c:
        def example(cid):
            return c.execute(select(Item.period_id, Item.code).join(Period, Period.id == Item.period_id)
                             .where(Period.client_id == cid, Item.code.like("DOC-%"),
                                    Item.code.not_in(select(Item.code).join(Period, Period.id == Item.period_id)
                                             .where(Period.client_id != cid))).limit(1)).one()
        period, code = example("acme")
        _, other = example("sandbox")
    assert other != code
    for value, expected in ((other, 422), ("", 422), ("FIND-missing", 422), (code, 200)):
        note = {"scope":"record", "body":"Check in this ledger", "target":value}
        response = rpc(client, "Period", period, "store_note", {"note":note})
        assert response.status_code == expected, response.text


def test_explorer_relationship_and_nested_pages(client):
    login(client)
    first, second = [], []
    for offset, page in ((0, first), (2, second)):
        response = client.get("/api/Client/acme/periods", params={
            "page[limit]":2, "page[offset]":offset, "fields[Period]":"company,label", "sort":"id",
        })
        assert response.status_code == 200, response.text[:300]
        body = response.json()
        # The 17 imported periods plus one practice period belong to ACME.
        # Neither the current page length nor the other client's periods count.
        assert body["meta"]["count"] == body["meta"]["total"] == 18
        assert body["meta"]["limit"] == 2
        assert "page[offset]=" + str(offset + 2) in body["links"]["next"]
        records = body["data"]
        assert len(records) == 2
        for record in records:
            assert set(record["attributes"]) == {"company", "label"}
            page.append(record["id"])
    assert set(first).isdisjoint(second)
    response = client.get("/api/Client/", params={
        "include":"periods.documents", "page[periods][limit]":1, "page[documents][limit]":2,
        "fields[Client]":"name,periods", "fields[Period]":"label,company,documents",
        "fields[Document]":"title,number,dated",
    })
    assert response.status_code == 200, response.text[:300]
    body = response.json()
    assert [r["id"] for r in body["data"]] == ["acme"]
    assert len(body["data"][0]["relationships"]["periods"]["data"]) == 1
    periods = [r for r in body["included"] if r["type"] == "Period"]
    assert len(periods) == 1
    documents = periods[0]["relationships"]["documents"]["data"]
    assert len(documents) == 2
    assert {r["id"] for r in body["included"] if r["type"] == "Document"} == {r["id"] for r in documents}


@pytest.mark.parametrize("user,period", [("accountant", 1), ("accountant2", 1000001)])
def test_dashboard_uses_only_outstanding_invoices(client, user, period):
    login(client, user)
    metrics = json.loads(client.get(f"/api/Period/{period}/").json()["data"]["attributes"]["metrics"])
    ids = [str(r["id"]) for side in ("incomeOpen", "costsOpen") for r in metrics[side]]
    assert len(ids) == 12
    response = client.get("/api/Document/", params={
        "filter[id]": ",".join(ids), "filter[period_id]":period, "fields[Document]":"title,number",
        "page[limit]":len(ids), "sort":"id",
    })
    assert response.status_code == 200, response.text[:300]
    records = response.json()["data"]
    assert {r["id"] for r in records} == set(ids)
    assert all(set(r["attributes"]) == {"title","number"} for r in records)


def test_practice_reconciliation_is_separate_and_persists(client):
    import seed
    login(client)
    def practice(period):
        return client.get("/api/Document/", params={"filter[period_id]":period,"sort":"id"}).json()["data"]
    assert practice(1000101) == []
    invoice, payment = practice(101)
    assert invoice["attributes"]["bank_status"] == "Possible match"
    assert payment["attributes"]["state"] == "Check match"
    assert client.get("/api/MatchSuggestion/").json()["meta"]["count"] == 1
    check_practice_export(client, payment["id"], "possible_unconfirmed")
    response = rpc(client,"Item",invoice["id"],"accept_match",{"movement":payment["attributes"]["code"]})
    assert response.status_code == 200, response.text
    result = response.json()["meta"]["result"]
    assert result["id"] == invoice["id"] and result["version"] == 1
    assert result["movement"] == {"id":payment["id"], "state":"Invoice matched"}
    check_practice_export(client, payment["id"], "matched")
    review = rpc(client,"Item",invoice["id"],"annotate",{"version":result["version"],"mark":"reviewed","note":"Practice complete"})
    assert review.status_code == 200, review.text
    seed.load()
    after, movement = practice(101)
    assert after["attributes"]["mark"] == "reviewed" and after["attributes"]["version"] == 2
    assert movement["attributes"]["state"] == "Invoice matched"
    assert client.get("/api/MatchSuggestion/").json()["meta"]["count"] == 0
    with engine.connect() as c:
        state = c.execute(select(Item.bank_status).where(Item.period_id==1000101,Item.kind=="purchase_invoice")).scalar_one()
        assert state == "Possible match"


def check_practice_export(client, payment_id, group):
    import hashlib
    response = rpc(client, "Period", 101, "export_ubl", {"ids":[int(payment_id)], "statements":True})
    assert response.status_code == 200, response.text[:300]
    data = base64.b64decode(response.json()["meta"]["result"]["content"])
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entry, = json.loads(archive.read("manifest.json"))
        invoice, = entry[group]
        other = "matched" if group == "possible_unconfirmed" else "possible_unconfirmed"
        assert not entry[other]
        for doc, name in [(invoice, "practice-invoice.txt"), (entry["statement"], "practice-statement.txt")]:
            body = archive.read(doc["path"])
            assert doc["filename"] == name and b"PRACTICE-42" in body
            assert hashlib.sha256(body).hexdigest() == doc["sha256"]
        xml = archive.read(entry["ubl"])
        assert b"121.00" in xml
        assert (invoice["path"].encode() in xml) == (group == "matched")


def test_practice_export_rejects_another_clients_payment(client):
    login(client, "admin")
    with engine.connect() as c:
        other = c.scalar(select(Item.id).where(Item.period_id == 1000101, Item.kind == "bank"))
    assert other is not None
    response = rpc(client, "Period", 101, "export_ubl", {"ids":[other], "statements":True})
    assert response.status_code == 422


def test_imported_evidence_never_falls_back_to_practice_text(client, monkeypatch):
    import actions
    login(client)
    with engine.connect() as c:
        tx = c.scalar(select(Item.id).where(Item.period_id == 1, Item.kind == "bank"))
    assert tx is not None
    monkeypatch.setattr(actions, "assets", lambda: {})
    response = rpc(client, "Period", 1, "export_ubl", {"ids":[tx], "statements":True})
    assert response.status_code == 404
