import { useEffect, useId, useMemo, useRef, useState, type ChangeEvent, type DragEvent, type FormEvent, type KeyboardEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowRight, Image as ImageIcon, Link2, Search, Upload, X } from 'lucide-react'
import type { Category } from '../api/types'

type Mode = 'text' | 'image' | 'url'

const MAX_IMAGE_BYTES = 5 * 1024 * 1024
const IMAGE_TYPES = new Set(['image/jpeg', 'image/png', 'image/webp'])

/** Example queries the search parser understands (English and Roman Urdu); shown before typing. */
const EXAMPLES = ['black kurta under 5000', 'wireless earbuds', '5 hazar tak lawn suit', 'leather handbag']

const MODES: { id: Mode; label: string; icon: typeof Search }[] = [
  { id: 'text', label: 'Text', icon: Search },
  { id: 'image', label: 'Image', icon: ImageIcon },
  { id: 'url', label: 'Product link', icon: Link2 },
]

interface Suggestion {
  key: string
  label: string
  hint: string
  to: string
}

/**
 * One search component with three real modes. Text goes to the shop with the query;
 * image hands the chosen file to the shop page, which uploads it to POST /search/image;
 * URL is validated here and matched by POST /search/url on the shop page.
 */
export function HeroSearch({ categories }: { categories: Category[] }) {
  const navigate = useNavigate()
  const uid = useId()
  const [mode, setMode] = useState<Mode>('text')
  const [query, setQuery] = useState('')
  const [url, setUrl] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<string | null>(null)
  const [hint, setHint] = useState('')
  const [dragging, setDragging] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [open, setOpen] = useState(false)
  const [highlight, setHighlight] = useState(-1)
  const boxRef = useRef<HTMLDivElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (!file) {
      setPreview(null)
      return undefined
    }
    const href = URL.createObjectURL(file)
    setPreview(href)
    return () => URL.revokeObjectURL(href)
  }, [file])

  useEffect(() => {
    const close = (e: MouseEvent) => {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [])

  const suggestions = useMemo<Suggestion[]>(() => {
    const q = query.trim().toLowerCase()
    const top = categories.filter((c) => c.is_active && !c.parent_id)
    if (!q) {
      return EXAMPLES.map((e) => ({ key: `ex-${e}`, label: e, hint: 'Try', to: `/products?query=${encodeURIComponent(e)}` }))
    }
    const cats = top
      .filter((c) => c.name.toLowerCase().includes(q))
      .slice(0, 4)
      .map((c) => ({ key: `cat-${c.id}`, label: c.name, hint: 'Category', to: `/products?category=${encodeURIComponent(c.slug)}` }))
    return [{ key: 'q', label: query.trim(), hint: 'Search', to: `/products?query=${encodeURIComponent(query.trim())}` }, ...cats]
  }, [query, categories])

  const switchMode = (m: Mode) => {
    setMode(m)
    setError(null)
    setOpen(false)
  }

  const pickFile = (f: File | null | undefined) => {
    setError(null)
    if (!f) return
    if (!IMAGE_TYPES.has(f.type.toLowerCase())) {
      setError('Use a JPEG, PNG or WEBP photo.')
      return
    }
    if (f.size > MAX_IMAGE_BYTES) {
      setError('That photo is larger than 5 MB. Choose a smaller one.')
      return
    }
    setFile(f)
  }

  const onDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault()
    setDragging(false)
    pickFile(e.dataTransfer.files?.[0])
  }

  const submit = (e?: FormEvent) => {
    e?.preventDefault()
    setError(null)
    if (mode === 'text') {
      if (highlight >= 0 && open && suggestions[highlight]) {
        navigate(suggestions[highlight].to)
        return
      }
      const q = query.trim()
      navigate(q ? `/products?query=${encodeURIComponent(q)}` : '/products')
      return
    }
    if (mode === 'url') {
      const raw = url.trim()
      if (!raw) return setError('Paste a product link that starts with https://')
      let parsed: URL
      try {
        parsed = new URL(raw)
      } catch {
        return setError('That does not look like a web address. It should start with https://')
      }
      if (parsed.protocol !== 'https:' && parsed.protocol !== 'http:') return setError('Only http:// and https:// links can be searched.')
      navigate(`/products?${new URLSearchParams({ mode: 'url', url: raw })}`)
      return
    }
    if (!file) return setError('Choose or drop a product photo first.')
    navigate('/products?mode=image', { state: { imageFile: file, fallbackQuery: hint.trim() } })
  }

  const onQueryKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (!open && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) setOpen(true)
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setHighlight((h) => Math.min(h + 1, suggestions.length - 1))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setHighlight((h) => Math.max(h - 1, -1))
    } else if (e.key === 'Escape') {
      setOpen(false)
      setHighlight(-1)
    }
  }

  const listId = `${uid}-suggestions`

  return (
    <div className="hero-search" ref={boxRef}>
      <div className="hero-search__modes" role="tablist" aria-label="Search by">
        {MODES.map(({ id, label, icon: ModeIcon }) => (
          <button
            key={id}
            type="button"
            role="tab"
            id={`${uid}-tab-${id}`}
            aria-selected={mode === id}
            aria-controls={`${uid}-panel`}
            className={`hero-search__mode${mode === id ? ' is-active' : ''}`}
            onClick={() => switchMode(id)}
          >
            <ModeIcon size={15} aria-hidden="true" />
            {label}
          </button>
        ))}
      </div>

      <form id={`${uid}-panel`} role="search" aria-labelledby={`${uid}-tab-${mode}`} className={`hero-search__box hero-search__box--${mode}`} onSubmit={submit} noValidate>
        {mode === 'text' && (
          <div className="hero-search__field">
            <Search size={19} className="hero-search__icon" aria-hidden="true" />
            <label htmlFor={`${uid}-q`} className="visually-hidden">
              Search products
            </label>
            <input
              id={`${uid}-q`}
              type="search"
              autoComplete="off"
              role="combobox"
              aria-expanded={open}
              aria-controls={listId}
              aria-autocomplete="list"
              aria-activedescendant={highlight >= 0 ? `${listId}-${highlight}` : undefined}
              placeholder="Search kurtas, earbuds, skincare…"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value)
                setOpen(true)
                setHighlight(-1)
              }}
              onFocus={() => setOpen(true)}
              onKeyDown={onQueryKey}
            />
            {open && suggestions.length > 0 && (
              <ul className="hero-search__suggest" id={listId} role="listbox" aria-label="Suggestions">
                {suggestions.map((s, i) => (
                  <li
                    key={s.key}
                    id={`${listId}-${i}`}
                    role="option"
                    aria-selected={i === highlight}
                    className={i === highlight ? 'is-active' : undefined}
                    onMouseDown={(e) => {
                      e.preventDefault()
                      navigate(s.to)
                    }}
                    onMouseEnter={() => setHighlight(i)}
                  >
                    <Search size={14} aria-hidden="true" />
                    <span>{s.label}</span>
                    <small>{s.hint}</small>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {mode === 'url' && (
          <div className="hero-search__field">
            <Link2 size={19} className="hero-search__icon" aria-hidden="true" />
            <label htmlFor={`${uid}-url`} className="visually-hidden">
              Product link
            </label>
            <input
              id={`${uid}-url`}
              type="url"
              inputMode="url"
              autoComplete="off"
              placeholder="Paste a product link, e.g. https://brand.pk/product"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              aria-invalid={Boolean(error)}
              aria-describedby={error ? `${uid}-err` : undefined}
            />
          </div>
        )}

        {mode === 'image' && (
          <div
            className={`hero-search__drop${dragging ? ' is-dragging' : ''}${file ? ' has-file' : ''}`}
            onDragOver={(e) => {
              e.preventDefault()
              setDragging(true)
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
          >
            {file && preview ? (
              <div className="hero-search__preview">
                <img src={preview} alt="Selected search photo" width={48} height={48} />
                <span className="hero-search__filename">{file.name}</span>
                <button type="button" className="hero-search__chip" onClick={() => fileRef.current?.click()}>
                  Replace
                </button>
                <button
                  type="button"
                  className="hero-search__chip hero-search__chip--icon"
                  aria-label="Remove photo"
                  onClick={() => {
                    setFile(null)
                    if (fileRef.current) fileRef.current.value = ''
                  }}
                >
                  <X size={14} aria-hidden="true" />
                </button>
              </div>
            ) : (
              <button type="button" className="hero-search__pick" onClick={() => fileRef.current?.click()}>
                <Upload size={17} aria-hidden="true" />
                <span>
                  <strong>Upload a photo</strong> or drag it here
                </span>
                <small>JPG, PNG or WEBP · up to 5 MB</small>
              </button>
            )}
            <input
              ref={fileRef}
              id={`${uid}-file`}
              className="visually-hidden"
              type="file"
              accept="image/jpeg,image/png,image/webp"
              aria-label="Product photo"
              onChange={(e: ChangeEvent<HTMLInputElement>) => pickFile(e.target.files?.[0])}
            />
            {file && (
              <>
                <label htmlFor={`${uid}-hint`} className="visually-hidden">
                  Optional description
                </label>
                <input
                  id={`${uid}-hint`}
                  className="hero-search__hint"
                  type="text"
                  placeholder="Add a word or two (optional), e.g. red shawl"
                  value={hint}
                  onChange={(e) => setHint(e.target.value)}
                />
              </>
            )}
          </div>
        )}

        <button type="submit" className="hero-search__submit">
          <span>{mode === 'text' ? 'Search' : mode === 'url' ? 'Find matches' : 'Search by photo'}</span>
          <ArrowRight size={16} aria-hidden="true" />
        </button>
      </form>
      {error && (
        <p className="hero-search__error" id={`${uid}-err`} role="alert">
          {error}
        </p>
      )}
      {mode === 'image' && !error && (
        <p className="hero-search__note">Photo search matches colours and tones across listings; add a word to sharpen results.</p>
      )}
    </div>
  )
}
