"""Cookie sessions reuse Pokebot's source-only SessionStore implementation."""
import hashlib, hmac, os, re, secrets
from pathlib import Path
from types import SimpleNamespace
from threading import BoundedSemaphore, Lock
from time import monotonic
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from fastapi import HTTPException
from sqlalchemy import select
from db import engine, state
from models import Account, UserProfile, Client, AccountantAssignment
from session_store import SessionStore, ACCESS_SECONDS, REMEMBER_SECONDS
from policy import Principal, admin

hasher=PasswordHasher()
dummy=hasher.hash(secrets.token_urlsafe(32))
hashing=BoundedSemaphore(2)
keyfile=state/"session.key"
try:
    fd=os.open(keyfile,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
except FileExistsError:
    pass
else:
    with os.fdopen(fd,"wb") as f: f.write(secrets.token_bytes(32))
if keyfile.is_symlink() or keyfile.stat().st_mode & 0o077: raise RuntimeError("Unsafe session key")
key=keyfile.read_bytes()
store=SessionStore(state,key,b"folio-demo-v1",multiuser=True)
def cookie_names(origin):
    # Browser cookie scope ignores ports; independent demo volumes must not
    # overwrite one another's login when both adapters run on the same host.
    namespace=hashlib.sha256(origin.rstrip("/").encode()).hexdigest()[:16]
    return "folio_access_"+namespace,"folio_refresh_"+namespace

ACCESS,REFRESH=cookie_names(os.environ.get("DEMO_ORIGIN","http://127.0.0.1:5658"))

def tokens(request):
    if ACCESS in request.cookies or REFRESH in request.cookies:
        return request.cookies.get(ACCESS),request.cookies.get(REFRESH)
    # One-time compatibility for valid sessions from the original demo. Store
    # lookup still verifies the token against this volume's private signing key.
    return request.cookies.get("folio_access"),request.cookies.get("folio_refresh")
rate_lock=Lock(); failures={}

def permitted(c,uid,role):
    if role=="admin": query=select(Client.id,Client.name)
    elif role=="user": query=select(Client.id,Client.name).where(Client.owner_id==uid)
    else: query=select(Client.id,Client.name).join(AccountantAssignment,AccountantAssignment.client_id==Client.id).where(AccountantAssignment.accountant_id==uid)
    return [dict(id=r.id,name=r.name) for r in c.execute(query.distinct().order_by(Client.name))]

def resolve(request, renew=True):
    s=store.lookup(*tokens(request),renew=renew)
    if not s: return None
    with engine.connect() as c:
        row=c.execute(select(UserProfile.id,UserProfile.username,UserProfile.name,UserProfile.role_id,Account.version,Account.active).join(Account,Account.user_id==UserProfile.id).where(UserProfile.id==s.user_id)).first()
        if not row or not row.active or row.version!=s.version:
            store.logout(*tokens(request));return None
        allowed=permitted(c,row.id,row.role_id)
    # Assignment is recomputed for every request, even with a still valid cookie.
    if s.tenant_id is not None and s.tenant_id not in {x["id"] for x in allowed}:
        return None
    p=Principal(row.id,row.role_id,tuple(x["id"] for x in allowed),s.tenant_id)
    return s,p,dict(id=row.id,username=row.username,name=row.name,role=row.role_id),allowed

def csrf(access):
    return hmac.new(key,b"csrf\0"+access.encode(),hashlib.sha256).hexdigest()

def body(request, resolved):
    if not resolved: return {"authenticated":False}
    s,p,user,allowed=resolved
    access=s.cookies[0] if s.cookies else (tokens(request)[0] or "")
    return dict(authenticated=True,device_id=s.device,backend=os.environ.get("DEMO_BACKEND","fastapi"),user=user,clients=allowed,client_id=s.tenant_id,csrf_token=csrf(access))

def cookies(response, request, s, remember=True):
    if not s: return
    pair=s.cookies
    if not pair and ACCESS not in request.cookies and REFRESH not in request.cookies:
        pair=tokens(request)
        remember=bool(pair[1])
    if not pair or not pair[0]: return
    for name,value,seconds in ((ACCESS,pair[0],ACCESS_SECONDS),(REFRESH,pair[1],REMEMBER_SECONDS)):
        if name == REFRESH and not remember:
            response.delete_cookie(REFRESH,path="/",httponly=True,samesite="lax")
            continue
        response.set_cookie(name,value,max_age=seconds if remember else None,httponly=True,secure=request.url.scheme=="https",samesite="lax",path="/")
    response.headers["X-CSRF-Token"]=csrf(pair[0])

def credentials(username,password,remote):
    if not isinstance(username,str) or not isinstance(password,str) or len(username)>80 or len(password)>256:
        raise HTTPException(401,"Invalid username or password")
    now=monotonic()
    with rate_lock:
        # Bounded global+per-remote buckets. No unbounded attacker-keyed map.
        for k in list(failures):
            if failures[k][0]<now-60: del failures[k]
        recent=failures.get(remote,(now,0))
        if recent[1]>=10 or sum(v[1] for v in failures.values())>=50:
            raise HTTPException(429,"Try again in a minute")
        failures[remote]=(recent[0],recent[1]+1)
    with engine.connect() as c:
        row=c.execute(select(Account.user_id,Account.password_hash,Account.version,Account.active).join(UserProfile,UserProfile.id==Account.user_id).where(UserProfile.username==username)).first()
    with hashing:
        try: valid=hasher.verify(row.password_hash if row else dummy,password)
        except (VerificationError,InvalidHashError): valid=False
    if not row or not valid or not row.active: raise HTTPException(401,"Invalid username or password")
    with rate_lock: failures.pop(remote,None)
    return SimpleNamespace(user_id=row.user_id,version=row.version,tenant_id=None)

def validate_password(password):
    from safrs.errors import ValidationError
    if not isinstance(password,str) or not 12<=len(password)<=256:
        raise ValidationError("Password must contain 12 to 256 characters",422)

def provision(username,name,password,role):
    from db import Session
    from safrs.errors import ValidationError
    admin();validate_password(password)
    if not isinstance(username,str) or not re.fullmatch(r"[a-z][a-z0-9_-]{2,40}",username) or not isinstance(name,str) or not 1<=len(name)<=100 or role not in {"admin","accountant","user"}:
        raise ValidationError("Invalid account",422)
    if Session.query(UserProfile).filter_by(username=username).first(): raise ValidationError("Username already exists",409)
    uid=secrets.token_hex(16)
    profile=UserProfile(id=uid,username=username,name=name,role_id=role)
    Session.add(profile);Session.flush()
    Session.add(Account(user_id=uid,password_hash=hasher.hash(password),version=1,active=True))
    Session.flush()
    return {"id":uid}

def reset_password(profile,password):
    from db import Session
    admin();validate_password(password)
    account=Session.query(Account).filter_by(user_id=profile.id).one()
    account.password_hash=hasher.hash(password);account.version+=1
    Session.flush()
    return {"revoked":True}
