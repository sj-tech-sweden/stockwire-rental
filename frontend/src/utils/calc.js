// A small calculator for number fields: "120+30", "(300-45)/2", "2,5*40". A real parser, not
// eval. A leading + * or / works on the value the field had ("+50" adds 50 to it).

const TOKEN = /\s*(\d+(?:[.,]\d+)?|[+\-*/×÷x:()])/y

function tokens(text) {
  const out = []
  TOKEN.lastIndex = 0
  let at = 0
  const source = String(text).replace(/−/g, '-')
  while (at < source.length) {
    if (/\s/.test(source[at])) { at += 1; continue }
    TOKEN.lastIndex = at
    const match = TOKEN.exec(source)
    if (!match) return null
    out.push(match[1])
    at = TOKEN.lastIndex
  }
  return out
}

// Recursive descent: expr = term (('+'|'-') term)*, term = factor (('*'|'/') factor)*, factor = '-' factor | number | '(' expr ')'.
function parse(list) {
  let i = 0
  const peek = () => list[i]
  const take = () => list[i++]
  function factor() {
    const t = take()
    if (t === undefined) throw new Error('end')
    if (t === '-') return -factor()
    if (t === '+') return factor()
    if (t === '(') {
      const value = expr()
      if (take() !== ')') throw new Error('paren')
      return value
    }
    if (/^\d/.test(t)) return Number(t.replace(',', '.'))
    throw new Error('token')
  }
  function term() {
    let value = factor()
    while (['*', '×', 'x', '/', '÷', ':'].includes(peek())) {
      const op = take()
      const right = factor()
      if (['*', '×', 'x'].includes(op)) value *= right
      else if (right === 0) throw new Error('zero')
      else value /= right
    }
    return value
  }
  function expr() {
    let value = term()
    while (peek() === '+' || peek() === '-') value = take() === '+' ? value + term() : value - term()
    return value
  }
  const value = expr()
  if (i !== list.length) throw new Error('rest')
  return value
}

// The number an entry stands for, or null when it is not one. `current` is what the field held.
export function calculate(text, current = null) {
  const source = String(text ?? '').trim()
  if (!source) return null
  const list = tokens(source)
  if (!list || !list.length) return null
  if (current != null && Number.isFinite(Number(current)) && ['+', '*', '×', '/', '÷', ':'].includes(list[0])) {
    // A negative value goes in brackets, so "+50" on -30 is (-30)+50.
    const cur = Number(current)
    list.unshift(...(cur < 0 ? ['(', '-', String(Math.abs(cur)), ')'] : [String(cur)]))
  }
  try {
    const value = parse(list)
    return Number.isFinite(value) ? Math.round(value * 1000) / 1000 : null
  } catch {
    return null
  }
}

// Does the entry need working out (is it more than a plain number)?
export const isExpression = text => /[+\-*/×÷:()]|\dx\d/.test(String(text ?? '').trim().replace(/^-/, ''))
