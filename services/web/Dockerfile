# Imaginea interfeței web.
#
# Build în două etape: prima construiește fișierele cu Vite, a doua le
# servește cu nginx. Imaginea finală nu conține Node, npm și nici pachetele
# folosite la construire, ci doar fișierele fixe (HTML, JS, CSS, fonturi).
#
# Construire: docker build -t rag-web:dev -f web/Dockerfile .   (din services)

# --- Etapa 1: builder. Construiește fișierele. Nu ajunge în imaginea finală. ---
# Node 24 (versiunea cu suport lung), pe Alpine. Digest-ul fixează conținutul exact.
FROM node:24.24.0-alpine3.25@sha256:0b019592717d952c939500c73f855a8441f7b6d0b9ad4b4cdcaf086c7de477c4 AS builder
WORKDIR /app
# Întâi doar lista de pachete: cât timp nu se schimbă, Docker refolosește
# pasul de instalare din cache.
COPY web/package.json web/package-lock.json ./
# npm ci instalează exact versiunile din package-lock.json și eșuează dacă
# lista și package.json nu corespund.
RUN npm ci --no-fund --no-audit
COPY web ./
# tsc verifică tipurile, apoi Vite scrie fișierele finale în /app/dist.
RUN npm run build

# --- Etapa 2: imaginea finală. nginx și fișierele construite. ---
# Varianta „unprivileged" a nginx: rulează ca utilizatorul 101, nu ca root,
# ascultă pe portul 8080 și își scrie fișierele de lucru în /tmp.
FROM nginxinc/nginx-unprivileged:1.30.6-alpine3.24@sha256:f5116ed4606f3eb015dd4a8e28cb9b351476dc0ad4bc6e9f93b19cec130cdf03
# Configurația site-ului înlocuiește pe cea implicită.
COPY web/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /app/dist /usr/share/nginx/html
