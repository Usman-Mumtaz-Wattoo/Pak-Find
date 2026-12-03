import { apiHref } from '../api/client'

/** Image URL for <img src>: PakFind-hosted photos ("/api/v1/media/…") follow the API base URL. */
export function mediaSrc(url: string | null | undefined): string | undefined {
  if (!url) return undefined
  return url.startsWith('/api/v1/') ? apiHref(url) : url
}
