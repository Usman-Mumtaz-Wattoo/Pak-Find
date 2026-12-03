/**
 * PakFind mark: a lowercase "p" whose bowl is a magnifying lens, with an
 * eight-point khatam star (Multani tile motif) glinting inside the lens.
 */
export function LogoMark({ size = 36, inverted = false }: { size?: number; inverted?: boolean }) {
  // CSS variables so the mark follows the light/dark theme (see .logo-mark in layout.css).
  const tile = inverted ? 'var(--logo-stroke)' : 'var(--logo-tile)'
  const stroke = inverted ? 'var(--logo-tile)' : 'var(--logo-stroke)'
  const star = 'var(--logo-star)'
  return (
    <svg width={size} height={size} viewBox="0 0 48 48" aria-hidden="true" focusable="false">
      <rect width="48" height="48" rx="13" style={{ fill: tile }} />
      <rect x="10" y="15" width="6.5" height="26" rx="3.25" style={{ fill: stroke }} />
      <circle cx="26.5" cy="21.5" r="10" fill="none" strokeWidth="6.5" style={{ stroke }} />
      <g style={{ fill: star }} transform="translate(26.5 21.5)">
        <rect x="-3.6" y="-3.6" width="7.2" height="7.2" />
        <rect x="-3.6" y="-3.6" width="7.2" height="7.2" transform="rotate(45)" />
      </g>
    </svg>
  )
}

export function Logo({ inverted = false, size = 36 }: { inverted?: boolean; size?: number }) {
  return (
    <span className={`logo${inverted ? ' logo--inverted' : ''}`}>
      <LogoMark size={size} inverted={inverted} />
      <span className="logo__word">
        Pak<span className="logo__find">Find</span>
      </span>
    </span>
  )
}
