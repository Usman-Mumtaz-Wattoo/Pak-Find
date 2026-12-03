/** Client-side checks mirror the backend rules; the backend still validates everything. */

export function validateEmail(value: string): string | null {
  const v = value.trim()
  if (!v) return 'Enter your e-mail address.'
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v)) return 'Enter a valid e-mail address, like name@example.com.'
  return null
}

export function validatePassword(value: string): string | null {
  if (value.length < 8) return 'Use at least 8 characters.'
  if (new TextEncoder().encode(value).length > 72) return 'Use at most 72 bytes (shorter password).'
  if (!/[A-Za-z]/.test(value) || !/\d/.test(value)) return 'Use letters and at least one number.'
  return null
}

/** Pakistani mobile: 03XXXXXXXXX, +923XXXXXXXXX, 923XXXXXXXXX (spaces and dashes allowed). */
export function normalizePkMobile(value: string): string | null {
  const raw = value.replace(/[\s\-().]/g, '')
  let local = raw
  if (raw.startsWith('+92')) local = raw.slice(3)
  else if (raw.startsWith('0092')) local = raw.slice(4)
  else if (raw.startsWith('92') && raw.length === 12) local = raw.slice(2)
  else if (raw.startsWith('0')) local = raw.slice(1)
  return /^3\d{9}$/.test(local) ? '+92' + local : null
}

export function validatePhone(value: string): string | null {
  if (!value.trim()) return 'Enter your mobile number.'
  return normalizePkMobile(value) ? null : 'Enter a Pakistani mobile number such as 0300 1234567.'
}

export function validateName(value: string): string | null {
  const v = value.trim()
  if (v.length < 2) return 'Enter your full name.'
  if (v.length > 100) return 'Use at most 100 characters.'
  return null
}
