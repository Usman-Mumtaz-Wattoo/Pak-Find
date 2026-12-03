const requestHeaders = [
  'accept',
  'authorization',
  'content-type',
  'cookie',
  'range',
  'x-csrf-token',
  'x-forwarded-for',
  'x-request-id',
]
const responseHeaders = [
  'cache-control',
  'content-disposition',
  'content-range',
  'content-type',
  'etag',
  'retry-after',
  'x-request-id',
]

export default {
  async fetch(request: Request): Promise<Response> {
    const apiOrigin = process.env.PAKFIND_API_ORIGIN
    if (!apiOrigin) {
      return Response.json({ detail: 'The PakFind API origin is not configured.' }, { status: 503 })
    }

    const incomingUrl = new URL(request.url)
    const apiPath = incomingUrl.searchParams.get('__api_path')
    if (
      !apiPath ||
      !apiPath.startsWith('v1/') ||
      apiPath.split('/').some((segment) => !segment || segment === '.' || segment === '..') ||
      apiPath.includes('\\')
    ) {
      return Response.json({ detail: 'Invalid API route.' }, { status: 400 })
    }

    let destination: URL
    try {
      const origin = new URL(apiOrigin)
      if (
        origin.protocol !== 'https:' ||
        origin.username ||
        origin.password ||
        origin.pathname !== '/' ||
        origin.search ||
        origin.hash
      ) {
        throw new Error('Invalid API origin')
      }
      destination = new URL(`/api/${apiPath}`, origin)
    } catch {
      return Response.json({ detail: 'PAKFIND_API_ORIGIN must be an HTTPS origin.' }, { status: 500 })
    }

    for (const [name, value] of incomingUrl.searchParams) {
      if (name !== '__api_path') destination.searchParams.append(name, value)
    }

    const headers = new Headers()
    for (const name of requestHeaders) {
      const value = request.headers.get(name)
      if (value) headers.set(name, value)
    }

    try {
      const upstream = await fetch(destination, {
        method: request.method,
        headers,
        body: ['GET', 'HEAD'].includes(request.method) ? undefined : await request.arrayBuffer(),
      })
      const outgoingHeaders = new Headers()
      for (const name of responseHeaders) {
        const value = upstream.headers.get(name)
        if (value) outgoingHeaders.set(name, value)
      }
      for (const cookie of upstream.headers.getSetCookie()) {
        outgoingHeaders.append('set-cookie', cookie)
      }

      const body = ['HEAD', '204', '304'].includes(String(upstream.status)) ? null : upstream.body
      return new Response(body, { status: upstream.status, headers: outgoingHeaders })
    } catch (error) {
      console.error('PakFind API proxy request failed.', error)
      return Response.json({ detail: 'The PakFind API is temporarily unavailable.' }, { status: 502 })
    }
  },
}
