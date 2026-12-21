import { describe, expect, it } from 'vitest'
import { calculate, isExpression } from '../../src/utils/calc'

describe('calculate', () => {
  it('reads plain numbers, also with a decimal comma', () => {
    expect(calculate('120')).toBe(120)
    expect(calculate(' -45 ')).toBe(-45)
    expect(calculate('2,5')).toBe(2.5)
  })
  it('adds, subtracts, multiplies and divides with the usual order and brackets', () => {
    expect(calculate('120+30')).toBe(150)
    expect(calculate('2+3*4')).toBe(14)
    expect(calculate('(300-45)/2')).toBe(127.5)
    expect(calculate('2 × 45')).toBe(90)
    expect(calculate('90 ÷ 4')).toBe(22.5)
    expect(calculate('3x40')).toBe(120)
    expect(calculate('10--5')).toBe(15)
    expect(calculate('1/3')).toBe(0.333)
  })
  it('works on the current value when it starts with an operator', () => {
    expect(calculate('+50', 100)).toBe(150)
    expect(calculate('*2', 40)).toBe(80)
    expect(calculate('/4', 100)).toBe(25)
    expect(calculate('-20', 100)).toBe(-20) // a minus is a negative number
    expect(calculate('+50')).toBe(50) // nothing to add to
  })
  it('gives null for what is not a sum', () => {
    for (const bad of ['', 'abc', '1+', '(1+2', '1/0', '1 2', '5**2', '2+*3']) expect(calculate(bad)).toBeNull()
  })
  it('knows whether an entry needs working out', () => {
    expect(isExpression('120')).toBe(false)
    expect(isExpression('-5')).toBe(false)
    expect(isExpression('120+30')).toBe(true)
    expect(isExpression('(2)')).toBe(true)
  })
})

describe('a leading operator on a negative value', () => {
  it('works on what the field held, however it is signed', () => {
    expect(calculate('+50', -30)).toBe(20)
    expect(calculate('*2', -30)).toBe(-60)
    expect(calculate('/2', -30)).toBe(-15)
    expect(calculate('+0.5', -2.5)).toBe(-2)
    expect(calculate('+50', 30)).toBe(80)
  })
})
