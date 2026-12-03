import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ArrowUpRight, Pause, Play, Volume2, VolumeX } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import type { VideoReel } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { EmptyState, ErrorState, Loading, Notice } from '../components/States'
import { mediaSrc } from '../lib/media'
import { useApi } from '../lib/useApi'
import type { SellerProduct } from '../seller/types'
import '../styles/discover.css'
import '../styles/reels.css'

export default function Reels() {
  const { user } = useAuth()
  const isSeller = Boolean(user?.roles.includes('seller'))
  const [city, setCity] = useState('')
  const cities = useApi((signal) => api<string[]>('/search/cities', { signal }), [])
  const reels = useApi(
    (signal) => api<VideoReel[]>('/reels', { signal, query: { city: city || undefined, limit: 24 } }),
    [city],
  )
  const myProducts = useApi(
    (signal) => (isSeller ? api<SellerProduct[]>('/products/me', { signal, query: { limit: 100 } }) : Promise.resolve([])),
    [isSeller],
  )

  const [productId, setProductId] = useState('')
  const [title, setTitle] = useState('')
  const [caption, setCaption] = useState('')
  const [videoUrl, setVideoUrl] = useState('')
  const [uploading, setUploading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const [formSuccess, setFormSuccess] = useState<string | null>(null)

  const uploadVideo = async (file: File) => {
    setFormError(null)
    if (file.size > 15 * 1024 * 1024) return setFormError('Video exceeds 15 MB.')
    if (!['video/mp4', 'video/webm'].includes(file.type)) return setFormError('Upload an MP4 or WebM video.')
    setUploading(true)
    try {
      const form = new FormData()
      form.append('file', file)
      const res = await api<{ url: string }>('/reels/upload', { method: 'POST', form })
      setVideoUrl(res.url)
    } catch (err) {
      setFormError(errorMessage(err))
    } finally {
      setUploading(false)
    }
  }

  const submitReel = async (e: FormEvent) => {
    e.preventDefault()
    setFormError(null)
    setFormSuccess(null)
    if (!productId) return setFormError('Choose a product to link this reel to.')
    if (title.trim().length < 3) return setFormError('Enter a reel title (at least 3 characters).')
    if (!videoUrl.trim()) return setFormError('Upload a video or paste a video URL.')
    setSaving(true)
    try {
      await api<VideoReel>('/reels', {
        method: 'POST',
        body: {
          product_id: productId,
          title: title.trim(),
          caption: caption.trim() || null,
          video_url: videoUrl.trim(),
        },
      })
      setTitle('')
      setCaption('')
      setVideoUrl('')
      setFormSuccess('Product reel published!')
      reels.reload()
    } catch (err) {
      setFormError(errorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  const trackView = (id: string) => {
    void api(`/reels/${id}/view`, { method: 'POST' }).catch(() => undefined)
  }

  return (
    <div className="page discover">
      <div className="discover__head">
        <div>
          <h1>Product Reels &amp; Video Discovery</h1>
          <p className="muted">Watch short product clips from verified Pakistani sellers and jump straight to the listing.</p>
        </div>
        <div className="field" style={{ minWidth: 180 }}>
          <label htmlFor="reel-city">Filter by city</label>
          <select id="reel-city" className="input" value={city} onChange={(e) => setCity(e.target.value)}>
            <option value="">All cities</option>
            {(cities.data ?? []).map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
        </div>
      </div>

      {isSeller && (
        <details className="discover__panel glass reel-publish" style={{ marginBottom: 20 }}>
          <summary id="publish-reel-title">Publish a product reel</summary>
          {formError && <Notice tone="error">{formError}</Notice>}
          {formSuccess && <Notice tone="success">{formSuccess}</Notice>}
          <form onSubmit={submitReel} className="discover__tool-form" noValidate>
            <div className="field" style={{ minWidth: 200 }}>
              <label htmlFor="reel-product">Product</label>
              <select id="reel-product" className="input" value={productId} onChange={(e) => setProductId(e.target.value)}>
                <option value="">Choose your product</option>
                {(myProducts.data ?? []).map((p) => (
                  <option key={p.id} value={p.id}>{p.title}</option>
                ))}
              </select>
            </div>
            <div className="field" style={{ flex: 1, minWidth: 200 }}>
              <label htmlFor="reel-title">Reel title</label>
              <input id="reel-title" className="input" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Summer Lawn Unboxing" />
            </div>
            <div className="field" style={{ flex: 1, minWidth: 200 }}>
              <label htmlFor="reel-url">Video URL (or upload MP4/WebM)</label>
              <input id="reel-url" className="input" value={videoUrl} onChange={(e) => setVideoUrl(e.target.value)} placeholder="https://… or upload" />
            </div>
            <label className="btn btn--ghost btn--small">
              {uploading ? 'Uploading…' : 'Upload video'}
              <input
                type="file"
                hidden
                accept="video/mp4,video/webm"
                onChange={(e) => {
                  const f = e.target.files?.[0]
                  if (f) void uploadVideo(f)
                }}
              />
            </label>
            <div className="field" style={{ flexBasis: '100%' }}>
              <label htmlFor="reel-caption">Caption (optional)</label>
              <input id="reel-caption" className="input" value={caption} onChange={(e) => setCaption(e.target.value)} placeholder="Highlight fabric, sizing, or delivery info" />
            </div>
            <button type="submit" className="btn" disabled={saving}>
              {saving ? 'Publishing…' : 'Publish reel'}
            </button>
          </form>
        </details>
      )}

      {reels.loading ? (
        <Loading label="Loading product reels" />
      ) : reels.error ? (
        <ErrorState message={reels.error} onRetry={reels.reload} />
      ) : reels.data && reels.data.length > 0 ? (
        <div className="reel-grid">
          {reels.data.map((r) => (
            <ReelCard key={r.id} reel={r} onFirstPlay={() => trackView(r.id)} />
          ))}
        </div>
      ) : (
        <EmptyState title="No product reels yet" action={<Link className="btn btn--small" to="/products">Browse products</Link>}>
          Sellers can publish short MP4 or WebM product clips here.
        </EmptyState>
      )}
    </div>
  )
}

/** Pauses every other reel when one starts, so only one plays at a time. */
const PLAYING = new Set<HTMLVideoElement>()

function ReelCard({ reel, onFirstPlay }: { reel: VideoReel; onFirstPlay: () => void }) {
  const ref = useRef<HTMLVideoElement>(null)
  const [playing, setPlaying] = useState(false)
  const [muted, setMuted] = useState(true)
  const counted = useRef(false)
  const isDemo = reel.title.toLowerCase().startsWith('demo reel')

  useEffect(() => {
    const v = ref.current
    if (!v || typeof IntersectionObserver === 'undefined') return undefined
    const obs = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting && !v.paused) v.pause()
    }, { threshold: 0.25 })
    obs.observe(v)
    return () => obs.disconnect()
  }, [])

  const toggle = () => {
    const v = ref.current
    if (!v) return
    if (v.paused) {
      PLAYING.forEach((other) => other !== v && other.pause())
      void v.play().catch(() => undefined)
    } else {
      v.pause()
    }
  }

  return (
    <article className="reel-card">
      <div className="reel-card__stage">
        <video
          ref={ref}
          src={mediaSrc(reel.video_url)}
          poster={reel.thumbnail_url ? mediaSrc(reel.thumbnail_url) : undefined}
          preload="none"
          playsInline
          loop
          muted={muted}
          onPlay={() => {
            PLAYING.add(ref.current!)
            setPlaying(true)
            if (!counted.current) {
              counted.current = true
              onFirstPlay()
            }
          }}
          onPause={() => {
            PLAYING.delete(ref.current!)
            setPlaying(false)
          }}
          onClick={toggle}
          aria-label={`${reel.title} video`}
        />
        {isDemo && <span className="reel-card__demo badge badge--amber">Demo</span>}
        <button type="button" className={`reel-card__play${playing ? ' is-playing' : ''}`} onClick={toggle} aria-label={playing ? `Pause ${reel.title}` : `Play ${reel.title}`}>
          {playing ? <Pause size={22} aria-hidden="true" /> : <Play size={24} aria-hidden="true" />}
        </button>
        <button type="button" className="reel-card__mute" onClick={() => setMuted((m) => !m)} aria-label={muted ? 'Unmute' : 'Mute'} aria-pressed={!muted}>
          {muted ? <VolumeX size={16} aria-hidden="true" /> : <Volume2 size={16} aria-hidden="true" />}
        </button>
        <div className="reel-card__overlay">
          <h3>{reel.title}</h3>
          <p>
            {reel.seller_name ?? 'Seller'}
            {reel.seller_city ? ` · ${reel.seller_city}` : ''} · {reel.view_count} {reel.view_count === 1 ? 'view' : 'views'}
          </p>
        </div>
      </div>
      {reel.caption && <p className="reel-card__caption">{reel.caption}</p>}
      {reel.product_slug && (
        <Link className="reel-card__product" to={`/products/${reel.product_slug}`}>
          <span>
            <small>Featured product</small>
            {reel.product_title ?? 'View product'}
          </span>
          <ArrowUpRight size={16} aria-hidden="true" />
        </Link>
      )}
    </article>
  )
}
