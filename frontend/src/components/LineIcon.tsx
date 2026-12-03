/* Small line icons (stroke = currentColor). Every icon sits next to a text label. */
export const ICONS = {
  search: 'M11 18a7 7 0 100-14 7 7 0 000 14z M20 20l-3.5-3.5',
  stores: 'M3 9l1.5-5h15L21 9 M3 9h18v2a3 3 0 01-6 0 3 3 0 01-6 0 3 3 0 01-6 0V9z M5 13v7h14v-7 M10 20v-4h4v4',
  compare: 'M4 6h7v14H4z M13 4h7v16h-7z M7 10h1 M16 9h1 M16 13h1',
  pin: 'M12 21s-7-6.2-7-11.5A7 7 0 0112 2.5a7 7 0 017 7C19 14.8 12 21 12 21z M12 12.5a3 3 0 100-6 3 3 0 000 6z',
  shield: 'M12 3l7 3v5.5c0 4.4-3 8.2-7 9.5-4-1.3-7-5.1-7-9.5V6l7-3z M8.8 12.2l2.2 2.2 4.4-4.6',
  cash: 'M3 7h18v10H3z M12 14.5a2.5 2.5 0 100-5 2.5 2.5 0 000 5z M6 10v4 M18 10v4',
  tag: 'M3 12V4h8l10 10-8 8L3 12z M7.5 8.5h.01',
  chat: 'M4 5h16v11H9l-5 4V5z M8 9h8 M8 12h5',
  star: 'M12 3.5l2.6 5.3 5.9.9-4.2 4.1 1 5.8-5.3-2.8-5.3 2.8 1-5.8-4.2-4.1 5.9-.9z',
  link: 'M10 14l4-4 M8.5 16.5l-1.8 1.8a3 3 0 01-4.2-4.2l3.6-3.6a3 3 0 014.2 0 M15.5 7.5l1.8-1.8a3 3 0 014.2 4.2l-3.6 3.6a3 3 0 01-4.2 0',
}
export type IconName = keyof typeof ICONS

export function Icon({ name, size = 26 }: { name: IconName; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d={ICONS[name]} />
    </svg>
  )
}

