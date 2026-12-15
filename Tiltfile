# Tiltfile: bucla rapidă de dezvoltare pe clusterul local.
#
# Tilt urmărește fișierele serviciilor. La fiecare fișier salvat construiește
# imaginea pe calculator, o duce în clusterul local și actualizează podurile,
# fără commit și fără pipeline.
#
# Imaginile construite aici există doar local. Cele publicate rămân cele din
# pipeline (.github/workflows/ci.yml), iar mediul se pornește de la zero tot
# cu scripts/local-up.sh.
#
# Fișierul e scris în Starlark, un Python simplificat; funcțiile folosite
# sunt puse la dispoziție de Tilt.
#
# Folosire, din rădăcina repo-ului: tilt up (pornire), tilt down (oprire).

# Refuză orice alt cluster decât cel local. k8s_context() întoarce numele
# sub care clusterul e înregistrat în kubeconfig.
if k8s_context() != 'k3d-licenta':
    fail('Tilt lucrează doar pe clusterul k3d-licenta; acum e conectat la: ' + k8s_context())

# Câte o imagine pentru fiecare serviciu. Numele e cel din values.yaml
# (repository); după el găsește Tilt imaginea în obiectele chart-ului și îi
# înlocuiește tag-ul cu cel al construcției locale.
#
# Contextul e services/, ca fiecare imagine să poată copia și dosarul common.
# „only" spune ce dosare din context privesc imaginea: Tilt le trimite doar pe
# acelea lui Docker și reconstruiește imaginea doar când se schimbă un fișier
# din ele.
docker_build(
    'ghcr.io/isaiagabriel-personal/rag-api',
    'services',
    dockerfile='services/api/Dockerfile',
    only=['api', 'common'],
)
docker_build(
    'ghcr.io/isaiagabriel-personal/rag-worker',
    'services',
    dockerfile='services/worker/Dockerfile',
    only=['worker', 'common'],
)
docker_build(
    'ghcr.io/isaiagabriel-personal/rag-web',
    'services',
    dockerfile='services/web/Dockerfile',
    only=['web'],
)

# Obiectele aplicației, obținute din chart cu helm template, în namespace-ul
# rag. Tag-urile sunt cerute de chart, dar valoarea lor nu ajunge în cluster:
# Tilt o înlocuiește.
rendered = helm(
    'deploy/helm/rag',
    name='rag',
    namespace='rag',
    set=['api.image.tag=local', 'worker.image.tag=local', 'web.image.tag=local'],
)

# Discul cu modelul lui embed (~2,3 GB) nu e dat lui Tilt: când reia o
# aplicare eșuată, Tilt șterge și recreează obiectele, iar modelul s-ar pierde.
# kubectl apply îl creează dacă lipsește și nu șterge niciodată nimic.
model_disk, rendered = filter_yaml(rendered, kind='PersistentVolumeClaim', name='embed-model')
local('kubectl --context k3d-licenta apply -f -', stdin=model_disk, quiet=True)

# Restul obiectelor le aplică Tilt.
k8s_yaml(rendered)
