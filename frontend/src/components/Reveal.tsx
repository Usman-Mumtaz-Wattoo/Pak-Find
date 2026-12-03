import { useEffect, useRef, type ElementType, type ReactNode } from 'react'

let observer: IntersectionObserver | null = null
function getObserver(): IntersectionObserver | null {
  if (typeof window === 'undefined' || !('IntersectionObserver' in window)) return null
  if (!observer) {
    observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            entry.target.classList.add('is-visible')
            observer?.unobserve(entry.target)
          }
        }
      },
      { rootMargin: '0px 0px -8% 0px', threshold: 0.08 },
    )
  }
  return observer
}

/** Fades and lifts its content into view once, the first time it scrolls into the viewport.
 *  One shared IntersectionObserver; disabled automatically under prefers-reduced-motion (CSS). */
export function Reveal({
  as: Tag = 'div',
  delay = 0,
  className = '',
  children,
  ...rest
}: {
  as?: ElementType
  delay?: number
  className?: string
  children: ReactNode
  [key: string]: unknown
}) {
  const ref = useRef<HTMLElement>(null)
  useEffect(() => {
    const el = ref.current
    const obs = getObserver()
    if (!el) return
    if (!obs) {
      el.classList.add('is-visible')
      return
    }
    obs.observe(el)
    return () => obs.unobserve(el)
  }, [])
  return (
    <Tag ref={ref} className={`reveal ${className}`.trim()} style={delay ? { ['--reveal-delay' as string]: `${delay}ms` } : undefined} {...rest}>
      {children}
    </Tag>
  )
}
