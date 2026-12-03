/**
 * Central API client.
 *
 * - Cookies carry the session (HTTP-only access/refresh tokens); requests use
 *   `credentials: 'include'`.
 * - Every write sends `X-CSRF-Token`. The value comes from the `X-CSRF-Token`
 *   response header (login/refresh/change-password) or the readable `csrf_token` cookie.
 * - On 401 the client refreshes once (a single shared refresh for concurrent
 *   requests, because each refresh token works only once) and retries.
 * - Errors become `ApiError` with the backend's message, code and request id.
 */

const BASE = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '') + '/api/v1'

export class ApiError extends Error {
  status: number
  code: string
  requestId?: string
  fieldErrors: Record<string, string>
  retryAfter?: number

  constructor(status: number, message: string, code = 'error', requestId?: string, fieldErrors: Record<string, string> = {}, retryAfter?: number) {
    super(message)
    this.status = status
    this.code = code
    this.requestId = requestId
    this.fieldErrors = fieldErrors
    this.retryAfter = retryAfter
  }
}

let csrfToken: string | null = null

function readCsrfCookie(): string | null {
  const match = document.cookie.match(/(?:^|;\s*)csrf_token=([^;]+)/)
  return match ? decodeURIComponent(match[1]) : null
}

function rememberCsrf(response: Response) {
  const value = response.headers.get('X-CSRF-Token')
  if (value) csrfToken = value
}

export function clearCsrf() {
  csrfToken = null
}

type Query = Record<string, string | number | boolean | undefined | null | (string | number)[]>

export function buildQuery(query?: Query): string {
  if (!query) return ''
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === '') continue
    if (Array.isArray(value)) value.forEach((v) => params.append(key, String(v)))
    else params.append(key, String(value))
  }
  const text = params.toString()
  return text ? `?${text}` : ''
}

const FIELD_LABELS: Record<string, string> = {}

function messageFromBody(body: unknown, status: number): { message: string; code: string; requestId?: string; fields: Record<string, string> } {
  const fields: Record<string, string> = {}
  if (body && typeof body === 'object') {
    const b = body as { detail?: unknown; error?: string; request_id?: string }
    if (Array.isArray(b.detail)) {
      for (const item of b.detail as { loc?: (string | number)[]; msg?: string }[]) {
        const key = String(item.loc?.[item.loc.length - 1] ?? 'form')
        fields[key] = (item.msg ?? 'Invalid value').replace(/^Value error, /, '')
      }
      const first = Object.entries(fields)[0]
      return {
        message: first ? `${FIELD_LABELS[first[0]] ?? 'Please check the form'}: ${first[1]}` : 'Please check the form.',
        code: b.error ?? 'validation_error',
        requestId: b.request_id,
        fields,
      }
    }
    if (typeof b.detail === 'string') return { message: b.detail, code: b.error ?? 'error', requestId: b.request_id, fields }
  }
  if (status >= 500) return { message: 'The server could not complete the request. Try again in a moment.', code: 'internal_error', fields }
  return { message: `Request failed (HTTP ${status}).`, code: 'error', fields }
}

let refreshing: Promise<boolean> | null = null

async function refreshSession(): Promise<boolean> {
  if (!refreshing) {
    refreshing = (async () => {
      try {
        const res = await fetch(`${BASE}/auth/refresh`, {
          method: 'POST',
          credentials: 'include',
          headers: { 'X-CSRF-Token': csrfToken ?? readCsrfCookie() ?? '' },
        })
        if (res.ok) rememberCsrf(res)
        return res.ok
      } catch {
        return false
      } finally {
        setTimeout(() => {
          refreshing = null
        }, 0)
      }
    })()
  }
  return refreshing
}

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE'
  body?: unknown
  bearerToken?: string
  /** Multipart upload (files). The browser sets the multipart boundary itself. */
  form?: FormData
  query?: Query
  /** Skip the automatic refresh-and-retry (used by auth endpoints themselves). */
  noRefresh?: boolean
  signal?: AbortSignal
}

export async function api<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = options.method ?? 'GET'
  const send = async (): Promise<Response> => {
    const headers: Record<string, string> = { Accept: 'application/json' }
    if (options.body !== undefined && !options.form) headers['Content-Type'] = 'application/json'
    if (options.bearerToken) headers.Authorization = `Bearer ${options.bearerToken}`
    if (method !== 'GET') {
      const token = csrfToken ?? readCsrfCookie()
      if (token) headers['X-CSRF-Token'] = token
    }
    return fetch(`${BASE}${path}${buildQuery(options.query)}`, {
      method,
      headers,
      credentials: 'include',
      body: options.form ?? (options.body === undefined ? undefined : JSON.stringify(options.body)),
      signal: options.signal,
    })
  }

  let response: Response
  try {
    response = await send()
  } catch (error) {
    if ((error as Error).name === 'AbortError') throw error
    throw new ApiError(0, 'Could not reach PakFind. Check your connection and try again.', 'network_error')
  }
  if (response.status === 401 && !options.noRefresh && (await refreshSession())) {
    response = await send()
  }
  rememberCsrf(response)
  if (response.status === 204) return undefined as T
  const text = await response.text()
  let body: unknown = null
  try {
    body = text ? JSON.parse(text) : null
  } catch {
    body = null
  }
  if (!response.ok) {
    const { message, code, requestId, fields } = messageFromBody(body, response.status)
    const retry = Number(response.headers.get('Retry-After') ?? '') || undefined
    throw new ApiError(response.status, message, code, requestId, fields, retry)
  }
  return body as T
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return error.requestId && error.status >= 500 ? `${error.message} (reference ${error.requestId})` : error.message
  }
  if (error instanceof Error && error.message) return error.message
  return 'Something went wrong. Try again.'
}

/** Turns an API-relative link from a response (e.g. "/api/v1/brand-listings/…/visit") into a URL the browser can open. */
export function apiHref(apiPath: string): string {
  return apiPath.startsWith('/api/v1') ? BASE + apiPath.slice('/api/v1'.length) : apiPath
}
