import os, re, secrets
from pathlib import Path
from fastapi import FastAPI, Response, Request
from fastapi.staticfiles import StaticFiles
from safrs.fastapi.api import SafrsFastAPI
from db import Session, scope as request_scope
from models import EXPOSED
import snapshot

token = os.environ.get("REVIEW_TOKEN", "")
if snapshot.private and len(token) < 32:
    raise RuntimeError("Private launch requires a session key")
port = int(os.environ.get("REVIEW_PORT", "5173"))
snapshot.load()
app = FastAPI(
    title="Folio review", openapi_url="/jsonapi.json", docs_url=None, redoc_url=None
)


@app.middleware("http")
async def local(request: Request, call_next):
    host = f"127.0.0.1:{port}"
    h = request.headers
    if h.get("host") != host or h.get("origin", "http://" + host) != "http://" + host:
        return Response(status_code=403)
    path = request.url.path
    if request.method != "GET" and not (
        request.method == "POST"
        and re.fullmatch(
            r"/api/(?:Item/[0-9]+/(?:annotate|correct|add_comment|accept_match)|Period/[0-9]+/(?:store_note|export_ubl))/?",
            path,
        )
    ):
        return Response(status_code=405)
    if path.startswith(("/api", "/ui", "/jsonapi")) and (
        h.get("x-folio-client") != "review"
        or not secrets.compare_digest(h.get("x-folio-key", ""), token)
    ):
        return Response(status_code=401)
    ctx = request_scope.set(object())
    try:
        response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "default-src 'self'; connect-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'",
            }
        )
        return response
    finally:
        Session.remove()
        request_scope.reset(ctx)


api = SafrsFastAPI(app, prefix="/api")
for model in EXPOSED:
    api.expose_object(model)


@app.get("/healthz", include_in_schema=False)
def health():
    return {"ok": True}


@app.get("/ui/admin/admin.yaml", include_in_schema=False)
def metadata():
    from folio.metadata import admin_yaml

    return Response(admin_yaml(app.openapi()["paths"]), media_type="application/yaml")


app.mount(
    "/",
    StaticFiles(
        directory=Path(__file__).resolve().parents[1] / "frontend/dist", html=True
    ),
)
