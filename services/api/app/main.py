"""Serviciul api: punctul de intrare HTTP al aplicației.

Rutele aplicației stau în fișiere separate și sunt adăugate aici:

- app/auth.py             autentificarea
- app/knowledge_bases.py  bazele de cunoștințe

Rutele de infrastructură, folosite de Kubernetes și de Prometheus:

- /healthz  liveness: „procesul trăiește?"
- /readyz   readiness: „poate primi cereri?"
- /metrics  contoare citite de Prometheus

Pornit de uvicorn: uvicorn app.main:app --host 0.0.0.0 --port 8000
"""

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from prometheus_fastapi_instrumentator import Instrumentator
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app import auth, knowledge_bases
from app.db import get_engine

# Aplicația. uvicorn o găsește după numele „app" (app.main:app).
app = FastAPI()

# Numără fiecare cerere HTTP (rută, cod de răspuns, durată) și publică
# rezultatele pe ruta /metrics, de unde le citește Prometheus.
Instrumentator().instrument(app).expose(app)

# Rutele de autentificare.
app.include_router(auth.router)

# Rutele bazelor de cunoștințe.
app.include_router(knowledge_bases.router)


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
