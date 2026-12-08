# Imaginea serviciului worker.
#
# Build în două etape (multi-stage): prima instalează bibliotecile cu uv,
# a doua copiază doar rezultatul. Imaginea finală nu conține uv și nici alte
# unelte de build, deci e mai mică și are mai puține programe de atacat.
#
# Construire: docker build -t rag-worker:dev -f worker/Dockerfile .   (din services)

# --- Etapa 1: builder. Instalează bibliotecile. Nu ajunge în imaginea finală. ---
# Imagine de bază: Debian minimal cu Python. Digest-ul (sha256) fixează
# conținutul exact: tag-ul poate fi mutat de autori pe altă imagine, digest-ul nu.
# Când sunt date amândouă, Docker folosește digest-ul; tag-ul e doar informativ.
FROM python:3.15-slim@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e AS builder
# Ia programul uv din imaginea lui oficială, în loc să-l instaleze cu pip.
# Versiune și digest fixe, ca același nume să însemne mereu același program.
COPY --from=ghcr.io/astral-sh/uv:0.13.10@sha256:a3ea1357342c1a4bf9a0c53a3deb1b55379aefa037338d8113d5771efa01774f /uv /usr/local/bin/uv
# Folderul de lucru din imagine; comenzile următoare rulează aici.
WORKDIR /app
# Se copiază doar lista de biblioteci, nu și codul: cât timp aceste două
# fișiere nu se schimbă, Docker refolosește pasul de instalare din cache.
COPY worker/pyproject.toml worker/uv.lock ./
# Instalează în /app/.venv exact versiunile din uv.lock (--frozen),
# fără bibliotecile de dezvoltare: pytest, ruff (--no-dev).
RUN uv sync --frozen --no-dev

# --- Etapa 2: imaginea finală. Python, biblioteci, cod și programele de OCR. ---
# Aceeași imagine de bază ca în etapa 1; digest-ul trebuie să fie identic.
FROM python:3.15-slim@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e
# Programele de sistem pentru paginile scanate, chemate de worker ca procese
# separate:
#   poppler-utils      conține pdftoppm, care desenează o pagină de PDF ca imagine
#   tesseract-ocr      programul de OCR: citește textul dintr-o imagine
#   tesseract-ocr-ron  modelul lui pentru limba română
# --no-install-recommends: doar pachetele strict necesare.
# Lista de pachete adusă de „apt-get update" e ștearsă în același RUN, ca să
# nu rămână în stratul imaginii.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        poppler-utils tesseract-ocr tesseract-ocr-ron \
    && rm -rf /var/lib/apt/lists/*
# Utilizator fără drepturi de administrator. UID numeric fix (10001), fără
# folder personal și fără shell: dacă procesul e compromis, poate face puțin.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app
WORKDIR /app
# Bibliotecile instalate în etapa 1.
COPY --from=builder /app/.venv /app/.venv
# Codul aplicației.
COPY worker/app ./app
# Codul folosit de mai multe servicii.
COPY common ./common
# PYTHONDONTWRITEBYTECODE: Python nu scrie fișiere .pyc (containerul rulează cu sistem de fișiere read-only).
# PYTHONUNBUFFERED: logurile ajung imediat pe stdout, de unde le ia Docker/Kubernetes.
# OMP_THREAD_LIMIT: Tesseract lucrează pe un singur fir; la limita de CPU a podului, mai multe fire îl încetinesc.
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_THREAD_LIMIT=1
# De aici încolo, totul rulează ca utilizatorul 10001, nu ca root.
USER 10001
# Procesul pornit în container: Python rulează direct app/main.py.
# Scris ca listă, nu ca text: Docker pornește programul fără un shell
# intermediar, deci semnalul de oprire trimis de Kubernetes (SIGTERM)
# ajunge la program, care își poate termina pasul în curs.
CMD ["/app/.venv/bin/python", "-m", "app.main"]
