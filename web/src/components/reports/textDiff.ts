export type DiffRun = { text: string; changed: boolean }
export type TextComparison = { before: DiffRun[]; after: DiffRun[] }

// Retain the exact original text on each side. Never interpret a change as a business rule.
export function diffText(before: string, after: string): TextComparison {
  const result: TextComparison = { before: [], after: [] }
  function append(runs: DiffRun[], text: string, changed: boolean) {
    if (!text) return
    const last = runs[runs.length - 1]
    if (last?.changed === changed) last.text += text
    else runs.push({text, changed})
  }
  function common(text: string) {
    append(result.before, text, false)
    append(result.after, text, false)
  }
  const a = Array.from(before), b = Array.from(after)
  let start = 0, endA = a.length, endB = b.length
  while (start < endA && start < endB && a[start] === b[start]) start++
  while (endA > start && endB > start && a[endA - 1] === b[endB - 1]) {
    endA--
    endB--
  }
  common(a.slice(0, start).join(''))
  const m = endA - start, n = endB - start
  // Bound the matrix even for long governance clauses and unbroken identifiers.
  if (!m || !n || (m + 1) * (n + 1) > 250_000) {
    append(result.before, a.slice(start, endA).join(''), true)
    append(result.after, b.slice(start, endB).join(''), true)
  } else {
    const width = n + 1
    const length = new Uint16Array((m + 1) * width)
    for (let i = m - 1; i >= 0; i--) {
      for (let j = n - 1; j >= 0; j--) {
        const k = i * width + j
        length[k] = a[start + i] === b[start + j]
          ? 1 + length[k + width + 1] : Math.max(length[k + width], length[k + 1])
      }
    }
    for (let i = 0, j = 0; i < m || j < n;) {
      const k = i * width + j
      if (i < m && j < n && a[start + i] === b[start + j]) {
        common(a[start + i++])
        j++
      } else if (j === n || (i < m && length[k + width] >= length[k + 1])) {
        append(result.before, a[start + i++], true)
      } else {
        append(result.after, b[start + j++], true)
      }
    }
  }
  common(a.slice(endA).join(''))
  return result
}
