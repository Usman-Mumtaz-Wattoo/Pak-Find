import { useEffect, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { Logo } from '../../components/Logo'
import '../../styles/auth.css'

export function AuthShell({ title, intro, children, aside }: { title: string; intro?: ReactNode; children: ReactNode; aside?: ReactNode }) {
  useEffect(() => {
    document.title = `${title} · PakFind`
  }, [title])
  return (
    <section className="auth-photo-stage" aria-labelledby="auth-title">
      <div className="auth-photo-stage__inner">
        <div className="auth-photo-stage__card">
          <Link to="/" className="auth-photo-stage__brand" aria-label="PakFind home"><Logo /></Link>
          <span className="auth-photo-stage__eyebrow">WELCOME TO PAKFIND</span>
          <h1 id="auth-title">{title}</h1>
          {intro && <div className="auth-photo-stage__lede">{intro}</div>}
          <div className="auth-photo-stage__right">{children}</div>
        </div>
        {aside && <div className="auth-photo-stage__caption">{aside}</div>}
      </div>
    </section>
  )
}

/** Seconds left until `until` (ms timestamp), updated every second. */
export function useCountdown(until: number): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (until <= Date.now()) return
    const id = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(id)
  }, [until])
  return Math.max(0, Math.ceil((until - now) / 1000))
}

export function formatSeconds(total: number): string {
  const m = Math.floor(total / 60)
  const s = total % 60
  return m > 0 ? `${m}:${String(s).padStart(2, '0')}` : `${s}s`
}
