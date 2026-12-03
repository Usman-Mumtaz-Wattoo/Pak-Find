import { useState, type ReactNode } from 'react'
import { mediaSrc } from '../lib/media'

/**
 * A product photo that falls back to the given placeholder (category art) when the image
 * cannot load — offline, an image host blocked, or a link that no longer works — instead of
 * showing a broken-image icon.
 */
export function ProductPhoto({
  url,
  alt = '',
  fallback,
  width,
  height,
  lazy = true,
}: {
  url: string | null | undefined
  alt?: string
  fallback: ReactNode
  width?: number
  height?: number
  lazy?: boolean
}) {
  const [failed, setFailed] = useState<string | null>(null)
  if (!url || failed === url) return <>{fallback}</>
  return <img src={mediaSrc(url)} alt={alt} loading={lazy ? 'lazy' : undefined} width={width} height={height} onError={() => setFailed(url)} />
}
