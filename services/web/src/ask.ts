// Trimiterea unei întrebări și citirea răspunsului, care vine ca flux SSE:
// blocuri „event: <tip>\ndata: <json>\n\n”, pe măsură ce api-ul lucrează.
import { api } from '@/api'
import type { Source } from '@/types'

export type AskEvent =
  | { kind: 'status'; text: string }
  | { kind: 'text'; text: string }
  | { kind: 'done'; conversation_id: string; message_id: string; sources: Source[] }
  | { kind: 'error'; detail: string }

export async function ask(
  body: { question: string; kb_ids: string[]; conversation_id: string | null },
  onEvent: (event: AskEvent) => void,
) {
  // EventSource, unealta browserului pentru SSE, știe doar GET; întrebarea
  // pleacă prin POST, deci fluxul se citește de mână.
  const response = await api('/api/ask', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) return
    buffer += value
    // Un bloc se termină cu un rând gol. Ultima bucată poate fi neterminată
    // și rămâne în buffer până vine restul.
    const blocks = buffer.split('\n\n')
    buffer = blocks.pop()!
    for (const block of blocks) {
      const kind = block.match(/^event: (.*)$/m)?.[1]
      const data = block.match(/^data: (.*)$/m)?.[1]
      if (kind && data) onEvent({ kind, ...JSON.parse(data) } as AskEvent)
    }
  }
}
