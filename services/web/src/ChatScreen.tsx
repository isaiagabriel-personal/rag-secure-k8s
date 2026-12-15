// Ecranul de chat: bazele în care se caută, conversația, întrebarea și
// sursele citate în răspunsul ales.
import { type KeyboardEvent, useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router'
import { cn } from 'cn'
import { apiJson } from '@/api'
import { ask } from '@/ask'
import { Answer } from '@/Answer'
import { numberSources } from '@/citations'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'
import { Sidebar } from '@/Sidebar'
import type { ConversationSummary, KnowledgeBase, Message, Source } from '@/types'

// Câte baze primește o întrebare: limita din AskRequest, în api.
const MAX_BASES = 10

// Un schimb afișat: întrebarea, pașii prin care trece cererea și răspunsul.
type Exchange = {
  key: string
  question: string
  steps: string[]
  answer: string
  sources: Source[]
  error: string | null
  pending: boolean
}

function fromMessage(message: Message): Exchange {
  return { key: message.id, ...message, steps: [], error: null, pending: false }
}

export function ChatScreen() {
  const { conversationId = null } = useParams()
  const navigate = useNavigate()
  const [bases, setBases] = useState<KnowledgeBase[] | null>(null)
  const [selected, setSelected] = useState<string[]>([])
  const [conversations, setConversations] = useState<ConversationSummary[]>([])
  const [exchanges, setExchanges] = useState<Exchange[]>([])
  const [question, setQuestion] = useState('')
  // Răspunsul ale cărui surse apar în dreapta și sursa aleasă din el.
  const [shown, setShown] = useState<{ exchange: string; n: number | null } | null>(null)
  // Conversația creată chiar acum: schimburile ei sunt deja pe ecran.
  const created = useRef<string | null>(null)
  // Capătul conversației, adus în vedere când apare ceva nou.
  const end = useRef<HTMLFormElement>(null)
  // Textele fragmentelor deschise, după chunk_id; null dacă nu s-au putut citi.
  const [texts, setTexts] = useState<Record<string, string | null>>({})
  const busy = exchanges.some((exchange) => exchange.pending)

  const loadConversations = useCallback(() => {
    apiJson<{ conversations: ConversationSummary[] }>('/api/conversations').then((data) =>
      setConversations(data.conversations),
    )
  }, [])

  useEffect(() => {
    loadConversations()
    apiJson<{ knowledge_bases: KnowledgeBase[] }>('/api/knowledge-bases').then((data) => {
      setBases(data.knowledge_bases)
      // La început se caută în bazele în care contul e membru, cel mult
      // MAX_BASES. Un administrator le vede pe toate, dar nu le alege pe toate.
      // O conversație veche deschisă înaintea listei și-a ales deja bazele.
      setSelected((current) =>
        current.length > 0
          ? current
          : data.knowledge_bases
          .filter((kb) => kb.role !== null)
          .slice(0, MAX_BASES)
              .map((kb) => kb.id),
      )
    })
  }, [loadConversations])

  useEffect(() => {
    if (conversationId !== null && conversationId === created.current) return
    created.current = null
    setShown(null)
    if (conversationId === null) {
      setExchanges([])
      return
    }
    apiJson<{ messages: Message[] }>(`/api/conversations/${conversationId}`)
      .then((data) => {
        const loaded = data.messages.map(fromMessage)
        setExchanges(loaded)
        if (loaded.length) {
          setShown({ exchange: loaded[loaded.length - 1].key, n: null })
          // Continuarea caută în bazele ultimei întrebări.
          setSelected(data.messages[data.messages.length - 1].kb_ids)
        }
      })
      .catch(() => navigate('/', { replace: true }))
  }, [conversationId, navigate])

  useEffect(() => {
    end.current?.scrollIntoView({ block: 'end' })
  }, [exchanges])

  // Schimbă doar schimbul cu cheia dată.
  function update(key: string, change: (exchange: Exchange) => Partial<Exchange>) {
    setExchanges((all) => all.map((e) => (e.key === key ? { ...e, ...change(e) } : e)))
  }

  async function send() {
    const text = question.trim()
    // Doar bazele în care contul mai are acces: dintr-o conversație veche
    // poate rămâne una din care a fost scos între timp.
    const available = selected.filter((id) => bases?.some((kb) => kb.id === id))
    if (!text || busy || available.length === 0) return
    const key = crypto.randomUUID()
    setQuestion('')
    setExchanges((all) => [
      ...all,
      { key, question: text, steps: [], answer: '', sources: [], error: null, pending: true },
    ])
    try {
      await ask({ question: text, kb_ids: available, conversation_id: conversationId }, (event) => {
        if (event.kind === 'status') update(key, (e) => ({ steps: [...e.steps, event.text] }))
        if (event.kind === 'text') update(key, (e) => ({ answer: e.answer + event.text }))
        if (event.kind === 'error') update(key, () => ({ error: event.detail }))
        if (event.kind === 'done') {
          update(key, () => ({ sources: event.sources }))
          setShown({ exchange: key, n: null })
          if (conversationId === null) {
            created.current = event.conversation_id
            navigate(`/c/${event.conversation_id}`, { replace: true })
          }
          loadConversations()
        }
      })
    } catch (caught) {
      update(key, () => ({ error: caught instanceof Error ? caught.message : 'Cererea nu a reușit.' }))
    } finally {
      update(key, () => ({ pending: false }))
    }
  }

  // Enter trimite întrebarea; Shift+Enter trece pe rândul următor.
  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      send()
    }
  }

  function toggle(id: string) {
    setSelected((ids) =>
      ids.includes(id) ? ids.filter((x) => x !== id) : ids.length < MAX_BASES ? [...ids, id] : ids,
    )
  }

  const shownExchange = exchanges.find((e) => e.key === shown?.exchange)
  const shownNumbers = numberSources(shownExchange?.answer ?? '')
  const shownSources = [...(shownExchange?.sources ?? [])].sort(
    (a, b) => (shownNumbers.get(a.n) ?? a.n) - (shownNumbers.get(b.n) ?? b.n),
  )
  const picked = shownSources.find((source) => source.n === shown?.n)

  // Textul sursei alese se cere abia acum, iar api-ul verifică din nou
  // dacă contul mai are acces la baza ei.
  useEffect(() => {
    if (!picked || picked.chunk_id in texts) return
    apiJson<{ text: string }>(`/api/chunks/${picked.chunk_id}`)
      .then((chunk) => setTexts((all) => ({ ...all, [picked.chunk_id]: chunk.text })))
      .catch(() => setTexts((all) => ({ ...all, [picked.chunk_id]: null })))
  }, [picked, texts])

  return (
    <div className="flex h-screen">
      <Sidebar conversations={conversations} activeId={conversationId} />
      <main className="flex min-w-0 flex-1 flex-col">
        <header className="flex flex-wrap items-center gap-2.5 border-b px-8 py-4">
          <span className="text-[13px] text-muted-foreground">Caută în:</span>
          {bases?.map((kb) => (
            <button
              key={kb.id}
              type="button"
              aria-pressed={selected.includes(kb.id)}
              onClick={() => toggle(kb.id)}
              className={cn(
                'h-[30px] rounded-full px-3 text-[13px] font-medium',
                selected.includes(kb.id) ? 'bg-muted' : 'border border-dashed border-muted-foreground text-muted-foreground',
              )}
            >
              {kb.name}
            </button>
          ))}
          {bases?.length === 0 && (
            <span className="text-[13px]">
              Nu ești membru în nicio bază de cunoștințe. Cere proprietarului unei baze să te adauge.
            </span>
          )}
        </header>

        <div className="flex min-h-0 flex-1 gap-8 overflow-y-auto px-8 py-7">
          <section aria-label="Conversația" className="flex max-w-[740px] min-w-0 flex-1 flex-col gap-5">
            {exchanges.length === 0 && (
              <p className="text-muted-foreground">Pune o întrebare despre documentele din bazele alese.</p>
            )}
            {exchanges.map((exchange) => (
              <div key={exchange.key} className="flex flex-col gap-3">
                <div className="max-w-[80%] self-end rounded-2xl bg-muted px-4 py-3 text-[15px] leading-normal">
                  {exchange.question}
                </div>
                {exchange.pending && !exchange.answer && (
                  <div role="status" className="flex flex-wrap gap-x-4 gap-y-2 text-[13px] text-muted-foreground">
                    {exchange.steps.map((step, i) => (
                      <span key={i} className={cn(i === exchange.steps.length - 1 && 'font-semibold text-foreground')}>
                        {step.charAt(0).toUpperCase() + step.slice(1)}
                      </span>
                    ))}
                    {exchange.steps.length === 0 && <span>Se trimite întrebarea…</span>}
                  </div>
                )}
                {exchange.answer && (
                  <Answer
                    text={exchange.answer}
                    numbers={numberSources(exchange.answer)}
                    active={shown?.exchange === exchange.key ? shown.n : null}
                    onPick={(n) => setShown({ exchange: exchange.key, n })}
                  />
                )}
                {exchange.error && (
                  <div role="alert" className="rounded-lg bg-red-100 px-3 py-2.5 text-[13px] text-red-900">
                    {exchange.error}
                  </div>
                )}
              </div>
            ))}

            <form
              ref={end}
              className="mt-2 flex flex-col gap-2"
              onSubmit={(event) => {
                event.preventDefault()
                send()
              }}
            >
              <label htmlFor="question" className="text-[13px] font-medium text-muted-foreground">
                Întrebarea ta
              </label>
              <div className="flex items-end gap-2.5 rounded-[18px] border p-2.5">
                <Textarea
                  id="question"
                  rows={2}
                  maxLength={1000}
                  value={question}
                  onChange={(event) => setQuestion(event.target.value)}
                  onKeyDown={onKeyDown}
                  placeholder="Scrie o întrebare despre documente…"
                  className="min-h-0 flex-1 resize-none border-0 text-[15px] shadow-none focus-visible:ring-0"
                />
                <Button
                  type="submit"
                  aria-label="Trimite întrebarea"
                  disabled={busy || !question.trim() || selected.length === 0}
                  className="size-11 shrink-0 rounded-full"
                >
                  →
                </Button>
              </div>
              <span className="text-xs text-muted-foreground">
                Răspunsurile vin doar din documentele bazelor selectate.
              </span>
            </form>
          </section>

          {shownSources.length > 0 && (
            <aside aria-label="Surse" className="flex w-[340px] shrink-0 flex-col gap-4">
              <h2 className="text-lg font-semibold">Surse citate</h2>
              {shownSources.map((source) => (
                <article
                  key={source.n}
                  onClick={() => setShown({ exchange: shown!.exchange, n: source.n })}
                  className={cn(
                    'flex cursor-pointer flex-col gap-2 rounded-2xl border p-4',
                    shown?.n === source.n && 'border-2 border-foreground',
                  )}
                >
                  <span className="flex items-center gap-2 text-xs text-muted-foreground">
                    <span className="rounded bg-marker px-1.5 font-bold text-foreground">
                      {shownNumbers.get(source.n) ?? source.n}
                    </span>
                    pagina {source.page_no}
                  </span>
                  <span className="text-[15px] leading-snug font-semibold">{source.document_title}</span>
                  {source.title !== source.document_title && (
                    <span className="text-[13px] text-muted-foreground">{source.title}</span>
                  )}
                  {shown?.n === source.n && (
                    <p className="max-h-80 overflow-y-auto font-serif text-sm leading-relaxed whitespace-pre-line">
                      {source.chunk_id in texts
                        ? (texts[source.chunk_id] ?? 'Fragmentul nu mai poate fi citit.')
                        : 'Se încarcă fragmentul…'}
                    </p>
                  )}
                </article>
              ))}
            </aside>
          )}
        </div>
      </main>
    </div>
  )
}
