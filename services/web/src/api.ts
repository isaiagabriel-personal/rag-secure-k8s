// Cererile către api. Tokenul de acces stă doar aici, în memoria paginii:
// codul din alte scripturi nu-l găsește în localStorage, iar la reîncărcarea
// paginii se cere unul nou cu cookie-ul de reîmprospătare.

let accessToken: string | null = null
// Reîmprospătarea în curs, dacă există. Cookie-ul merge o singură dată, deci
// cererile care primesc 401 în același timp așteaptă aceeași reîmprospătare.
let refreshing: Promise<boolean> | null = null
// Ce face interfața când sesiunea s-a terminat și nu mai poate fi reînnoită.
let sessionEnded = () => {}

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export function onSessionEnded(callback: () => void) {
  sessionEnded = callback
}

// Transformă un răspuns de eroare într-un ApiError cu mesajul de arătat.
async function readError(response: Response): Promise<ApiError> {
  if (response.status === 429) {
    // Limita de cereri din Traefik răspunde cu text simplu, nu cu JSON.
    return new ApiError(429, 'Prea multe încercări. Mai așteaptă puțin.')
  }
  let message = 'Cererea nu a reușit.'
  try {
    // FastAPI trimite erorile ca {"detail": "..."}.
    const body = await response.json()
    if (typeof body.detail === 'string') message = body.detail
    // La date greșite (422), FastAPI trimite o listă de probleme, nu un text.
    if (Array.isArray(body.detail)) message = 'Datele trimise nu sunt valide.'
  } catch {
    // Răspunsul nu e JSON: rămâne mesajul general.
  }
  return new ApiError(response.status, message)
}

// Cere un token de acces nou cu cookie-ul. Întoarce true dacă a primit unul.
export function refresh(): Promise<boolean> {
  refreshing ??= fetch('/api/auth/refresh', { method: 'POST' })
    .then(async (response) => {
      accessToken = response.ok ? (await response.json()).access_token : null
      return accessToken !== null
    })
    .catch(() => false)
    .finally(() => {
      refreshing = null
    })
  return refreshing
}

// Trimite o cerere cu tokenul de acces. La 401 încearcă o dată reîmprospătarea
// și repetă cererea; dacă nici așa nu merge, sesiunea s-a terminat.
export async function api(path: string, init: RequestInit = {}): Promise<Response> {
  const send = () => {
    const headers = new Headers(init.headers)
    if (accessToken) headers.set('Authorization', `Bearer ${accessToken}`)
    return fetch(path, { ...init, headers })
  }
  let response = await send()
  if (response.status === 401) {
    if (await refresh()) {
      response = await send()
    } else {
      sessionEnded()
    }
  }
  if (!response.ok) throw await readError(response)
  return response
}

// Ca api, dar întoarce direct corpul JSON al răspunsului.
export async function apiJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  return (await api(path, init)).json()
}

export async function login(email: string, password: string) {
  const response = await fetch('/api/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  })
  if (!response.ok) throw await readError(response)
  accessToken = (await response.json()).access_token
}

export async function logout() {
  // Api-ul anulează tokenul de reîmprospătare și șterge cookie-ul.
  await fetch('/api/auth/logout', { method: 'POST' })
  accessToken = null
}

// Trimite un fișier cu XMLHttpRequest, nu cu fetch: fetch nu spune cât din
// fișier a plecat, iar bara de progres are nevoie de asta. onProgress primește
// un număr între 0 și 1.
export async function uploadFile<T>(
  path: string,
  file: File,
  onProgress: (fraction: number) => void,
): Promise<T> {
  const send = () =>
    new Promise<XMLHttpRequest>((resolve, reject) => {
      const request = new XMLHttpRequest()
      request.open('POST', path)
      if (accessToken) request.setRequestHeader('Authorization', `Bearer ${accessToken}`)
      request.upload.onprogress = (event) => {
        if (event.lengthComputable) onProgress(event.loaded / event.total)
      }
      request.onload = () => resolve(request)
      request.onerror = () => reject(new ApiError(0, 'Conexiunea s-a întrerupt.'))
      const form = new FormData()
      form.append('file', file)
      request.send(form)
    })
  let request = await send()
  if (request.status === 401) {
    if (await refresh()) {
      onProgress(0)
      request = await send()
    } else {
      sessionEnded()
    }
  }
  // Răspunsul primit e transformat în Response, ca erorile să treacă prin
  // aceeași funcție ca la celelalte cereri.
  const response = new Response(request.responseText || null, { status: request.status })
  if (!response.ok) throw await readError(response)
  return response.json()
}

// Descarcă un fișier de la api și îl salvează pe disc. Un simplu link nu
// merge: cererea are nevoie de antetul Authorization.
export async function download(path: string, fallbackName: string) {
  const response = await api(path)
  // Numele vine din antetul Content-Disposition, forma filename*=UTF-8''...
  const match = /filename\*=UTF-8''([^;]+)/.exec(response.headers.get('Content-Disposition') ?? '')
  const link = document.createElement('a')
  link.href = URL.createObjectURL(await response.blob())
  link.download = match ? decodeURIComponent(match[1]) : fallbackName
  link.click()
  URL.revokeObjectURL(link.href)
}

// Octeți scriși pe înțeles: 12,4 MB.
export function formatBytes(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.ceil(bytes / 1024)} KB`
  if (bytes < 1024 ** 3) return `${(bytes / 1024 ** 2).toFixed(1).replace('.', ',')} MB`
  return `${(bytes / 1024 ** 3).toFixed(1).replace('.', ',')} GB`
}
