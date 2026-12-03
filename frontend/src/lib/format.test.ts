import { formatPKR, humanize, rupeesToPaisa } from './format'
import { normalizePkMobile, validateEmail, validatePassword, validatePhone } from './validation'

describe('money', () => {
  it('formats paisa as rupees', () => {
    expect(formatPKR(649000)).toBe('Rs 6,490')
    expect(formatPKR(65050)).toBe('Rs 650.50')
    expect(formatPKR(null)).toBe('—')
  })
  it('parses rupee input to paisa without floats leaking', () => {
    expect(rupeesToPaisa('1,500')).toBe(150000)
    expect(rupeesToPaisa('19.99')).toBe(1999)
    expect(rupeesToPaisa('abc')).toBeNull()
    expect(rupeesToPaisa('1.234')).toBeNull()
  })
  it('humanizes status codes', () => {
    expect(humanize('out_for_delivery')).toBe('Out for delivery')
  })
})

describe('validation mirrors the backend', () => {
  it('normalises Pakistani mobile numbers like the API', () => {
    expect(normalizePkMobile('0300 1234567')).toBe('+923001234567')
    expect(normalizePkMobile('+92-300-1234567')).toBe('+923001234567')
    expect(normalizePkMobile('923001234567')).toBe('+923001234567')
    expect(normalizePkMobile('0423 1234567')).toBeNull()
    expect(validatePhone('12345')).not.toBeNull()
  })
  it('checks e-mail and password rules', () => {
    expect(validateEmail('a@b.pk')).toBeNull()
    expect(validateEmail('nope')).not.toBeNull()
    expect(validatePassword('short1')).not.toBeNull()
    expect(validatePassword('lettersonly')).not.toBeNull()
    expect(validatePassword('Good1pass')).toBeNull()
    expect(validatePassword('a1' + 'é'.repeat(40))).not.toBeNull() // > 72 bytes
  })
})
