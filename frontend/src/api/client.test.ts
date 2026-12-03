import { ApiError, api, buildQuery } from './client'

function json(status: number, body: unknown, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', ...headers } })
}

describe('api client', () => {
  afterEach(() => vi.restoreAllMocks())

  it('builds query strings with repeated keys and skips empty values', () => {
    expect(buildQuery({ ids: ['a', 'b'], q: '', page: 2, x: undefined })).toBe('?ids=a&ids=b&page=2')
  })

  it('sends the CSRF header remembered from a response on writes', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch')
    fetchMock.mockResolvedValueOnce(json(200, { ok: 1 }, { 'X-CSRF-Token': 'tok123' }))
    fetchMock.mockResolvedValueOnce(json(200, { ok: 2 }))
    await api('/auth/login', { method: 'POST', body: {} })
    await api('/auth/me', { method: 'PATCH', body: { full_name: 'A B' } })
    const headers = fetchMock.mock.calls[1][1]!.headers as Record<string, string>
    expect(headers['X-CSRF-Token']).toBe('tok123')
    expect(fetchMock.mock.calls[1][1]!.credentials).toBe('include')
  })

  it('sends an explicit bearer token when exchanging an external auth session', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValue(json(200, { ok: true }))
    await api('/auth/supabase/session', {
      method: 'POST',
      bearerToken: 'supabase-token',
      noRefresh: true,
    })
    const headers = fetchMock.mock.calls[0][1]!.headers as Record<string, string>
    expect(headers.Authorization).toBe('Bearer supabase-token')
  })

  it('refreshes once on 401 and retries; concurrent requests share one refresh', async () => {
    const calls: string[] = []
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input)
      calls.push(url)
      if (url.endsWith('/auth/refresh')) return json(200, {})
      const seen = calls.filter((c) => c === url).length
      return seen === 1 ? json(401, { detail: 'expired', error: 'unauthenticated' }) : json(200, { url })
    })
    const [a, b] = await Promise.all([api<{ url: string }>('/one'), api<{ url: string }>('/two')])
    expect(a.url).toMatch(/\/one$/)
    expect(b.url).toMatch(/\/two$/)
    expect(calls.filter((c) => c.endsWith('/auth/refresh'))).toHaveLength(1)
  })

  it('turns error bodies into ApiError with field messages and request id', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      json(422, { detail: [{ loc: ['body', 'phone_number'], msg: 'Value error, Enter a Pakistani mobile number' }], error: 'validation_error', request_id: 'r1' }),
    )
    const error = (await api('/auth/register', { method: 'POST', body: {}, noRefresh: true }).catch((e: unknown) => e)) as ApiError
    expect(error).toBeInstanceOf(ApiError)
    expect(error.status).toBe(422)
    expect(error.fieldErrors.phone_number).toBe('Enter a Pakistani mobile number')
    expect(error.requestId).toBe('r1')
  })

  it('reports Retry-After on 429', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(json(429, { detail: 'Please wait', error: 'rate_limited' }, { 'Retry-After': '42' }))
    const error = (await api('/auth/email/send-code', { method: 'POST', body: {}, noRefresh: true }).catch((e: unknown) => e)) as ApiError
    expect(error.retryAfter).toBe(42)
  })
})
