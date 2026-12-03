/** Line icons drawn for PakFind's ten seeded categories (keyed by category slug). */
const PATHS: Record<string, string> = {
  'fashion-clothing':
    'M9 4l3 2 3-2 5 3-2 4-2-1v10H8V10l-2 1-2-4 5-3z M12 6v3',
  'shoes-footwear': 'M3 15c3 0 5-1 6-4l2 1c1 2 4 3 7 3 2 0 3 1 3 3H3v-3z M3 18h18',
  'electronics-gadgets': 'M7 3h10a1 1 0 011 1v16a1 1 0 01-1 1H7a1 1 0 01-1-1V4a1 1 0 011-1z M10 18h4 M9 6h6',
  'beauty-skincare': 'M9 3h6v4H9z M8 7h8l1 3v10a1 1 0 01-1 1H8a1 1 0 01-1-1V10l1-3z M10 13h4',
  groceries: 'M4 8h16l-2 11a1 1 0 01-1 1H7a1 1 0 01-1-1L4 8z M9 8l3-5 3 5 M9 12v4 M15 12v4',
  'home-living': 'M4 11l8-7 8 7 M6 10v10h12V10 M10 20v-5h4v5',
  accessories: 'M12 3a4 4 0 014 4v2H8V7a4 4 0 014-4z M5 9h14l-1 11H6L5 9z',
  sports: 'M12 3a9 9 0 100 18 9 9 0 000-18z M5 7c3 2 4 5 4 9 M19 7c-3 2-4 5-4 9',
  'kids-baby': 'M12 4a3 3 0 110 6 3 3 0 010-6z M7 21v-5a5 5 0 0110 0v5 M5 13l2 2 M19 13l-2 2',
  'books-stationery': 'M5 4h9a3 3 0 013 3v13H8a3 3 0 01-3-3V4z M5 17a3 3 0 013-3h9 M9 8h5',
}

const FALLBACK = 'M4 7l8-4 8 4-8 4-8-4z M4 7v10l8 4 8-4V7 M12 11v10'

export function CategoryIcon({ slug, size = 28 }: { slug?: string | null; size?: number }) {
  const d = (slug && PATHS[slug]) || FALLBACK
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d={d} />
    </svg>
  )
}
