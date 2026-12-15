// Textul unui răspuns, cu trimiterile la surse. Fraza dinaintea unei trimiteri
// ca [2] e subliniată cu galben și are lângă ea numărul sursei; un clic pe ea
// arată sursa în panoul din dreapta.
import type { ReactNode } from 'react'
import { cn } from 'cn'

// Una sau mai multe trimiteri la rând: [1], [1][2] sau [1] [2].
const CITATIONS = /(?:\s*\[\d+\])+/g
// Sfârșitul unei propoziții în interiorul unei bucăți de text.
const SENTENCE_END = /[.!?:]\s+/g

type Props = {
  text: string
  // Numărul afișat pentru fiecare n din text: 1, 2, 3 în ordinea apariției.
  numbers: Map<number, number>
  active: number | null
  onPick: (n: number) => void
}

// Îngroșarea scrisă de model ca **text**.
function bold(text: string): ReactNode[] {
  return text.split(/\*\*(.+?)\*\*/g).map((part, i) => (i % 2 ? <strong key={i}>{part}</strong> : part))
}

function line(text: string, props: Props): ReactNode[] {
  const parts: ReactNode[] = []
  let start = 0
  for (const match of text.matchAll(CITATIONS)) {
    const ns = [...match[0].matchAll(/\d+/g)].map(Number)
    const piece = text.slice(start, match.index)
    // Se subliniază doar ultima propoziție a bucății, nu tot ce e de la
    // trimiterea anterioară încoace.
    const ends = [...piece.matchAll(SENTENCE_END)]
    const cut = ends.length ? ends[ends.length - 1].index! + ends[ends.length - 1][0].length : 0
    parts.push(...bold(piece.slice(0, cut)))
    const isActive = ns.includes(props.active ?? -1)
    parts.push(
      <button
        key={match.index}
        type="button"
        onClick={() => props.onPick(ns[0])}
        className={cn(
          'cursor-pointer bg-[linear-gradient(transparent_55%,var(--marker)_55%)] px-px text-left',
          isActive && 'bg-[linear-gradient(transparent_20%,var(--marker)_20%)]',
        )}
      >
        {bold(piece.slice(cut))}
        <sup className="pl-0.5 font-sans text-[11px] font-bold">
          {ns.map((n) => props.numbers.get(n) ?? n).join(',')}
        </sup>
      </button>,
    )
    start = match.index + match[0].length
  }
  parts.push(...bold(text.slice(start)))
  return parts
}

export function Answer(props: Props) {
  return (
    <div className="flex flex-col gap-2.5 font-serif text-base leading-[1.7]">
      {props.text
        .split('\n')
        .filter((row) => row.trim())
        .map((row, i) => {
          // Rândurile care încep cu „- ” sau „* ” sunt elemente de listă.
          const item = row.match(/^\s*[-*]\s+(.*)$/)
          return item ? (
            <p key={i} className="pl-4 -indent-3">
              • {line(item[1], props)}
            </p>
          ) : (
            <p key={i}>{line(row, props)}</p>
          )
        })}
    </div>
  )
}
