import proxy from '../../api/index'

describe('Vercel API proxy', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllEnvs()
  })

  it('forwards API requests and preserves auth cookies and query parameters', async () => {
    vi.stubEnv('PAKFIND_API_ORIGIN', 'https://pakfind-api.vercel.app')
    const upstream = new Response('{"ok":true}', {
      status: 200,
      headers: { 'content-type': 'application/json' },
    })
    Object.defineProperty(upstream.headers, 'getSetCookie', {
      value: () => ['access_token=app-session; Path=/; HttpOnly; Secure'],
    })
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValue(upstream)
    const request = new Request(
      'https://pakfind.vercel.app/api/index?__api_path=v1/auth/me&include=roles',
      {
        method: 'POST',
        headers: {
          authorization: 'Bearer supabase-session',
          cookie: 'csrf_token=csrf',
          'content-type': 'application/json',
        },
        body: '{"example":true}',
      },
    )

    const response = await proxy.fetch(request)
    const [destination, options] = fetchMock.mock.calls[0]!

    expect(String(destination)).toBe('https://pakfind-api.vercel.app/api/v1/auth/me?include=roles')
    expect(options?.method).toBe('POST')
    expect(new Headers(options?.headers).get('authorization')).toBe('Bearer supabase-session')
    expect(new Headers(options?.headers).get('cookie')).toBe('csrf_token=csrf')
    expect(response.headers.get('set-cookie')).toContain('access_token=app-session')
    expect(await response.text()).toBe('{"ok":true}')
  })

  it('rejects paths outside the versioned API without calling the backend', async () => {
    vi.stubEnv('PAKFIND_API_ORIGIN', 'https://pakfind-api.vercel.app')
    const fetchMock = vi.spyOn(globalThis, 'fetch')

    const response = await proxy.fetch(new Request('https://pakfind.vercel.app/api/index?__api_path=admin'))

    expect(response.status).toBe(400)
    expect(fetchMock).not.toHaveBeenCalled()
  })
})
