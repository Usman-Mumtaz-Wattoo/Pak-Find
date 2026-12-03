/**
 * Recently viewed products for visitors who are not signed in.
 *
 * Signed-in shoppers keep their history on the server (`POST /products/{id}/view`,
 * `GET /products/recently-viewed`). Guests get the same list kept in this browser only:
 * product id, slug, title, list price and photo URL as shown at the time of viewing.
 * Prices shown from this list are labelled as "when viewed"; the product page always
 * reloads the live price from the server.
 */
import type { RecentlyViewedItem } from '../api/types'

const KEY = 'pakfind.recentlyViewed'
const LIMIT = 12

export interface GuestViewedInput {
  product_id: string
  product_slug: string
  product_title: string
  base_price_paisa: number
  primary_image_url?: string | null
  in_stock: boolean
}

function read(): RecentlyViewedItem[] {
  try {
    const raw = localStorage.getItem(KEY)
    const parsed = raw ? (JSON.parse(raw) as unknown) : []
    if (!Array.isArray(parsed)) return []
    return parsed.filter(
      (i): i is RecentlyViewedItem =>
        typeof i === 'object' && i !== null && typeof (i as RecentlyViewedItem).product_slug === 'string' && typeof (i as RecentlyViewedItem).product_title === 'string',
    )
  } catch {
    return []
  }
}

export function guestRecentlyViewed(limit = LIMIT): RecentlyViewedItem[] {
  return read().slice(0, limit)
}

export function recordGuestView(item: GuestViewedInput): void {
  try {
    const now = new Date().toISOString()
    const rest = read().filter((i) => i.product_id !== item.product_id)
    const next: RecentlyViewedItem[] = [{ id: `local-${item.product_id}`, viewed_at: now, ...item }, ...rest].slice(0, LIMIT)
    localStorage.setItem(KEY, JSON.stringify(next))
  } catch {
    /* storage blocked or full: history is a convenience only */
  }
}

export function clearGuestRecentlyViewed(): void {
  try {
    localStorage.removeItem(KEY)
  } catch {
    /* ignore */
  }
}
