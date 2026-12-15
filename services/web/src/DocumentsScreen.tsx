// Ecranul bazelor de cunoștințe: lista bazelor contului în stânga, iar în
// dreapta documentele bazei alese, încărcarea lor și starea prelucrării.
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useMatch, useNavigate, useParams } from 'react-router'
import { cn } from 'cn'
import { ApiError, api, apiJson, download, formatBytes, uploadFile } from '@/api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Logo } from '@/Logo'
import { MembersPanel } from '@/MembersPanel'
import type { DocumentSummary, KnowledgeBase, VersionStatus } from '@/types'

// Aceeași limită ca în api (MAX_UPLOAD_BYTES); verificată și aici, ca un
// fișier prea mare să fie refuzat înainte să plece.
const MAX_UPLOAD_BYTES = 300 * 1024 * 1024
// La câte milisecunde se cere din nou lista cât timp un document e în lucru.
const POLL_MS = 4000

const ROLE_NAMES = { owner: 'proprietar', editor: 'editor', reader: 'cititor' }

// Stările în care workerul mai are de lucru la versiune.
const IN_PROGRESS: VersionStatus[] = ['uploaded', 'ocr_running', 'ocr_done', 'indexing']

// Textul și culoarea etichetei de stare.
function statusLabel(version: DocumentSummary['version']): { text: string; tone: string } {
  switch (version.status) {
    case 'ready':
      return { text: 'Gata de căutare', tone: 'bg-green-50 text-green-800' }
    case 'failed':
      return { text: 'Eșuat', tone: 'bg-red-50 text-red-800' }
    case 'quarantined':
      return {
        text: `În carantină · ${version.suspicious_pages} pagini suspecte`,
        tone: 'bg-orange-50 text-orange-800',
      }
    case 'uploaded':
      return { text: 'În așteptare', tone: 'bg-muted text-muted-foreground' }
    case 'ocr_running':
      return { text: 'Se citește textul', tone: 'bg-muted text-muted-foreground' }
    default:
      return { text: 'Se indexează', tone: 'bg-muted text-muted-foreground' }
  }
}

// Motivele pentru care workerul marchează o pagină, pe înțelesul proprietarului.
const REASONS: Record<string, string> = {
  white_text: 'text de culoarea fundalului',
  invisible_text: 'text invizibil',
  tiny_font: 'font foarte mic',
  offpage: 'text în afara paginii',
  zero_width: 'caractere invizibile',
}

// „pagina 3: font foarte mic; pagina 7: text invizibil, text în afara paginii"
function flaggedText(pages: DocumentSummary['version']['flagged_pages']): string {
  return pages
    .map((page) => `pagina ${page.page_no}: ${page.reasons.map((reason) => REASONS[reason] ?? reason).join(', ')}`)
    .join('; ')
}

// „azi, 11:02" pentru ziua de azi, altfel data, ca 10.12.2026.
function shortDate(value: string): string {
  const date = new Date(value)
  if (date.toDateString() === new Date().toDateString()) {
    return `azi, ${date.toLocaleTimeString('ro-RO', { hour: '2-digit', minute: '2-digit' })}`
  }
  return date.toLocaleDateString('ro-RO')
}

// Un fișier aflat în încărcare, cu progresul sau eroarea lui.
type Upload = { key: number; name: string; progress: number; error: string | null }

export function DocumentsScreen() {
  const { kbId } = useParams()
  const navigate = useNavigate()
  const [bases, setBases] = useState<KnowledgeBase[] | null>(null)
  // Lista ține minte baza căreia îi aparține, ca la trecerea în altă bază să
  // nu se vadă o clipă documentele celei vechi.
  const [list, setList] = useState<{ kbId: string; documents: DocumentSummary[] } | null>(null)
  const [uploads, setUploads] = useState<Upload[]>([])
  const [newName, setNewName] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [storage, setStorage] = useState<{ used_bytes: number; limit_bytes: number } | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)
  const nextKey = useRef(0)

  const kb = bases?.find((base) => base.id === kbId)
  const documents = list && list.kbId === kbId ? list.documents : null
  // Administratorul care nu e membru (rol null) poate încărca, la fel ca api-ul.
  const canEdit = kb !== undefined && kb.role !== 'reader'
  // Membrii îi gestionează doar proprietarul sau un administrator (rol null).
  const canManage = kb !== undefined && (kb.role === 'owner' || kb.role === null)
  // Adresa /kb/<id>/members arată membrii în locul documentelor.
  const showMembers = useMatch('/kb/:kbId/members') !== null && canManage

  const loadBases = useCallback(
    () =>
      apiJson<{ knowledge_bases: KnowledgeBase[] }>('/api/knowledge-bases').then((data) => {
        setBases(data.knowledge_bases)
        return data.knowledge_bases
      }),
    [],
  )

  // Fără o bază în adresă, se deschide prima din listă.
  useEffect(() => {
    loadBases().then((list) => {
      if (!kbId && list.length > 0) navigate(`/kb/${list[0].id}`, { replace: true })
    })
  }, [kbId, loadBases, navigate])

  const loadDocuments = useCallback(() => {
    if (!kbId) return
    apiJson<{ documents: DocumentSummary[] }>(`/api/knowledge-bases/${kbId}/documents`)
      .then((data) => setList({ kbId, documents: data.documents }))
      .catch((caught: ApiError) => setError(caught.message))
  }, [kbId])

  useEffect(() => {
    loadDocuments()
  }, [loadDocuments])

  const loadStorage = useCallback(() => {
    apiJson<{ used_bytes: number; limit_bytes: number }>('/api/storage').then(setStorage)
  }, [])

  useEffect(() => {
    loadStorage()
  }, [loadStorage])

  // Cât timp un document e în lucru, lista se cere din nou la fiecare POLL_MS.
  const working = documents?.some((document) => IN_PROGRESS.includes(document.version.status))
  useEffect(() => {
    if (!working) return
    const timer = setInterval(loadDocuments, POLL_MS)
    return () => clearInterval(timer)
  }, [working, loadDocuments])

  // Fișierele pleacă pe rând, ca să nu împartă banda între ele.
  async function upload(files: File[]) {
    for (const file of files) {
      const key = nextKey.current++
      const update = (change: Partial<Upload>) =>
        setUploads((list) => list.map((item) => (item.key === key ? { ...item, ...change } : item)))
      setUploads((list) => [...list, { key, name: file.name, progress: 0, error: null }])
      if (file.size > MAX_UPLOAD_BYTES) {
        update({ error: 'Fișierul depășește 300 MB.' })
        continue
      }
      try {
        await uploadFile(`/api/knowledge-bases/${kbId}/documents`, file, (progress) =>
          update({ progress }),
        )
        setUploads((list) => list.filter((item) => item.key !== key))
        loadDocuments()
        loadStorage()
      } catch (caught) {
        update({ error: (caught as ApiError).message })
      }
    }
  }

  async function retry(versionId: string) {
    try {
      await apiJson(`/api/versions/${versionId}/retry`, { method: 'POST' })
      loadDocuments()
    } catch (caught) {
      setError((caught as ApiError).message)
    }
  }

  // Aprobarea trimite documentul la indexare; respingerea îl șterge.
  async function decide(document: DocumentSummary, decision: 'approve' | 'reject') {
    if (
      decision === 'reject' &&
      !window.confirm(`Respingi „${document.title}”? Documentul e șters definitiv.`)
    )
      return
    try {
      await api(`/api/documents/${document.id}/${decision}`, { method: 'POST' })
      loadDocuments()
      loadStorage()
    } catch (caught) {
      setError((caught as ApiError).message)
    }
  }

  async function save(document: DocumentSummary) {
    try {
      await download(`/api/documents/${document.id}/file`, `${document.title}.pdf`)
    } catch (caught) {
      setError((caught as ApiError).message)
    }
  }

  async function remove(document: DocumentSummary) {
    if (!window.confirm(`Ștergi „${document.title}”? Fișierul și fragmentele lui dispar definitiv.`)) return
    try {
      await api(`/api/documents/${document.id}`, { method: 'DELETE' })
      loadDocuments()
      loadStorage()
    } catch (caught) {
      setError((caught as ApiError).message)
    }
  }

  async function createBase(event: React.FormEvent) {
    event.preventDefault()
    if (!newName?.trim()) return
    try {
      const created = await apiJson<{ id: string }>('/api/knowledge-bases', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: newName.trim() }),
      })
      setNewName(null)
      await loadBases()
      navigate(`/kb/${created.id}`)
    } catch (caught) {
      setError((caught as ApiError).message)
    }
  }

  return (
    <div className="flex h-screen">
      <aside className="flex w-[280px] shrink-0 flex-col gap-5 border-r px-4 py-5">
        <div className="flex items-center gap-2.5 px-1">
          <Logo />
          <span className="text-lg font-semibold">Asistent documentar</span>
        </div>
        <Link to="/" className="px-2 text-sm text-muted-foreground hover:text-foreground">
          ← Înapoi la conversații
        </Link>
        <nav aria-label="Bazele mele" className="flex min-h-0 flex-1 flex-col gap-0.5 overflow-y-auto">
          <span className="px-2 pb-1.5 text-xs font-semibold text-muted-foreground">Bazele mele</span>
          {bases?.map((base) => (
            <Link
              key={base.id}
              to={`/kb/${base.id}`}
              className={cn(
                'flex items-center justify-between gap-2 rounded-2xl px-2 py-2.5 text-sm',
                base.id === kbId ? 'bg-muted font-medium' : 'hover:bg-muted',
              )}
            >
              <span className="truncate">{base.name}</span>
              {base.role && <span className="text-xs text-muted-foreground">{ROLE_NAMES[base.role]}</span>}
            </Link>
          ))}
        </nav>
        {newName === null ? (
          <Button variant="outline" className="h-11 rounded-2xl" onClick={() => setNewName('')}>
            + Bază nouă
          </Button>
        ) : (
          <form onSubmit={createBase} className="flex flex-col gap-2">
            <Input
              autoFocus
              aria-label="Numele bazei noi"
              placeholder="Numele bazei"
              maxLength={200}
              value={newName}
              onChange={(event) => setNewName(event.target.value)}
            />
            <div className="flex gap-2">
              <Button type="submit" className="flex-1">
                Creează
              </Button>
              <Button type="button" variant="ghost" onClick={() => setNewName(null)}>
                Renunță
              </Button>
            </div>
          </form>
        )}
        {storage && (
          <div className="flex flex-col gap-1.5 px-2 text-xs text-muted-foreground">
            <span>
              Spațiu folosit: {formatBytes(storage.used_bytes)} din {formatBytes(storage.limit_bytes)}
            </span>
            <div className="h-1.5 overflow-hidden rounded-full bg-muted">
              <div
                className="h-full bg-primary"
                style={{ width: `${Math.min(100, (storage.used_bytes / storage.limit_bytes) * 100)}%` }}
              />
            </div>
          </div>
        )}
      </aside>

      <main className="flex min-w-0 flex-1 flex-col gap-6 overflow-y-auto px-10 py-8">
        {bases?.length === 0 && (
          <p className="text-muted-foreground">
            Nu ești membru în nicio bază de cunoștințe. Creează una cu „+ Bază nouă”.
          </p>
        )}
        {kb && (
          <>
            <header className="flex items-end justify-between gap-4">
              <div>
                <h1 className="text-2xl font-semibold">{kb.name}</h1>
                {documents && (
                  <p className="text-sm text-muted-foreground">
                    {documents.length === 1 ? '1 document' : `${documents.length} documente`}
                  </p>
                )}
              </div>
              <div className="flex gap-2">
                {canManage && (
                  <Button asChild variant="outline" className="rounded-2xl">
                    {showMembers ? (
                      <Link to={`/kb/${kb.id}`}>Documente</Link>
                    ) : (
                      <Link to={`/kb/${kb.id}/members`}>Membri</Link>
                    )}
                  </Button>
                )}
                {canEdit && !showMembers && (
                  <Button className="rounded-2xl" onClick={() => fileInput.current?.click()}>
                    Încarcă PDF
                  </Button>
                )}
              </div>
              <input
                ref={fileInput}
                type="file"
                accept="application/pdf"
                multiple
                hidden
                onChange={(event) => {
                  upload([...(event.target.files ?? [])])
                  event.target.value = ''
                }}
              />
            </header>

            {showMembers ? (
              <MembersPanel kbId={kb.id} />
            ) : (
              <>
                {error && (
                  <p role="alert" className="text-sm text-destructive">
                    {error}
                  </p>
                )}

                {uploads.map((item) => (
                  <div key={item.key} className="flex flex-col gap-1.5 rounded-2xl border px-4 py-3 text-sm">
                    <div className="flex justify-between gap-4">
                      <span className="truncate">{item.name}</span>
                      {item.error ? (
                        <span className="flex items-center gap-3 text-destructive">
                          {item.error}
                          <button
                            className="text-muted-foreground underline"
                            onClick={() => setUploads((list) => list.filter((x) => x.key !== item.key))}
                          >
                            Închide
                          </button>
                        </span>
                      ) : (
                        <span className="text-muted-foreground">
                          se încarcă · {Math.round(item.progress * 100)}%
                        </span>
                      )}
                    </div>
                    {!item.error && (
                      <div className="h-1.5 overflow-hidden rounded-full bg-muted">
                        <div className="h-full bg-marker" style={{ width: `${item.progress * 100}%` }} />
                      </div>
                    )}
                  </div>
                ))}

                {canEdit && (
                  <div
                    className="rounded-2xl border border-dashed px-4 py-8 text-center text-sm text-muted-foreground"
                    onDragOver={(event) => event.preventDefault()}
                    onDrop={(event) => {
                      event.preventDefault()
                      upload([...event.dataTransfer.files])
                    }}
                  >
                    Trage aici fișiere PDF, de cel mult 300 MB și 300 de pagini.
                  </div>
                )}

                {documents && documents.length > 0 && (
                  <table className="w-full text-sm">
                    <thead className="text-xs text-muted-foreground">
                      <tr className="border-b">
                        <th className="py-2 font-semibold">Document</th>
                        <th className="py-2 font-semibold">Pagini</th>
                        <th className="py-2 font-semibold">Încărcat</th>
                        <th className="py-2 font-semibold">Stare</th>
                        <th className="py-2 font-semibold">Acțiuni</th>
                      </tr>
                    </thead>
                    <tbody>
                      {documents.map((document) => {
                        const label = statusLabel(document.version)
                        return (
                          <tr key={document.id} className="border-b">
                            <td className="max-w-0 truncate py-3 pr-4 font-medium">{document.title}</td>
                            <td className="py-3 pr-4">{document.version.pages_count ?? '—'}</td>
                            <td className="py-3 pr-4 whitespace-nowrap">{shortDate(document.created_at)}</td>
                            <td className="py-3 pr-4">
                              <span className={cn('rounded-full px-2.5 py-1 text-xs whitespace-nowrap', label.tone)}>
                                {label.text}
                              </span>
                              {document.version.status === 'quarantined' && (
                                <p className="mt-1 text-xs text-muted-foreground">
                                  {flaggedText(document.version.flagged_pages)}
                                </p>
                              )}
                            </td>
                            <td className="flex gap-2 py-3">
                              {canEdit && document.version.status === 'failed' && (
                                <Button variant="outline" size="sm" onClick={() => retry(document.version.id)}>
                                  Reia
                                </Button>
                              )}
                              {canManage && document.version.status === 'quarantined' && (
                                <>
                                  <Button variant="outline" size="sm" onClick={() => decide(document, 'approve')}>
                                    Aprobă
                                  </Button>
                                  <Button variant="outline" size="sm" onClick={() => decide(document, 'reject')}>
                                    Respinge
                                  </Button>
                                </>
                              )}
                              <Button variant="ghost" size="sm" onClick={() => save(document)}>
                                Descarcă
                              </Button>
                              {canManage && (
                                <Button variant="ghost" size="sm" onClick={() => remove(document)}>
                                  Șterge
                                </Button>
                              )}
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                )}
                {documents?.length === 0 && (
                  <p className="text-sm text-muted-foreground">Baza nu are încă documente.</p>
                )}
              </>
            )}
          </>
        )}
      </main>
    </div>
  )
}
