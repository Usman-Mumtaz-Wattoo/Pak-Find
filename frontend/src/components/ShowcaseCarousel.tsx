import { useCallback, useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'
import { Link } from 'react-router-dom'
import { ArrowUpRight, ChevronLeft, ChevronRight, Pause, Play } from 'lucide-react'

export interface ShowcaseSlide {
  id: string
  src: string
  /** Responsive sources for self-hosted photography (`url width` pairs). */
  srcSet?: string
  alt: string
  /** Short index label, e.g. "Fashion". */
  label: string
  title: string
  href: string
  cta: string
}

const INTERVAL_MS = 6500
const SWIPE_PX = 40

function prefersReducedMotion(): boolean {
  return typeof window !== 'undefined' && Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)').matches)
}

/**
 * Editorial hero slideshow.
 * - The incoming photograph is revealed with a direction-aware wipe and settles from a slight zoom;
 *   the outgoing one stays beneath, so nothing ever flashes empty. Fixed aspect ratio: no layout shift.
 * - Autoplay every 6.5 s with a progress line; pauses on hover, keyboard focus, a hidden tab,
 *   or the pause button; no autoplay under reduced motion.
 * - Numbered index, arrows, ←/→ keys when focused, touch swipe, and a "next" preview frame.
 * - Only the current and next photographs are requested; a slide whose photograph fails is dropped.
 */
export function ShowcaseCarousel({ slides, label = 'Featured on PakFind' }: { slides: ShowcaseSlide[]; label?: string }) {
  const [failed, setFailed] = useState<Set<string>>(() => new Set())
  const visible = slides.filter((s) => !failed.has(s.id))
  const count = visible.length
  const [index, setIndex] = useState(0)
  const [prev, setPrev] = useState<number | null>(null)
  const [dir, setDir] = useState<1 | -1>(1)
  const [hovering, setHovering] = useState(false)
  const [focused, setFocused] = useState(false)
  const [userPaused, setUserPaused] = useState(() => prefersReducedMotion())
  const [tabHidden, setTabHidden] = useState(false)
  const [cycle, setCycle] = useState(0)
  const [requested, setRequested] = useState<Set<string>>(() => new Set())
  const pointer = useRef<{ x: number; y: number; id: number } | null>(null)

  const active = count ? ((index % count) + count) % count : 0
  const next = count ? (active + 1) % count : 0
  const paused = userPaused || hovering || focused || tabHidden || count < 2

  // Request the current and the next photograph only.
  useEffect(() => {
    if (!count) return
    setRequested((r) => {
      const ids = [visible[active]?.id, visible[next]?.id].filter(Boolean) as string[]
      if (ids.every((id) => r.has(id))) return r
      const n = new Set(r)
      ids.forEach((id) => n.add(id))
      return n
    })
  }, [active, next, count, visible])

  const go = useCallback(
    (target: number, direction?: 1 | -1) => {
      if (!count) return
      const t = ((target % count) + count) % count
      if (t === active) return
      setDir(direction ?? (t > active ? 1 : -1))
      setPrev(active)
      setIndex(t)
      setCycle((c) => c + 1)
    },
    [count, active],
  )

  useEffect(() => {
    const onVis = () => setTabHidden(document.visibilityState === 'hidden')
    document.addEventListener('visibilitychange', onVis)
    return () => document.removeEventListener('visibilitychange', onVis)
  }, [])

  useEffect(() => {
    if (paused) return undefined
    const t = window.setTimeout(() => go(active + 1, 1), INTERVAL_MS)
    return () => window.clearTimeout(t)
  }, [paused, active, cycle, go])

  // Drop the "leaving" layer once the reveal has finished.
  useEffect(() => {
    if (prev === null) return undefined
    const t = window.setTimeout(() => setPrev(null), 1100)
    return () => window.clearTimeout(t)
  }, [prev, cycle])

  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === 'ArrowRight') {
      e.preventDefault()
      go(active + 1, 1)
    } else if (e.key === 'ArrowLeft') {
      e.preventDefault()
      go(active - 1, -1)
    }
  }

  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if (e.pointerType === 'mouse') return
    pointer.current = { x: e.clientX, y: e.clientY, id: e.pointerId }
  }
  const onPointerUp = (e: PointerEvent<HTMLDivElement>) => {
    const start = pointer.current
    pointer.current = null
    if (!start || start.id !== e.pointerId) return
    const dx = e.clientX - start.x
    const dy = e.clientY - start.y
    if (Math.abs(dx) > SWIPE_PX && Math.abs(dx) > Math.abs(dy) * 1.2) go(active + (dx < 0 ? 1 : -1), dx < 0 ? 1 : -1)
  }

  if (!count) return null
  const current = visible[active]
  const upcoming = visible[next]
  const pad = (n: number) => String(n).padStart(2, '0')

  return (
    <div
      className={`showcase${paused ? ' is-paused' : ''}`}
      data-moved={cycle > 0 ? 'true' : undefined}
      role="region"
      aria-roledescription="carousel"
      aria-label={label}
      tabIndex={0}
      onKeyDown={onKey}
      onMouseEnter={() => setHovering(true)}
      onMouseLeave={() => setHovering(false)}
      onFocus={() => setFocused(true)}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setFocused(false)
      }}
    >
      <div className="showcase__stage">
        {count > 1 && upcoming && (
          <button type="button" className="showcase__peek" onClick={() => go(next, 1)} aria-label={`Next: ${upcoming.title}`}>
            {requested.has(upcoming.id) && <img src={upcoming.src} srcSet={upcoming.srcSet} sizes="200px" alt="" loading="lazy" decoding="async" />}
            <span>Next</span>
          </button>
        )}
        <div className="showcase__frame" onPointerDown={onPointerDown} onPointerUp={onPointerUp} onPointerCancel={() => (pointer.current = null)}>
          {visible.map((slide, i) => {
            const state = i === active ? 'is-active' : i === prev ? 'is-leaving' : ''
            return (
              <div
                key={slide.id}
                className={`showcase__slide ${state} ${dir === 1 ? 'from-right' : 'from-left'}`}
                role="group"
                aria-roledescription="slide"
                aria-label={`${i + 1} of ${count}: ${slide.title}`}
                aria-hidden={i !== active}
              >
                {(requested.has(slide.id) || i === active) && (
                  <img
                    src={slide.src}
                    srcSet={slide.srcSet}
                    sizes="(max-width: 960px) 100vw, 46vw"
                    alt={slide.alt}
                    width={960}
                    height={1080}
                    loading={i === 0 ? 'eager' : 'lazy'}
                    decoding="async"
                    fetchPriority={i === 0 ? 'high' : 'low'}
                    onError={() => setFailed((f) => new Set(f).add(slide.id))}
                  />
                )}
              </div>
            )
          })}
          <div className="showcase__shade" aria-hidden="true" />
          <div className="showcase__caption" key={current.id}>
            <span className="showcase__eyebrow">
              {pad(active + 1)} — {current.label}
            </span>
            <strong className="showcase__title">{current.title}</strong>
            <Link to={current.href} className="showcase__cta">
              {current.cta}
              <ArrowUpRight size={15} aria-hidden="true" />
            </Link>
          </div>
          {count > 1 && (
            <div className="showcase__progress" aria-hidden="true">
              <span key={`p-${cycle}`} style={{ animationDuration: `${INTERVAL_MS}ms` }} />
            </div>
          )}
        </div>
      </div>

      {count > 1 && (
        <div className="showcase__bar">
          <ol className="showcase__index" aria-label="Choose slide">
            {visible.map((s, i) => (
              <li key={s.id}>
                <button type="button" className={i === active ? 'is-active' : undefined} aria-current={i === active ? 'true' : undefined} aria-label={`Show slide ${i + 1}: ${s.title}`} onClick={() => go(i)}>
                  <span className="showcase__num">{pad(i + 1)}</span>
                  {i === active && <span className="showcase__label">{s.label}</span>}
                </button>
              </li>
            ))}
          </ol>
          <div className="showcase__buttons">
            <button type="button" className="showcase__btn" aria-label={userPaused ? 'Play slideshow' : 'Pause slideshow'} onClick={() => setUserPaused((p) => !p)}>
              {userPaused ? <Play size={14} aria-hidden="true" /> : <Pause size={14} aria-hidden="true" />}
            </button>
            <button type="button" className="showcase__btn" aria-label="Previous slide" onClick={() => go(active - 1, -1)}>
              <ChevronLeft size={18} aria-hidden="true" />
            </button>
            <button type="button" className="showcase__btn" aria-label="Next slide" onClick={() => go(active + 1, 1)}>
              <ChevronRight size={18} aria-hidden="true" />
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
