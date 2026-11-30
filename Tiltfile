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

# Câte o imagine pentru fiecare serviciu: numele, apoi dosarul cu Dockerfile-ul.
# Numele e cel din values.yaml (repository); după el găsește Tilt imaginea în
# obiectele chart-ului și îi înlocuiește tag-ul cu cel al construcției locale.
docker_build('ghcr.io/isaiagabriel-personal/rag-api', 'services/api')
docker_build('ghcr.io/isaiagabriel-personal/rag-worker', 'services/worker')

# Obiectele aplicației, obținute din chart cu helm template și aplicate de
# Tilt în namespace-ul rag. Tag-urile sunt cerute de chart, dar valoarea lor
# nu ajunge în cluster: Tilt o înlocuiește.
k8s_yaml(helm(
    'deploy/helm/rag',
    name='rag',
    namespace='rag',
    set=['api.image.tag=local', 'worker.image.tag=local'],
))
