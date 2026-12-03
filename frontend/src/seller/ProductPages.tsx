import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import type { Brand, Category } from '../api/types'
import { ActionDialog, AdminPage, Pager, PAGE_SIZE, StatusBadge, Toast } from '../admin/common'
import { EmptyState, ErrorState, Loading, Notice } from '../components/States'
import { formatDate, formatPKR, rupeesToPaisa } from '../lib/format'
import { mediaSrc } from '../lib/media'
import { useApi } from '../lib/useApi'
import { useSeller } from './SellerLayout'
import type { SellerProduct } from './types'

const UPLOADED_PHOTO = /^\/api\/v1\/media\/[0-9a-fA-F-]{36}$/

function totalStock(p: SellerProduct): number {
  return p.variants.filter((v) => v.is_active).reduce((n, v) => n + v.stock_quantity, 0)
}

export function ProductsPage() {
  const { profile } = useSeller()
  const [offset, setOffset] = useState(0)
  const [view, setView] = useState<'all' | 'out'>('all')
  const [toast, setToast] = useState<string | null>(null)
  const [stockFor, setStockFor] = useState<SellerProduct | null>(null)
  const [removing, setRemoving] = useState<SellerProduct | null>(null)
  const products = useApi(
    (signal) =>
      view === 'out'
        ? api<SellerProduct[]>('/products/me/inventory-review', { signal })
        : api<SellerProduct[]>('/products/me', { signal, query: { limit: PAGE_SIZE, offset } }),
    [offset, view],
  )

  const togglePublished = async (p: SellerProduct) => {
    try {
      await api(`/products/${p.id}`, { method: 'PATCH', body: { is_published: !p.is_published } })
      setToast(p.is_published ? `“${p.title}” is now hidden from shoppers.` : `“${p.title}” is published.`)
      products.reload()
    } catch (err) {
      setToast(errorMessage(err))
    }
  }

  const confirmAvailability = async (p: SellerProduct, inStock: boolean) => {
    try {
      await api(`/products/${p.id}/confirm-availability`, { method: 'POST', body: { in_stock: inStock } })
      setToast(inStock ? `Confirmed “${p.title}” is in stock.` : `Confirmed “${p.title}” is unavailable.`)
      products.reload()
    } catch (err) {
      setToast(errorMessage(err))
    }
  }

  return (
    <AdminPage
      title="Products and stock"
      intro="Everything you list. Shoppers see a product only when it is published, your store is verified and it has stock."
      actions={
        <Link to="/seller/products/new" className="btn btn--small">
          Add a product
        </Link>
      }
    >
      {profile.verification_status !== 'verified' && (
        <Notice tone="warning">Your store is not verified yet, so shoppers cannot see these products. You can still prepare them.</Notice>
      )}
      <div className="tabs" role="tablist" aria-label="Product view">
        <button type="button" role="tab" className="tab" aria-selected={view === 'all'} onClick={() => { setView('all'); setOffset(0) }}>
          All products
        </button>
        <button type="button" role="tab" className="tab" aria-selected={view === 'out'} onClick={() => setView('out')}>
          Out of stock
        </button>
      </div>
      {products.loading ? (
        <Loading />
      ) : products.error ? (
        <ErrorState message={products.error} onRetry={products.reload} />
      ) : products.data && products.data.length ? (
        <>
          <div className="table-wrap">
            <table className="data">
              <thead>
                <tr>
                  <th>Product</th>
                  <th className="num">Price</th>
                  <th className="num">Stock</th>
                  <th>Status</th>
                  <th>Updated</th>
                  <th><span className="visually-hidden">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {products.data.map((p) => {
                  const stock = totalStock(p)
                  return (
                    <tr key={p.id}>
                      <td>
                        <strong>{p.title}</strong>
                        <div className="small muted">{p.has_variants ? `${p.variants.length} options` : 'Single item'}</div>
                      </td>
                      <td className="num">{formatPKR(p.base_price_paisa)}</td>
                      <td className="num">
                        <span className={stock === 0 ? 'stock stock--out' : stock < 5 ? 'stock stock--low' : 'stock'}>{stock}</span>
                      </td>
                      <td>
                        {!p.is_active ? <StatusBadge value="hidden" /> : p.is_published ? <StatusBadge value="published" /> : <StatusBadge value="draft" />}
                      </td>
                      <td className="small">{formatDate(p.updated_at ?? p.created_at)}</td>
                      <td>
                        <div className="row-actions">
                          <Link className="btn btn--ghost btn--small" to={`/seller/products/${p.id}/edit`}>
                            Edit
                          </Link>
                          {!p.has_variants && (
                            <button type="button" className="btn btn--ghost btn--small" onClick={() => setStockFor(p)}>
                              Stock
                            </button>
                          )}
                          {p.is_active && (
                            <button type="button" className="btn btn--ghost btn--small" onClick={() => togglePublished(p)}>
                              {p.is_published ? 'Unpublish' : 'Publish'}
                            </button>
                          )}
                          {p.is_active && (
                            <button type="button" className="btn btn--soft btn--small" onClick={() => confirmAvailability(p, stock > 0)}>
                              {stock > 0 ? 'Confirm available' : 'Mark unavailable'}
                            </button>
                          )}
                          <button type="button" className="btn btn--ghost btn--small" onClick={() => setRemoving(p)}>
                            Remove
                          </button>
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          {view === 'all' && <Pager offset={offset} count={products.data.length} onChange={setOffset} />}
        </>
      ) : view === 'out' ? (
        <EmptyState title="Nothing is out of stock">Every active product has at least one item in stock.</EmptyState>
      ) : (
        <EmptyState title="No products yet" action={<Link className="btn btn--small" to="/seller/products/new">Add your first product</Link>}>
          Add a product with its price, stock and photos. It goes live once your store is verified.
        </EmptyState>
      )}

      <ActionDialog
        open={Boolean(stockFor)}
        title={`Update stock: ${stockFor?.title ?? ''}`}
        description="The number of items you can sell now. At 0, shoppers cannot order it."
        fields={[{ name: 'stock', label: 'Items in stock', type: 'number', initial: String(stockFor ? totalStock(stockFor) : 0) }]}
        submitLabel="Save stock"
        onClose={() => setStockFor(null)}
        onSubmit={async (v) => {
          const n = Number(v.stock)
          if (!Number.isInteger(n) || n < 0) throw new Error('Enter a whole number, 0 or more.')
          await api(`/products/${stockFor!.id}`, { method: 'PATCH', body: { stock_quantity: n } })
          setToast('Stock updated.')
          products.reload()
        }}
      />
      <ActionDialog
        open={Boolean(removing)}
        title="Remove this product?"
        description={
          <>
            “{removing?.title}” will be removed from your catalogue. If it appears in past orders, PakFind keeps it hidden for the order records instead of deleting it.
          </>
        }
        fields={[]}
        submitLabel="Remove product"
        danger
        onClose={() => setRemoving(null)}
        onSubmit={async () => {
          await api(`/products/${removing!.id}`, { method: 'DELETE' })
          setToast('Product removed.')
          products.reload()
        }}
      />
      <Toast message={toast} onDone={() => setToast(null)} />
    </AdminPage>
  )
}

interface VariantRow {
  sku: string
  title: string
  price: string
  stock: string
  minBargain: string
  autoAllowance: string
  is_active: boolean
}

function flatten(categories: Category[], depth = 0): { id: string; label: string }[] {
  return categories.flatMap((c) => [{ id: c.id, label: `${'— '.repeat(depth)}${c.name}` }, ...flatten(c.children ?? [], depth + 1)])
}

/** /seller/products/new and /seller/products/:id/edit */
export function ProductFormPage() {
  const { id } = useParams()
  const editing = Boolean(id)
  const navigate = useNavigate()
  const categories = useApi((signal) => api<Category[]>('/categories', { signal }), [])
  const brands = useApi((signal) => api<Brand[]>('/brands', { signal }), [])
  const existing = useApi((signal) => (id ? api<SellerProduct>(`/products/me/${id}`, { signal }) : Promise.resolve(null)), [id])

  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [categoryId, setCategoryId] = useState('')
  const [brandId, setBrandId] = useState('')
  const [price, setPrice] = useState('')
  const [stock, setStock] = useState('0')
  const [published, setPublished] = useState(true)
  const [bargaining, setBargaining] = useState(true)
  const [minBargain, setMinBargain] = useState('')
  const [autoAllowance, setAutoAllowance] = useState('')
  const [images, setImages] = useState<string[]>([''])
  const [uploading, setUploading] = useState(false)
  const uploadPhoto = async (file: File) => {
    setError(null)
    if (file.size > 2 * 1024 * 1024) return setError('That photo is larger than 2 MB. Choose a smaller one.')
    setUploading(true)
    try {
      const form = new FormData()
      form.append('file', file)
      const res = await api<{ url: string }>('/media/product-images', { method: 'POST', form })
      setImages((cur) => {
        const empty = cur.findIndex((u) => !u.trim())
        return empty >= 0 ? cur.map((u, j) => (j === empty ? res.url : u)) : [...cur, res.url].slice(0, 8)
      })
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setUploading(false)
    }
  }
  const [useVariants, setUseVariants] = useState(false)
  const [variants, setVariants] = useState<VariantRow[]>([])
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const p = existing.data
    if (!p) return
    setTitle(p.title)
    setDescription(p.description)
    setCategoryId(p.category_id)
    setBrandId(p.brand_id ?? '')
    setPrice(String(p.base_price_paisa / 100))
    setPublished(p.is_published)
    setBargaining(p.bargaining_enabled)
    setImages(p.images.length ? [...p.images].sort((a, b) => a.display_order - b.display_order).map((i) => i.image_url) : [''])
    if (p.has_variants) {
      setUseVariants(true)
      setVariants(
        p.variants.map((v) => ({
          sku: v.sku,
          title: v.title,
          price: String(v.price_paisa / 100),
          stock: String(v.stock_quantity),
          minBargain: v.min_bargain_price_paisa ? String(v.min_bargain_price_paisa / 100) : '',
          autoAllowance: v.auto_bargain_allowance_paisa ? String(v.auto_bargain_allowance_paisa / 100) : '',
          is_active: v.is_active,
        })),
      )
    } else {
      const d = p.variants[0]
      setStock(String(d?.stock_quantity ?? 0))
      setMinBargain(d?.min_bargain_price_paisa ? String(d.min_bargain_price_paisa / 100) : '')
      setAutoAllowance(d?.auto_bargain_allowance_paisa ? String(d.auto_bargain_allowance_paisa / 100) : '')
    }
  }, [existing.data])

  const categoryOptions = useMemo(() => flatten((categories.data ?? []).filter((c) => c.is_active)), [categories.data])

  useEffect(() => {
    document.title = `${editing ? 'Edit product' : 'Add a product'} · PakFind seller`
  }, [editing])

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setError(null)
    const pricePaisa = rupeesToPaisa(price)
    if (title.trim().length < 3) return setError('Write a product name of at least 3 characters.')
    if (!description.trim()) return setError('Describe the product.')
    if (!categoryId) return setError('Choose a category.')
    if (pricePaisa === null) return setError('Enter the price in rupees, for example 2499.')
    const imageList = images.map((u) => u.trim()).filter(Boolean)
    if (imageList.some((u) => !/^https:\/\/[^\s]+$/.test(u) && !UPLOADED_PHOTO.test(u)))
      return setError('Photo links must start with https://, or upload the photo from your device.')

    const body: Record<string, unknown> = {
      title: title.trim(),
      description: description.trim(),
      category_id: categoryId,
      brand_id: brandId || null,
      base_price_paisa: pricePaisa,
      is_published: published,
      bargaining_enabled: bargaining,
      images: imageList.map((url, i) => ({ image_url: url, display_order: i, is_primary: i === 0, alt_text: title.trim() })),
    }

    if (useVariants) {
      if (!variants.length) return setError('Add at least one option, or switch off options.')
      const rows = []
      for (const [i, v] of variants.entries()) {
        const vp = rupeesToPaisa(v.price)
        const vs = Number(v.stock)
        if (v.sku.trim().length < 2 || !v.title.trim()) return setError(`Option ${i + 1}: enter a code (SKU) and a name.`)
        if (vp === null) return setError(`Option ${i + 1}: enter the price in rupees.`)
        if (!Number.isInteger(vs) || vs < 0) return setError(`Option ${i + 1}: stock must be a whole number.`)
        let vMin: number | null = null
        if (bargaining && v.minBargain.trim()) {
          vMin = rupeesToPaisa(v.minBargain)
          if (vMin === null || vMin <= 0 || vMin >= vp) {
            return setError(`Option ${i + 1}: lowest bargaining price must be below that option's price.`)
          }
        }
        let vAuto: number | null = null
        if (bargaining && v.autoAllowance.trim()) {
          vAuto = rupeesToPaisa(v.autoAllowance)
          if (vAuto === null || vAuto < 0 || vAuto >= vp) {
            return setError(`Option ${i + 1}: automatic discount allowance must be below that option's price.`)
          }
        }
        rows.push({
          sku: v.sku.trim(),
          title: v.title.trim(),
          price_paisa: vp,
          stock_quantity: vs,
          is_active: v.is_active,
          min_bargain_price_paisa: vMin,
          auto_bargain_allowance_paisa: vAuto,
        })
      }
      body.variants = rows
    } else {
      const s = Number(stock)
      if (!Number.isInteger(s) || s < 0) return setError('Stock must be a whole number, 0 or more.')
      body.stock_quantity = s
      if (minBargain.trim()) {
        const mb = rupeesToPaisa(minBargain)
        if (mb === null || mb >= pricePaisa) return setError('The lowest bargaining price must be below the price.')
        body.min_bargain_price_paisa = mb
      } else if (editing) {
        body.min_bargain_price_paisa = 0 // removes a previous minimum
      }
      if (autoAllowance.trim()) {
        const aa = rupeesToPaisa(autoAllowance)
        if (aa === null || aa < 0 || aa >= pricePaisa) return setError('Automatic discount allowance must be below the price.')
        body.auto_bargain_allowance_paisa = aa
      } else if (editing) {
        body.auto_bargain_allowance_paisa = 0
      }
      if (editing && existing.data?.has_variants) body.variants = []
    }

    setBusy(true)
    try {
      if (editing) await api(`/products/${id}`, { method: 'PATCH', body })
      else await api('/products', { method: 'POST', body })
      navigate('/seller/products', { replace: true })
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  if (editing && existing.loading) return <Loading label="Loading product" />
  if (editing && existing.error) return <ErrorState message={existing.error} onRetry={existing.reload} />

  const setVariant = (i: number, patch: Partial<VariantRow>) => setVariants(variants.map((v, j) => (j === i ? { ...v, ...patch } : v)))

  return (
    <AdminPage title={editing ? 'Edit product' : 'Add a product'} intro="Use the real price, stock and photos. Shoppers rely on what you write here.">
      <form className="product-form" onSubmit={submit} noValidate>
        {error && <Notice tone="error">{error}</Notice>}
        <section className="panel">
          <h2 className="admin-h3">Basics</h2>
          <div className="field">
            <label htmlFor="pf-title">Product name</label>
            <input id="pf-title" className="input" value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="pf-desc">Description</label>
            <textarea id="pf-desc" className="input" value={description} onChange={(e) => setDescription(e.target.value)} />
            <span className="hint">Size, material, what is in the box, warranty, delivery notes.</span>
          </div>
          <div className="form-grid">
            <div className="field">
              <label htmlFor="pf-cat">Category</label>
              <select id="pf-cat" className="input" value={categoryId} onChange={(e) => setCategoryId(e.target.value)}>
                <option value="">{categories.loading ? 'Loading…' : 'Choose a category'}</option>
                {categoryOptions.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.label}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="pf-brand">Brand (optional)</label>
              <select id="pf-brand" className="input" value={brandId} onChange={(e) => setBrandId(e.target.value)}>
                <option value="">No brand / my own product</option>
                {(brands.data ?? []).map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.name}
                  </option>
                ))}
              </select>
              <span className="hint">Choosing a brand does not mean you are its official seller; PakFind shows a note to shoppers.</span>
            </div>
          </div>
        </section>

        <section className="panel">
          <h2 className="admin-h3">Price and stock</h2>
          <div className="form-grid">
            <div className="field">
              <label htmlFor="pf-price">Price (Rs)</label>
              <input id="pf-price" className="input" inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value)} />
            </div>
            {!useVariants && (
              <div className="field">
                <label htmlFor="pf-stock">Items in stock</label>
                <input id="pf-stock" className="input" inputMode="numeric" value={stock} onChange={(e) => setStock(e.target.value)} />
              </div>
            )}
          </div>
          <label className="check">
            <input type="checkbox" checked={useVariants} onChange={(e) => {
              setUseVariants(e.target.checked)
              if (e.target.checked && !variants.length) setVariants([{ sku: '', title: '', price, stock: stock || '0', minBargain: '', autoAllowance: '', is_active: true }])
            }} />
            <span>This product comes in options (sizes, colours) with their own price or stock</span>
          </label>
          {useVariants && (
            <div className="variant-list">
              {variants.map((v, i) => (
                <fieldset key={i} className="zone zone--variant">
                  <legend className="visually-hidden">Option {i + 1}</legend>
                  <label><span>Code (SKU)</span><input className="input" value={v.sku} onChange={(e) => setVariant(i, { sku: e.target.value })} /></label>
                  <label><span>Option name</span><input className="input" placeholder="Medium / Blue" value={v.title} onChange={(e) => setVariant(i, { title: e.target.value })} /></label>
                  <label><span>Price (Rs)</span><input className="input" inputMode="decimal" value={v.price} onChange={(e) => setVariant(i, { price: e.target.value })} /></label>
                  <label><span>Stock</span><input className="input" inputMode="numeric" value={v.stock} onChange={(e) => setVariant(i, { stock: e.target.value })} /></label>
                  {bargaining && (
                    <>
                      <label><span>Min offer (Rs, private)</span><input className="input" inputMode="decimal" placeholder="Optional" value={v.minBargain} onChange={(e) => setVariant(i, { minBargain: e.target.value })} /></label>
                      <label><span>Auto discount (Rs, private)</span><input className="input" inputMode="decimal" placeholder="Optional" value={v.autoAllowance} onChange={(e) => setVariant(i, { autoAllowance: e.target.value })} /></label>
                    </>
                  )}
                  <button type="button" className="btn btn--ghost btn--small" onClick={() => setVariants(variants.filter((_, j) => j !== i))}>Remove</button>
                </fieldset>
              ))}
              <button type="button" className="btn btn--soft btn--small" onClick={() => setVariants([...variants, { sku: '', title: '', price, stock: '0', minBargain: '', autoAllowance: '', is_active: true }])}>
                Add option
              </button>
            </div>
          )}
          <label className="check">
            <input type="checkbox" checked={bargaining} onChange={(e) => setBargaining(e.target.checked)} />
            <span>Shoppers may send me price offers (bargaining)</span>
          </label>
          {bargaining && !useVariants && (
            <div className="form-grid">
              <div className="field">
                <label htmlFor="pf-min">Lowest price I accept (Rs, optional, private)</label>
                <input id="pf-min" className="input" inputMode="decimal" value={minBargain} onChange={(e) => setMinBargain(e.target.value)} />
                <span className="hint">Never shown to shoppers. Offers below it are declined automatically.</span>
              </div>
              <div className="field">
                <label htmlFor="pf-auto-allow">Auto-approve discount up to (Rs, optional, private)</label>
                <input id="pf-auto-allow" className="input" inputMode="decimal" value={autoAllowance} onChange={(e) => setAutoAllowance(e.target.value)} />
                <span className="hint">Offers within this discount (and above your lowest price) are accepted automatically.</span>
              </div>
            </div>
          )}
        </section>

        <section className="panel">
          <h2 className="admin-h3">Photos</h2>
          <p className="small muted">Upload photos from your device (JPEG, PNG or WebP, up to 2 MB each) or paste https links. The first photo is the main one.</p>
          {images.map((url, i) => {
            const preview = url.trim() && (UPLOADED_PHOTO.test(url.trim()) || /^https:\/\//.test(url.trim())) ? mediaSrc(url.trim()) : undefined
            return (
              <div className="field image-row" key={i}>
                <label htmlFor={`pf-img-${i}`}>Photo {i + 1}{i === 0 ? ' (main)' : ''}</label>
                <div className="image-row__line">
                  {preview && <img className="image-row__thumb" src={preview} alt="" />}
                  <input id={`pf-img-${i}`} className="input" placeholder="https://… or upload below" value={url} onChange={(e) => setImages(images.map((u, j) => (j === i ? e.target.value : u)))} />
                  {images.length > 1 && (
                    <button type="button" className="btn btn--ghost btn--small" onClick={() => setImages(images.filter((_, j) => j !== i))}>Remove</button>
                  )}
                </div>
              </div>
            )
          })}
          <div className="row-actions">
            {images.length < 8 && (
              <label className={`btn btn--soft btn--small${uploading ? ' is-busy' : ''}`}>
                {uploading ? 'Uploading…' : 'Upload a photo'}
                <input type="file" accept="image/jpeg,image/png,image/webp" hidden disabled={uploading} data-testid="photo-upload" onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) void uploadPhoto(f) }} />
              </label>
            )}
            {images.length < 8 && (
              <button type="button" className="btn btn--ghost btn--small" onClick={() => setImages([...images, ''])}>Add a photo link</button>
            )}
          </div>
        </section>

        <section className="panel">
          <label className="check">
            <input type="checkbox" checked={published} onChange={(e) => setPublished(e.target.checked)} />
            <span>Publish this product (visible to shoppers once your store is verified)</span>
          </label>
          <div className="row-actions">
            <button type="submit" className="btn" disabled={busy}>
              {busy ? 'Saving…' : editing ? 'Save changes' : 'Add product'}
            </button>
            <Link to="/seller/products" className="btn btn--ghost">Cancel</Link>
          </div>
        </section>
      </form>
    </AdminPage>
  )
}
