import { describe, expect, it } from 'vitest'
import { safeUrl } from './utils'

describe('Phase 2 Financial Intelligence helpers', () => {
  it('validates official citation URLs safely', () => {
    expect(safeUrl('https://www.ril.com/reports/RIL-Integrated-Annual-Report-2025-26.pdf')).toBe(
      'https://www.ril.com/reports/RIL-Integrated-Annual-Report-2025-26.pdf',
    )
    expect(safeUrl('javascript:alert(1)')).toBeUndefined()
    expect(safeUrl(null)).toBeUndefined()
  })
})
