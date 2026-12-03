import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import type { Brand } from '../api/types'
import { EmptyState, ErrorState, Loading } from '../components/States'
import { formatDate, formatPKR, humanize, rupeesToPaisa } from '../lib/format'
import { useApi } from '../lib/useApi'
import { ActionDialog, AdminPage, PAGE_SIZE, Pager, StatusBadge, Toast } from './common'
import type { AdminCategory, AdminProduct, BrandListing } from './types'

export function ProductsPage() {
  const [q, setQ] = useState('')
  const [search, setSearch] = useState('')
  const [active, setActive] = useState('')
  const [offset, setOffset] = useState(0)
  const [target, setTarget] = useState<AdminProduct | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const products = useApi(
    (signal) =>
      api<AdminProduct[]>('/admin/products', {
        signal,
        query: { q: search || undefined, is_active: active === '' ? undefined : active, limit: PAGE_SIZE, offset },
      }),
    [search, active, offset],
  )
  const takingDown = target?.is_active
  return (
    <AdminPage title="Products" intro="Every product on the platform, including those of unverified sellers. Take down listings that break the rules.">
      <form className="toolbar" onSubmit={(e) => { e.preventDefault(); setOffset(0); setSearch(q.trim()) }}>
        <label className="visually-hidden" htmlFor="p-q">Search titles</label>
        <input id="p-q" className="input" placeholder="Product title" value={q} onChange={(e) => setQ(e.target.value)} />
        <label className="visually-hidden" htmlFor="p-active">Status</label>
        <select id="p-active" className="input" value={active} onChange={(e) => { setActive(e.target.value); setOffset(0) }}>
          <option value="">Active and taken down</option>
          <option value="true">Active</option>
          <option value="false">Taken down</option>
        </select>
        <button className="btn btn--small" type="submit">Search</button>
      </form>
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
                  <th>Seller</th>
                  <th>Category</th>
                  <th className="num">Price</th>
                  <th className="num">Stock</th>
                  <th>Status</th>
                  <th><span className="visually-hidden">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {products.data.map((p) => (
                  <tr key={p.id}>
                    <td>
                      {p.is_active && p.seller_status === 'verified' ? <Link to={`/products/${p.slug}`}>{p.title}</Link> : p.title}
                      <div className="muted small">Listed {formatDate(p.created_at)}</div>
                    </td>
                    <td>
                      {p.seller_name ?? '—'}
                      <div><StatusBadge value={p.seller_status} /></div>
                    </td>
                    <td>{p.category_name ?? '—'}</td>
                    <td className="num">{formatPKR(p.base_price_paisa)}</td>
                    <td className="num">{p.stock_total}</td>
                    <td><StatusBadge value={p.is_active ? 'active' : 'inactive'} /></td>
                    <td>
                      <button type="button" className={`btn btn--small${p.is_active ? ' btn--ghost' : ''}`} onClick={() => setTarget(p)}>
                        {p.is_active ? 'Take down' : 'Restore'}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pager offset={offset} count={products.data.length} onChange={setOffset} />
        </>
      ) : (
        <EmptyState title="No products found" />
      )}
      <ActionDialog
        open={Boolean(target)}
        title={takingDown ? `Take down “${target?.title}”` : `Restore “${target?.title}”`}
        description={takingDown ? 'The product disappears from search and cannot be ordered. The seller keeps it in their list.' : 'The product becomes visible again if its seller is verified.'}
        fields={[{ name: 'reason', label: 'Reason (stored in the audit log)', type: 'textarea', minLength: 10 }]}
        submitLabel={takingDown ? 'Take down' : 'Restore'}
        danger={takingDown}
        onClose={() => setTarget(null)}
        onSubmit={async (v) => {
          await api(`/admin/products/${target!.id}/status`, { method: 'PATCH', body: { is_active: !target!.is_active, reason: String(v.reason).trim() } })
          setToast(takingDown ? 'Product taken down.' : 'Product restored.')
          products.reload()
        }}
      />
      <Toast message={toast} onDone={() => setToast(null)} />
    </AdminPage>
  )
}

export function CategoriesPage() {
  const cats = useApi((signal) => api<AdminCategory[]>('/admin/categories', { signal }), [])
  const [creating, setCreating] = useState(false)
  const [editing, setEditing] = useState<AdminCategory | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const parentOptions = [{ value: '', label: 'None (top level)' }, ...(cats.data ?? []).filter((c) => !c.parent_id).map((c) => ({ value: c.id, label: c.name }))]
  const nameOf = (id?: string | null) => cats.data?.find((c) => c.id === id)?.name ?? '—'
  return (
    <AdminPage
      title="Categories"
      intro="Hidden categories disappear from the site but keep their products. Categories with products cannot be deleted."
      actions={<button type="button" className="btn btn--small" onClick={() => setCreating(true)}>New category</button>}
    >
      {cats.loading ? (
        <Loading />
      ) : cats.error ? (
        <ErrorState message={cats.error} onRetry={cats.reload} />
      ) : cats.data && cats.data.length ? (
        <div className="table-wrap">
          <table className="data">
            <thead>
              <tr>
                <th>Name</th>
                <th>Parent</th>
                <th className="num">Products</th>
                <th>Status</th>
                <th><span className="visually-hidden">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {cats.data.map((c) => (
                <tr key={c.id}>
                  <td>{c.name}<div className="muted small">{c.slug}</div></td>
                  <td>{c.parent_id ? nameOf(c.parent_id) : '—'}</td>
                  <td className="num">{c.product_count}</td>
                  <td><StatusBadge value={c.is_active ? 'active' : 'inactive'} /></td>
                  <td className="row-actions">
                    <button type="button" className="btn btn--ghost btn--small" onClick={() => setEditing(c)}>Edit</button>
                    <button
                      type="button"
                      className="btn btn--ghost btn--small"
                      onClick={async () => {
                        try {
                          await api(`/categories/${c.id}`, { method: 'PATCH', body: { is_active: !c.is_active } })
                          setToast(c.is_active ? `${c.name} hidden.` : `${c.name} shown.`)
                          cats.reload()
                        } catch (err) {
                          setToast((err as Error).message)
                        }
                      }}
                    >
                      {c.is_active ? 'Hide' : 'Show'}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <EmptyState title="No categories yet" />
      )}
      <ActionDialog
        open={creating}
        title="New category"
        fields={[
          { name: 'name', label: 'Name', minLength: 2 },
          { name: 'description', label: 'Description (optional)', type: 'textarea', required: false },
          { name: 'parent_id', label: 'Parent category', type: 'select', options: parentOptions, required: false },
        ]}
        submitLabel="Create category"
        onClose={() => setCreating(false)}
        onSubmit={async (v) => {
          await api('/categories', { method: 'POST', body: { name: String(v.name).trim(), description: String(v.description).trim() || null, parent_id: v.parent_id || null } })
          setToast('Category created.')
          cats.reload()
        }}
      />
      <ActionDialog
        open={Boolean(editing)}
        title={`Edit ${editing?.name ?? ''}`}
        fields={[
          { name: 'name', label: 'Name', minLength: 2, initial: editing?.name },
          { name: 'description', label: 'Description', type: 'textarea', required: false, initial: editing?.description ?? '' },
        ]}
        submitLabel="Save changes"
        onClose={() => setEditing(null)}
        onSubmit={async (v) => {
          await api(`/categories/${editing!.id}`, { method: 'PATCH', body: { name: String(v.name).trim(), description: String(v.description).trim() || null } })
          setToast('Category saved.')
          cats.reload()
        }}
      />
      <Toast message={toast} onDone={() => setToast(null)} />
    </AdminPage>
  )
}

const SOURCE_TYPES = [
  { value: 'official_website', label: 'Official website' },
  { value: 'official_catalogue', label: 'Official catalogue' },
  { value: 'brand_provided', label: 'Provided by the brand' },
  { value: 'authorized_feed', label: 'Authorised feed' },
]

export function BrandsPage() {
  const brands = useApi((signal) => api<Brand[]>('/admin/brands', { signal }), [])
  const listings = useApi((signal) => api<BrandListing[]>('/admin/brand-listings', { signal, query: { limit: 100 } }), [])
  const cats = useApi((signal) => api<AdminCategory[]>('/admin/categories', { signal }), [])
  const [creatingBrand, setCreatingBrand] = useState(false)
  const [creatingListing, setCreatingListing] = useState(false)
  const [verifyingBrand, setVerifyingBrand] = useState<Brand | null>(null)
  const [toast, setToast] = useState<string | null>(null)

  const toggleBrand = async (b: Brand, change: Partial<Brand>, done: string) => {
    try {
      await api(`/brands/${b.id}`, { method: 'PATCH', body: change })
      setToast(done)
      brands.reload()
    } catch (err) {
      setToast((err as Error).message)
    }
  }
  const updateListing = async (l: BrandListing, change: Record<string, unknown>, done: string) => {
    try {
      await api(`/admin/brand-listings/${l.id}`, { method: 'PATCH', body: change })
      setToast(done)
      listings.reload()
    } catch (err) {
      setToast((err as Error).message)
    }
  }

  return (
    <AdminPage title="Brands and listings" intro="Sellers can tag a product with a brand only after the brand is verified. Official listings link out to the brand’s own site.">
      <section className="panel">
        <div className="panel__head">
          <h2 className="admin-h3">Brands</h2>
          <button type="button" className="btn btn--small" onClick={() => setCreatingBrand(true)}>New brand</button>
        </div>
        {brands.loading ? <Loading /> : brands.error ? <ErrorState message={brands.error} onRetry={brands.reload} /> : (
          <div className="table-wrap">
            <table className="data">
              <thead><tr><th>Brand</th><th>Official site</th><th>Verified</th><th>Status</th><th><span className="visually-hidden">Actions</span></th></tr></thead>
              <tbody>
                {(brands.data ?? []).map((b) => (
                  <tr key={b.id}>
                    <td>{b.name}</td>
                    <td>{b.official_domain ? <a href={b.official_domain.startsWith('http') ? b.official_domain : `https://${b.official_domain}`} target="_blank" rel="noopener noreferrer">{b.official_domain.replace(/^https?:\/\//, '')}</a> : '—'}</td>
                    <td><StatusBadge value={b.is_verified ? 'verified' : 'unverified'} /></td>
                    <td><StatusBadge value={b.is_active ? 'active' : 'inactive'} /></td>
                    <td className="row-actions">
                      <button type="button" className="btn btn--small btn--ghost" onClick={() => setVerifyingBrand(b)}>
                        {b.is_verified ? 'Remove verification' : 'Verify'}
                      </button>
                      <button type="button" className="btn btn--small btn--ghost" onClick={() => toggleBrand(b, { is_active: !b.is_active }, b.is_active ? `${b.name} deactivated.` : `${b.name} activated.`)}>
                        {b.is_active ? 'Deactivate' : 'Activate'}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="panel">
        <div className="panel__head">
          <h2 className="admin-h3">Official brand listings</h2>
          <button type="button" className="btn btn--small" onClick={() => setCreatingListing(true)} disabled={!brands.data?.some((b) => b.is_verified && b.is_active)}>
            New listing
          </button>
        </div>
        {listings.loading ? <Loading /> : listings.error ? <ErrorState message={listings.error} onRetry={listings.reload} /> : listings.data && listings.data.length ? (
          <div className="table-wrap">
            <table className="data">
              <thead><tr><th>Listing</th><th>Brand</th><th className="num">Price</th><th>Source</th><th>Last checked</th><th>Status</th><th><span className="visually-hidden">Actions</span></th></tr></thead>
              <tbody>
                {listings.data.map((l) => (
                  <tr key={l.id}>
                    <td><a href={l.external_url} target="_blank" rel="noopener noreferrer">{l.title}</a></td>
                    <td>{l.brand_name}</td>
                    <td className="num">{l.price_paisa != null ? formatPKR(l.price_paisa) : '—'}</td>
                    <td>{humanize(l.source_type)}<div className="muted small">{l.source_reference}</div></td>
                    <td>{formatDate(l.last_verified_at)}</td>
                    <td><StatusBadge value={l.is_active ? 'active' : 'inactive'} /></td>
                    <td className="row-actions">
                      <button type="button" className="btn btn--small btn--ghost" onClick={() => updateListing(l, { mark_verified: true }, 'Marked as checked today.')}>Mark checked</button>
                      <button type="button" className="btn btn--small btn--ghost" onClick={() => updateListing(l, { is_active: !l.is_active }, l.is_active ? 'Listing hidden.' : 'Listing shown.')}>
                        {l.is_active ? 'Hide' : 'Show'}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState title="No official listings yet">Create one from a verified brand’s official website or catalogue.</EmptyState>
        )}
      </section>

      <ActionDialog
        open={creatingBrand}
        title="New brand"
        fields={[
          { name: 'name', label: 'Brand name', minLength: 2 },
          { name: 'official_domain', label: 'Official website (https://…)', required: false },
          { name: 'is_verified', label: 'I have confirmed this brand and its website', type: 'checkbox' },
        ]}
        submitLabel="Create brand"
        onClose={() => setCreatingBrand(false)}
        onSubmit={async (v) => {
          await api('/brands', { method: 'POST', body: { name: String(v.name).trim(), official_domain: String(v.official_domain).trim() || null, is_verified: Boolean(v.is_verified) } })
          setToast('Brand created.')
          brands.reload()
        }}
      />
      <ActionDialog
        open={creatingListing}
        title="New official listing"
        description="Copy details only from the brand’s own website, catalogue or a feed the brand authorised."
        fields={[
          { name: 'brand_id', label: 'Brand', type: 'select', options: (brands.data ?? []).filter((b) => b.is_verified && b.is_active).map((b) => ({ value: b.id, label: b.name })) },
          { name: 'category_id', label: 'Category', type: 'select', options: (cats.data ?? []).filter((c) => c.is_active).map((c) => ({ value: c.id, label: c.name })) },
          { name: 'title', label: 'Title', minLength: 3 },
          { name: 'external_url', label: 'Product page on the brand’s site (https://…)' },
          { name: 'price', label: 'Price in rupees (optional)', required: false },
          { name: 'source_type', label: 'Source', type: 'select', options: SOURCE_TYPES },
          { name: 'source_reference', label: 'Where you checked it (URL or catalogue page)', minLength: 3 },
        ]}
        submitLabel="Create listing"
        onClose={() => setCreatingListing(false)}
        onSubmit={async (v) => {
          const priceText = String(v.price).trim()
          const price = priceText ? rupeesToPaisa(priceText) : null
          if (priceText && price === null) throw new Error('Enter the price in rupees, for example 4990.')
          await api('/admin/brand-listings', {
            method: 'POST',
            body: {
              brand_id: v.brand_id,
              category_id: v.category_id,
              title: String(v.title).trim(),
              external_url: String(v.external_url).trim(),
              price_paisa: price,
              source_type: v.source_type,
              source_reference: String(v.source_reference).trim(),
            },
          })
          setToast('Listing created.')
          listings.reload()
        }}
      />
      <ActionDialog
        open={Boolean(verifyingBrand)}
        title={verifyingBrand?.is_verified ? `Remove verification for ${verifyingBrand.name}` : `Verify ${verifyingBrand?.name ?? ''}`}
        description="Updates official brand verification and records an admin audit entry."
        fields={[
          { name: 'official_domain', label: 'Official domain (e.g. khaadi.com)', required: false, initial: verifyingBrand?.official_domain ?? '' },
          { name: 'reason', label: 'Reason (stored in audit log)', type: 'textarea', required: false },
        ]}
        submitLabel={verifyingBrand?.is_verified ? 'Remove verification' : 'Verify brand'}
        danger={verifyingBrand?.is_verified}
        onClose={() => setVerifyingBrand(null)}
        onSubmit={async (v) => {
          if (!verifyingBrand) return
          const nextVerified = !verifyingBrand.is_verified
          await api(`/admin/brands/${verifyingBrand.id}/verify`, {
            method: 'PATCH',
            body: {
              is_verified: nextVerified,
              official_domain: String(v.official_domain || '').trim() || null,
              reason: String(v.reason || '').trim() || null,
            },
          })
          setToast(nextVerified ? `${verifyingBrand.name} verified.` : `${verifyingBrand.name} unverified.`)
          brands.reload()
        }}
      />
      <Toast message={toast} onDone={() => setToast(null)} />
    </AdminPage>
  )
}
