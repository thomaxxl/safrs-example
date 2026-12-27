import base64, json, hashlib, uuid, zipfile
from datetime import datetime, timezone
from pathlib import Path
from sqlalchemy import update
from safrs.errors import ValidationError
from db import Session
from models import ReviewState, Item, Period, Task
from snapshot import owned, client_of, audit
from policy import predicate

fixtures=Path(__file__).resolve().parents[1]/"fixtures"
_assets=None

def assets():
    global _assets
    if _assets is None:
        import gzip
        _assets=json.loads(gzip.decompress((fixtures/"accounting.json.gz").read_bytes()))["assets"]
    return _assets

def original(item):
    obj=owned(item)
    # Independent tenant IDs map to the same explicitly fictional source bytes.
    offset=1000000 if client_of(obj)=="sandbox" else 0
    entry=assets().get(str(obj.id-offset))
    if not entry: raise ValidationError("Preview unavailable",404)
    with zipfile.ZipFile(fixtures/"assets.zip") as z: data=z.read(entry["file"])
    if hashlib.sha256(data).hexdigest()!=entry["sha256"]: raise ValidationError("Source changed",409)
    return entry,data

def preview(item,page=None,thumbnail=False):
    import pymupdf
    entry,data=original(item)
    try:
        page=int(page if page is not None else entry["page"])
        with pymupdf.open(stream=data,filetype=Path(entry["file"]).suffix[1:]) as doc:
            if not 1<=page<=len(doc): raise ValueError()
            src=doc[page-1];thumb=str(thumbnail).lower() in ("true","1")
            scale=min(3,(420 if thumb else 1900)/max(src.rect.width,src.rect.height))
            pix=src.get_pixmap(matrix=pymupdf.Matrix(scale,scale))
            return dict(pages=len(doc),image=base64.b64encode(pix.tobytes("jpg",jpg_quality=78 if thumb else 90)).decode())
    except (ValueError,TypeError,RuntimeError): raise ValidationError("Invalid preview page",422) from None

def profile_notes(period):
    rows=Session.query(ReviewState).filter_by(client_id=period.client_id,kind="note").all()
    return [dict(id=r.id,version=r.version,**r.payload) for r in rows if not r.payload.get("archived")]

def store_note(period,note):
    if not isinstance(note,dict) or set(note)-{"id","version","scope","target","body","archived"}: raise ValidationError("Invalid note",422)
    scope=note.get("scope");target=note.get("target","");body=note.get("body","");version=note.get("version",0)
    if scope not in {"company","record","bank","owner","supplier","alias"} or not isinstance(target,str) or len(target)>300 or not isinstance(body,str) or not 1<=len(body.strip())<=4000 or type(version) is not int or type(note.get("archived",False)) is not bool:
        raise ValidationError("Invalid note",422)
    if not isinstance(note.get("id",""),str) or len(note.get("id",""))>64 or not 0<=version<2**31 or "\0" in body or "\0" in target: raise ValidationError("Invalid note",422)
    if scope == "record":
        # Codes may be shared across periods. Resolve them inside this client.
        target = target.strip()
        record = (Session.query(Item.id).join(Period, Period.id == Item.period_id)
                  .filter(Period.client_id == period.client_id, Item.code == target, predicate(Item)).first())
        if not target or not record:
            raise ValidationError("Choose a record from this client", 422)
    id=note.get("id") or uuid.uuid4().hex
    row=Session.query(ReviewState).filter_by(id=id,client_id=period.client_id,kind="note").first()
    payload=dict(scope=scope,target=target,body=body.strip(),archived=note.get("archived",False),updated=datetime.now(timezone.utc).isoformat(),outcome="saved for demo review")
    if row:
        result=Session.execute(update(ReviewState).where(ReviewState.id==id,ReviewState.client_id==period.client_id,ReviewState.version==version).values(version=version+1,payload=payload,target=target).execution_options(synchronize_session=False))
        if result.rowcount!=1: raise ValidationError("Reload the updated note",409)
        Session.expire(row)
    else:
        if note.get("id") or version!=0: raise ValidationError("Note unavailable",404)
        Session.add(ReviewState(id=id,client_id=period.client_id,kind="note",target=target,version=1,payload=payload))
    audit(period.client_id,"note.save",id);Session.flush()
    return {"id":id,"version":version+1}

def show_correction(item):
    obj=owned(item)
    if obj.category!="document": raise ValidationError("Only source documents can be corrected",422)
    row=Session.query(ReviewState).filter_by(client_id=client_of(obj),kind="correction",target=obj.code).first()
    return dict(version=row.version if row else 0,values=row.payload if row else {},applied=0)

def correct(item,edit):
    obj=owned(item);current=show_correction(item)
    if not isinstance(edit,dict) or set(edit)!={"version","values"} or type(edit["version"]) is not int or not 0<=edit["version"]<2**31 or not isinstance(edit["values"],dict): raise ValidationError("Invalid correction",422)
    values=edit["values"]
    if set(values)-{"date","gross","currency","merchant","number"}: raise ValidationError("Unknown correction field",422)
    for key,value in values.items():
        if key=="gross":
            if type(value) is not int or abs(value)>10**12: raise ValidationError("Invalid amount",422)
        elif not isinstance(value,str) or not 1<=len(value)<=300: raise ValidationError("Invalid correction",422)
    if "date" in values:
        from datetime import date
        try: date.fromisoformat(values["date"])
        except ValueError: raise ValidationError("Invalid date",422) from None
    if "currency" in values and (len(values["currency"])!=3 or not values["currency"].isascii() or not values["currency"].isalpha()): raise ValidationError("Invalid currency",422)
    cid=client_of(obj);version=edit["version"]
    row=Session.query(ReviewState).filter_by(client_id=cid,kind="correction",target=obj.code).first()
    if row:
        result=Session.execute(update(ReviewState).where(ReviewState.id==row.id,ReviewState.client_id==cid,ReviewState.version==version).values(version=version+1,payload=values).execution_options(synchronize_session=False))
        if result.rowcount!=1: raise ValidationError("Reload the corrected fields",409)
        Session.expire(row)
    elif version==0:
        from sqlalchemy.dialects.sqlite import insert
        id=hashlib.sha256((cid+"\0correction\0"+obj.code).encode()).hexdigest()
        result=Session.execute(insert(ReviewState).values(id=id,client_id=cid,kind="correction",target=obj.code,version=1,payload=values).on_conflict_do_nothing(index_elements=["id"]))
        if result.rowcount!=1: raise ValidationError("Reload the corrected fields",409)
    else: raise ValidationError("Reload the corrected fields",409)
    audit(cid,"correction.save",obj.id);Session.flush()
    return {"version":version+1}

def complete_task(task,version):
    if type(version) is not int or not 0<=version<2**31: raise ValidationError("Invalid version",422)
    result=Session.execute(update(Task).where(Task.id==task.id,Task.version==version,predicate(Task)).values(status="done",version=version+1).execution_options(synchronize_session=False))
    if result.rowcount!=1: raise ValidationError("Reload the updated task",409)
    Session.expire(task);audit(task.client_id,"task.complete",task.id)
    return {"version":version+1}
