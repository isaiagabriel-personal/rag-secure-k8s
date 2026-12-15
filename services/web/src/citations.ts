// Numerotează sursele în ordinea în care apar în text: modelul scrie numerele
// fragmentelor primite (de exemplu [3] și [7]), utilizatorul vede 1 și 2.
export function numberSources(text: string): Map<number, number> {
  const numbers = new Map<number, number>()
  for (const match of text.matchAll(/\[(\d+)\]/g)) {
    const n = Number(match[1])
    if (!numbers.has(n)) numbers.set(n, numbers.size + 1)
  }
  return numbers
}
