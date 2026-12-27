"""Synthetic, client-scoped Folio API and same-origin application server."""
import os, secrets, json, re
os.environ.setdefault("MAX_AUTHORIZATION_SCAN","60000")
from pathlib import Path
from types import SimpleNamespace
from fastapi import FastAPI, Request, Response, HTTPException
from fastapi.responses import JSONResponse, FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.wsgi import WSGIMiddleware
from db import Session, scope, state
from policy import principal
from models import EXPOSED, Base
import safrs
# Finite bound sized for the two audited 27k-record synthetic clients. Every
# candidate still undergoes SQL scoping and the object policy before counting.
safrs.SAFRS.MAX_AUTHORIZATION_SCAN=60000
import seed
seed.load()
import auth

origin=os.environ.get("DEMO_ORIGIN", "http://127.0.0.1:5658").rstrip("/")
backend=os.environ.get("DEMO_BACKEND","fastapi")
app=FastAPI(title="Folio accounting demo",openapi_url=None,docs_url=None,redoc_url=None)

@app.middleware("http")
async def access(request,call_next):
    h=request.headers;path=request.url.path
    expected_host=origin.split("://",1)[1]
    response=None
    if h.get("host")!=expected_host or h.get("sec-fetch-site") in {"cross-site","same-site"} or (h.get("origin") and h["origin"]!=origin):
        return JSONResponse({"detail":"Origin denied"},status_code=403)
    protected=path.startswith(("/api/","/ui/","/jsonapi.json","/docs","/swagger"))
    resolved=auth.resolve(request)
    mutation=request.method not in {"GET","HEAD","OPTIONS"}
    if mutation:
        if h.get("origin")!=origin or h.get("x-folio-client")!="review":
            return JSONResponse({"detail":"Same-origin client required"},status_code=403)
        if path!="/auth/login":
            if not resolved: return JSONResponse({"detail":"Sign in required"},status_code=401)
            access_cookie = auth.tokens(request)[0]
            if not access_cookie or not secrets.compare_digest(h.get("x-csrf-token",""),auth.csrf(access_cookie)):
                return JSONResponse({"detail":"Invalid CSRF token"},status_code=403)
    if protected and not resolved:
        return JSONResponse({"detail":"Sign in required"},status_code=401)
    if protected and request.method=="OPTIONS":
        return Response(status_code=204) # no cross-origin CORS grants
    if mutation and path.startswith("/api/"):
        route=path.rstrip("/")
        resource=route.split("/")[2] if len(route.split("/"))>2 else ""
        action=re.fullmatch(r"/api/(?:Item/[0-9]+/(?:annotate|correct|add_comment|accept_match)|Period/[0-9]+/(?:store_note|export_ubl)|UserProfile/(?:provision|[A-Za-z0-9-]+/password))",route)
        if resource in {"Item","Period","UserProfile"} and not (request.method=="POST" and action) and not (resource=="UserProfile" and request.method=="PATCH"):
            return JSONResponse({"errors":[{"status":"405","detail":"Use a documented action for this read-only resource"}]},status_code=405)
    request.state.auth=resolved
    ctx=scope.set(object());identity=principal.set(resolved[1] if resolved else None)
    try:
        response=await call_next(request)
        # Auth routes set their newly rotated pair explicitly. Never overwrite it
        # with the pair captured before login, logout or client switching.
        if resolved and not path.startswith("/auth/"):
            auth.cookies(response,request,resolved[0])
        response.headers.update({"Cache-Control":"no-store","X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer",
            "Content-Security-Policy":"default-src 'self'; connect-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"})
        return response
    finally:
        Session.rollback();Session.remove();principal.reset(identity);scope.reset(ctx)

@app.get("/auth/session")
def session(request:Request):
    response=JSONResponse(auth.body(request,request.state.auth))
    if request.state.auth: auth.cookies(response,request,request.state.auth[0])
    return response

@app.post("/auth/login")
async def login(request:Request):
    try: data=await request.json()
    except ValueError: raise HTTPException(422,"Invalid login") from None
    if not isinstance(data,dict) or set(data)-{"username","password","remember"} or type(data.get("remember",True)) is not bool: raise HTTPException(422,"Invalid login")
    actor=auth.credentials(data.get("username"),data.get("password"),request.client.host if request.client else "local")
    s=auth.store.login("Folio demo",actor,*auth.tokens(request))
    # Resolve using the newly issued pair while retaining request metadata.
    request._cookies={auth.ACCESS:s.cookies[0],auth.REFRESH:s.cookies[1]}
    resolved=auth.resolve(request,renew=False)
    response=JSONResponse(auth.body(request,resolved));auth.cookies(response,request,s,data.get("remember",True))
    return response

@app.post("/auth/client")
async def client(request:Request):
    try: data=await request.json()
    except ValueError: raise HTTPException(422,"Invalid client") from None
    resolved=request.state.auth
    if not isinstance(data,dict) or set(data)!={"client_id"} or (data["client_id"] is not None and not isinstance(data["client_id"],str)): raise HTTPException(422,"Invalid client")
    if data["client_id"] is not None and data["client_id"] not in resolved[1].clients: raise HTTPException(403,"Client access denied")
    remember=bool(auth.tokens(request)[1])
    s=auth.store.switch(resolved[0],data["client_id"])
    if s is None: raise HTTPException(409,"Session changed; reload")
    request._cookies={auth.ACCESS:s.cookies[0],auth.REFRESH:s.cookies[1]}
    response=JSONResponse(auth.body(request,auth.resolve(request,renew=False)));auth.cookies(response,request,s,remember=remember)
    return response

@app.post("/auth/logout")
def logout(request:Request):
    auth.store.logout(*auth.tokens(request))
    response=JSONResponse({"authenticated":False})
    for key in (auth.ACCESS,auth.REFRESH): response.delete_cookie(key,path="/",httponly=True,samesite="lax")
    return response

@app.get("/auth/devices")
def devices(request:Request):
    if not request.state.auth: raise HTTPException(401,"Sign in required")
    return auth.store.devices(request.state.auth[0])

@app.post("/auth/devices/{device}/revoke")
def revoke(device:str,request:Request):
    current=request.state.auth[0]
    if device==current.device: raise HTTPException(409,"Use logout for the current browser")
    if not auth.store.forget(current,device): raise HTTPException(404,"Device unavailable")
    return {"revoked":True}

@app.get("/healthz")
def health(): return {"ok":True,"backend":backend,"synthetic":True}

# Keep SDK documentation aliases behind the same middleware and redirect
# them to the normalized specification and locally served canonical UI.
@app.api_route("/api/",methods=["GET","HEAD"],include_in_schema=False)
@app.api_route("/api/swagger.html",methods=["GET","HEAD"],include_in_schema=False)
def documentation_alias(): return RedirectResponse("/docs",status_code=307)

@app.api_route("/api/swagger.json",methods=["GET","HEAD"],include_in_schema=False)
def specification_alias(): return RedirectResponse("/jsonapi.json",status_code=307)

if backend=="fastapi":
    from safrs.fastapi import SafrsFastAPI
    api=SafrsFastAPI(app,prefix="/api",app_db=SimpleNamespace(session=Session,Model=Base),jsonapi_mode="strict")
    for model in EXPOSED: api.expose_object(model)
    def schema(): return public_schema(app.openapi())
elif backend=="flask":
    import flask
    from safrs import SafrsApi
    inner=flask.Flask("folio-demo")
    inner.config.update(PROPAGATE_EXCEPTIONS=False,SECRET_KEY=secrets.token_hex(32))
    # SAFRS also gates CRUD schema generation on swaggerui_blueprint. Keep
    # its normal schema enabled; every mounted inner route is authenticated by
    # the outer middleware. The canonical UI remains our local /docs page.
    from urllib.parse import urlsplit
    advertised=urlsplit(origin)
    api=SafrsApi(inner,app_db=SimpleNamespace(session=Session,Model=Base),prefix="",host=advertised.netloc,port=None,jsonapi_mode="strict")
    with inner.app_context():
        for model in EXPOSED: api.expose_object(model)
    def schema():
        with inner.app_context(): result=api.get_swagger_doc()
        result["basePath"]="/api"
        return public_schema(result)
    app.mount("/api",WSGIMiddleware(inner))
else: raise RuntimeError("DEMO_BACKEND must be flask or fastapi")

def public_schema(result):
    import copy
    result=copy.deepcopy(result)
    if result.get("swagger")=="2.0":
        result["host"]=origin.split("://",1)[1]
        result["schemes"]=[origin.split("://",1)[0]]
        result["basePath"]="/api"
    for path,operations in result.get("paths",{}).items():
        if re.fullmatch(r"(?:/api)?/(?:Item|Period|UserProfile)/?",path):
            operations.pop("post",None)
    return result

@app.get("/jsonapi.json")
def specification(): return schema()

@app.get("/ui/admin/admin.yaml")
def metadata():
    from folio.metadata import admin_yaml
    # Flask names path variables after each model, FastAPI uses object_id.
    prefix = "/api" if backend == "flask" else ""
    paths = {prefix + re.sub(r"/\{[^/{}]+\}", "/{object_id}", path.rstrip("/"))
             for path in schema()["paths"]}
    return Response(admin_yaml(paths),media_type="application/yaml")

import flask_swagger_ui
swagger=Path(flask_swagger_ui.__file__).parent/"dist"
app.mount("/swagger",StaticFiles(directory=swagger))
@app.get("/docs")
def docs():
    return HTMLResponse("""<!doctype html><html><head><title>Folio SAFRS API</title><link rel="stylesheet" href="/swagger/swagger-ui.css"></head><body><div id="swagger-ui"></div><script src="/swagger/swagger-ui-bundle.js"></script><script src="/docs-init.js"></script></body></html>""")
@app.get("/docs-init.js")
def docs_init():
    return Response("""SwaggerUIBundle({url:'/jsonapi.json',validatorUrl:null,dom_id:'#swagger-ui',requestInterceptor:async r=>{if(new URL(r.url,location.origin).origin!==location.origin)throw Error('External requests disabled');const response=await fetch('/auth/session',{cache:'no-store',credentials:'same-origin'});const session=await response.json();if(!session.authenticated)throw Error('Sign in to Folio first');r.headers['X-Folio-Client']='review';r.headers['X-CSRF-Token']=session.csrf_token;r.credentials='same-origin';return r;}})""",media_type="application/javascript")


frontend=Path(__file__).resolve().parents[1]/"frontend/dist"
if frontend.is_dir(): app.mount("/",StaticFiles(directory=frontend,html=True))
