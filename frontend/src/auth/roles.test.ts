import { describe, expect, it } from 'vitest'
import type { User } from '../api/types'
import { landingFor, safeNext } from './roles'

const base: User = { id: '1', email: 'a@b.pk', full_name: 'A B', is_email_verified: true, is_phone_verified: true, account_status: 'active', roles: ['buyer'] }

describe('landingFor (post-login redirect by backend role)', () => {
  it('sends admins to /admin', () => expect(landingFor({ ...base, roles: ['admin'] }, null)).toBe('/admin'))
  it('sends sellers to /seller', () => expect(landingFor({ ...base, roles: ['seller'] }, null)).toBe('/seller'))
  it('sends verified buyers to the shopping homepage', () => expect(landingFor(base, null)).toBe('/'))
  it('asks unverified e-mails to verify first', () => expect(landingFor({ ...base, is_email_verified: false }, null)).toMatch(/^\/verify-email/))
  it('asks buyers with an unverified phone to verify it', () => expect(landingFor({ ...base, phone_number: '+923001234567', is_phone_verified: false }, null)).toBe('/verify-phone'))
  it('ignores a next link into a dashboard the account cannot use', () => {
    expect(landingFor(base, '/admin/users')).toBe('/')
    expect(landingFor(base, '/seller')).toBe('/')
  })
  it('honours a safe next link', () => expect(landingFor(base, '/products?query=rice')).toBe('/products?query=rice'))
  it('rejects open redirects', () => {
    expect(safeNext('//evil.example')).toBeNull()
    expect(safeNext('https://evil.example')).toBeNull()
  })
})
