"""Serviciul api: punctul de intrare HTTP al aplicației.

Rutele aplicației stau în fișiere separate și sunt adăugate aici:

- app/auth.py             autentificarea
- app/knowledge_bases.py  bazele de cunoștințe
- app/documents.py        documentele
- app/search.py           căutarea fragmentelor

Rutele de infrastructură, folosite de Kubernetes și de Prometheus:

- /healthz  liveness: „procesul trăiește?"
- /readyz   readiness: „poate primi cereri?"
- /metrics  contoare citite de Prometheus

Pornit de uvicorn: uvicorn app.main:app --host 0.0.0.0 --port 8000
"""

import threading

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from prometheus_fastapi_instrumentator import Instrumentator
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app import auth, conversations, documents, knowledge_bases, search
from app.tokens import read_access_token
from common.database import get_engine

# Aplicația. uvicorn o găsește după numele „app" (app.main:app).
app = FastAPI()

# Numără fiecare cerere HTTP (rută, cod de răspuns, durată) și publică
# rezultatele pe ruta /metrics, de unde le citește Prometheus.
Instrumentator().instrument(app).expose(app)

# Rutele de autentificare.
app.include_router(auth.router)

# Rutele bazelor de cunoștințe.
app.include_router(knowledge_bases.router)
# Rutele documentelor.
app.include_router(documents.router)
# Căutarea.
app.include_router(search.router)
# Întrebările către asistent și conversațiile.
app.include_router(conversations.router)

# Mărimea maximă a corpului unei cereri, în octeți.
MAX_BODY_BYTES = 256 * 1024
# Mărimea maximă a unui document încărcat.
MAX_UPLOAD_BYTES = 300 * 1024 * 1024
# Câte încărcări primește un pod în același timp. Fiecare ține un fișier în
# dosarul temporar /tmp, deci MAX_PARALLEL_UPLOADS × MAX_UPLOAD_BYTES trebuie
# să rămână sub mărimea dosarului (api.tmpSizeLimit din valorile chart-ului).
# Plafonul de memorie al podului (api-deployment.yaml) e socotit și el cu
# această valoare.
MAX_PARALLEL_UPLOADS = 3
# Semafor: un numărător de locuri libere. O încărcare ia un loc la sosire și
# îl dă înapoi când ruta ei a terminat.
upload_slots = threading.Semaphore(MAX_PARALLEL_UPLOADS)


# Middleware: funcție prin care trece fiecare cerere înainte să ajungă la
# ruta ei. Aici au sosit doar antetele; corpul nu a fost citit.
@app.middleware("http")
async def check_before_body(request: Request, call_next):
    # Refuză, doar după antete, cererile al căror corp nu trebuie primit:
    # serverul nu apucă să îl citească în memorie sau pe disc.
    # O cerere trimisă pe bucăți (Transfer-Encoding) nu își anunță mărimea.
    if "transfer-encoding" in request.headers:
        return JSONResponse(
            status_code=411,
            content={"detail": "Cererea trebuie să își anunțe mărimea."},
        )
    # Doar încărcarea unui document are limita mare.
    is_upload = request.method == "POST" and request.url.path.endswith("/documents")
    if is_upload:
        # FastAPI scrie fișierul încărcat pe disc înainte să ruleze
        # current_user. Tokenul e verificat și aici, ca o cerere fără token
        # valid să nu ajungă să scrie nimic. Contul și rolul lui sunt
        # verificate în rută.
        authorization = request.headers.get("authorization", "")
        if read_access_token(authorization.removeprefix("Bearer ")) is None:
            return JSONResponse(
                status_code=401,
                content={"detail": "Token de acces invalid sau expirat."},
            )
    limit = MAX_UPLOAD_BYTES if is_upload else MAX_BODY_BYTES
    # Fără Content-Length, cererea nu are corp.
    if int(request.headers.get("content-length", "0")) > limit:
        return JSONResponse(
            status_code=413, content={"detail": "Cererea este prea mare."}
        )
    if is_upload:
        # acquire(blocking=False) ia un loc fără să aștepte și întoarce False
        # dacă nu e niciunul liber. O încărcare fără loc e refuzată pe loc: cât
        # ar aștepta această funcție, podul nu ar mai răspunde niciunei cereri.
        if not upload_slots.acquire(blocking=False):
            return JSONResponse(
                status_code=503,
                content={
                    "detail": "Prea multe încărcări în același timp. Încearcă din nou."
                },
                # După câte secunde merită reîncercat.
                headers={"Retry-After": "30"},
            )
        # finally: locul e dat înapoi și dacă ruta se încheie cu eroare.
        try:
            return await call_next(request)
        finally:
            upload_slots.release()
    # call_next trimite cererea mai departe, la rută, și întoarce răspunsul ei.
    return await call_next(request)


@app.exception_handler(RequestValidationError)
def validation_error(request: Request, error: RequestValidationError):
    # Chemată de FastAPI când o cerere nu respectă regulile rutei (de exemplu
    # o parolă prea scurtă). Răspunsul are forma celui implicit, fără câmpul
    # „input": valoarea respinsă poate fi o parolă și nu se trimite înapoi.
    details = [
        {"type": item["type"], "loc": item["loc"], "msg": item["msg"]}
        for item in error.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": details})


@app.get("/healthz")
def healthz():
    # Liveness. Kubernetes se uită doar la codul 200; dacă nu-l primește,
    # repornește containerul. Nu verifică nicio dependență, intenționat.
    return {"status": "ok"}


@app.get("/readyz")
def readyz():
    # Readiness. Dacă nu răspunde 200, Kubernetes nu mai trimite cereri spre
    # acest pod, dar nu-l repornește. Podul e gata doar dacă ajunge la baza
    # de date: o întreabă ceva ce nu atinge nicio tabelă.
    try:
        with get_engine().begin() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Baza de date nu răspunde.")
    return {"status": "ready"}
