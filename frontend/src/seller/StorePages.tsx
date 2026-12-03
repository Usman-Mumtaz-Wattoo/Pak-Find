import { useEffect, useState, type FormEvent } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { ApiError, api, errorMessage } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { Loading, Notice } from '../components/States'
import { AdminPage, StatusBadge, Toast } from '../admin/common'
import { formatPKR, rupeesToPaisa } from '../lib/format'
import { Documents } from './Documents'
import { useSeller } from './SellerLayout'
import { SellerSteps } from './SellerSteps'
import type { DeliveryZone, SellerProfile } from './types'
import '../styles/admin.css'
import '../styles/seller.css'

interface StoreValues {
  business_name: string
  description: string
  city: string
  primary_area: string
  address: string
  business_phone: string
}

const emptyStore: StoreValues = { business_name: '', description: '', city: '', primary_area: '', address: '', business_phone: '' }

function fromProfile(p: SellerProfile): StoreValues {
  return {
    business_name: p.business_name,
    description: p.description ?? '',
    city: p.city,
    primary_area: p.primary_area,
    address: p.address ?? '',
    business_phone: p.business_phone ?? '',
  }
}

function checkStore(v: StoreValues): Partial<Record<keyof StoreValues, string>> {
  const e: Partial<Record<keyof StoreValues, string>> = {}
  if (v.business_name.trim().length < 2) e.business_name = 'Enter the name customers know your shop by (at least 2 characters).'
  if (!v.city.trim()) e.city = 'Enter your city.'
  if (!v.primary_area.trim()) e.primary_area = 'Enter the area or neighbourhood you sell from.'
  if (v.business_phone && !/^[+\d][\d\s-]{6,19}$/.test(v.business_phone.trim())) e.business_phone = 'Enter a phone number with digits only.'
  return e
}

function StoreFields({ values, onChange, errors }: { values: StoreValues; onChange: (v: StoreValues) => void; errors: Partial<Record<keyof StoreValues, string>> }) {
  const field = (name: keyof StoreValues, label: string, opts: { hint?: string; textarea?: boolean; autoComplete?: string } = {}) => (
    <div className="field">
      <label htmlFor={`store-${name}`}>{label}</label>
      {opts.textarea ? (
        <textarea id={`store-${name}`} className="input" value={values[name]} onChange={(e) => onChange({ ...values, [name]: e.target.value })} aria-invalid={errors[name] ? true : undefined} />
      ) : (
        <input id={`store-${name}`} className="input" value={values[name]} autoComplete={opts.autoComplete} onChange={(e) => onChange({ ...values, [name]: e.target.value })} aria-invalid={errors[name] ? true : undefined} />
      )}
      {opts.hint && !errors[name] && <span className="hint">{opts.hint}</span>}
      {errors[name] && <span className="error">{errors[name]}</span>}
    </div>
  )
  return (
    <div className="form-grid">
      {field('business_name', 'Business or shop name', { autoComplete: 'organization' })}
      {field('business_phone', 'Business phone (optional)', { hint: 'Shown to customers who order from you.', autoComplete: 'tel' })}
      {field('city', 'City', { autoComplete: 'address-level2' })}
      {field('primary_area', 'Area or neighbourhood', { hint: 'For example Gulberg, Saddar or DHA Phase 5.' })}
      <div className="form-grid__wide">{field('address', 'Shop address (optional)', { autoComplete: 'street-address' })}</div>
      <div className="form-grid__wide">{field('description', 'About your shop (optional)', { textarea: true, hint: 'What you sell and what customers should know.' })}</div>
    </div>
  )
}

/**
 * /seller/setup — creates the storefront (POST /sellers/onboard), then collects documents.
 * Open to any signed-in account: the backend adds the seller role to a shopper who opens a store.
 */
export function SellerSetup() {
  const { refreshUser } = useAuth()
  const navigate = useNavigate()
  const [checking, setChecking] = useState(true)
  const [existing, setExisting] = useState(false)
  const [values, setValues] = useState<StoreValues>(emptyStore)
  const [errors, setErrors] = useState<Partial<Record<keyof StoreValues, string>>>({})
  const [formError, setFormError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [profile, setProfile] = useState<SellerProfile | null>(null)

  useEffect(() => {
    document.title = 'Set up your store · PakFind'
    api<SellerProfile>('/sellers/me')
      .then(() => setExisting(true))
      .catch((err) => {
        if (!(err instanceof ApiError && err.status === 404)) setFormError(errorMessage(err))
      })
      .finally(() => setChecking(false))
  }, [])

  if (checking) return <div className="page"><Loading label="Checking your store" /></div>
  if (existing && !profile) return <Navigate to="/seller" replace />

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const found = checkStore(values)
    setErrors(found)
    setFormError(null)
    if (Object.keys(found).length) return
    setBusy(true)
    try {
      const created = await api<SellerProfile>('/sellers/onboard', {
        method: 'POST',
        body: {
          business_name: values.business_name.trim(),
          description: values.description.trim() || null,
          city: values.city.trim(),
          primary_area: values.primary_area.trim(),
          address: values.address.trim() || null,
          business_phone: values.business_phone.trim() || null,
        },
      })
      setProfile(created)
      await refreshUser() // the account now carries the seller role
    } catch (err) {
      setFormError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="page seller-setup">
      <SellerSteps current={profile ? 3 : 2} />
      {!profile ? (
        <section className="seller-setup__card glass" aria-labelledby="setup-title">
          <h1 id="setup-title">Tell shoppers about your store</h1>
          <p className="muted">
            These details appear on your storefront and products. You can change them later. After this step you upload documents so PakFind can verify the business.
          </p>
          {formError && <Notice tone="error">{formError}</Notice>}
          <form onSubmit={submit} noValidate>
            <StoreFields values={values} onChange={setValues} errors={errors} />
            <button type="submit" className="btn" disabled={busy}>
              {busy ? 'Creating store…' : 'Create my store'}
            </button>
          </form>
        </section>
      ) : (
        <section className="seller-setup__card glass" aria-labelledby="docs-title">
          <h1 id="docs-title">Upload verification documents</h1>
          <Notice tone="success">
            {profile.business_name} is created. Its status is “{profile.verification_status}” until PakFind reviews your documents.
          </Notice>
          <p className="muted">
            PakFind checks that a real person and business stand behind every store. Upload your CNIC (front and back) and, if you have them, your NTN certificate or business licence. Until your
            store is verified, your products are not shown to shoppers.
          </p>
          <Documents documents={profile.documents} onUploaded={(d) => setProfile({ ...profile, documents: [...profile.documents, d] })} />
          <div className="seller-setup__done">
            <button type="button" className="btn" onClick={() => navigate('/seller', { replace: true })}>
              Go to my seller dashboard
            </button>
            <span className="muted small">You can also upload documents later from Store profile.</span>
          </div>
        </section>
      )}
    </div>
  )
}

const VERIFICATION_TEXT: Record<string, string> = {
  draft: 'Your store details are incomplete.',
  pending: 'PakFind is reviewing your store. Shoppers cannot see your products yet.',
  verified: 'Your store is verified. Its published products are visible to shoppers.',
  rejected: 'PakFind could not verify your store. Read the reason, fix it and upload new documents.',
  suspended: 'Your store is suspended. Contact PakFind support.',
}

export function StoreProfilePage() {
  const { profile, setProfile } = useSeller()
  const [values, setValues] = useState<StoreValues>(() => fromProfile(profile))
  const [errors, setErrors] = useState<Partial<Record<keyof StoreValues, string>>>({})
  const [formError, setFormError] = useState<string | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const found = checkStore(values)
    setErrors(found)
    setFormError(null)
    if (Object.keys(found).length) return
    setBusy(true)
    try {
      const updated = await api<SellerProfile>('/sellers/me', {
        method: 'PATCH',
        body: {
          business_name: values.business_name.trim(),
          description: values.description.trim() || null,
          city: values.city.trim(),
          primary_area: values.primary_area.trim(),
          address: values.address.trim() || null,
          business_phone: values.business_phone.trim() || null,
        },
      })
      setProfile(updated)
      setToast('Store profile saved.')
    } catch (err) {
      setFormError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AdminPage title="Store profile" intro="What shoppers see about your business, and the documents PakFind uses to verify it.">
      <section className="panel" aria-labelledby="ver-title">
        <div className="panel__head">
          <h2 className="admin-h3" id="ver-title">Verification</h2>
          <StatusBadge value={profile.verification_status} />
        </div>
        <p className="muted">{VERIFICATION_TEXT[profile.verification_status] ?? ''}</p>
        {profile.rejection_reason && <Notice tone="warning">Reason from PakFind: {profile.rejection_reason}</Notice>}
        <Documents documents={profile.documents} onUploaded={(d) => setProfile({ ...profile, documents: [...profile.documents, d] })} />
      </section>
      <section className="panel" aria-labelledby="details-title">
        <h2 className="admin-h3" id="details-title">Store details</h2>
        {formError && <Notice tone="error">{formError}</Notice>}
        <form onSubmit={submit} noValidate>
          <StoreFields values={values} onChange={setValues} errors={errors} />
          <button type="submit" className="btn btn--small" disabled={busy}>
            {busy ? 'Saving…' : 'Save store profile'}
          </button>
        </form>
      </section>
      <Toast message={toast} onDone={() => setToast(null)} />
    </AdminPage>
  )
}

interface ZoneRow {
  city: string
  area_name: string
  fee: string
  days: string
  is_pickup_available: boolean
}

function toRow(z: DeliveryZone): ZoneRow {
  return { city: z.city, area_name: z.area_name, fee: String(z.delivery_fee_paisa / 100), days: String(z.estimated_delivery_days), is_pickup_available: z.is_pickup_available }
}

export function StoreSettingsPage() {
  const { profile, setProfile } = useSeller()
  const [pickup, setPickup] = useState(profile.pickup_enabled)
  const [pickupAddress, setPickupAddress] = useState(profile.pickup_address ?? '')
  const [pickupInstructions, setPickupInstructions] = useState(profile.pickup_instructions ?? '')
  const [zones, setZones] = useState<ZoneRow[]>(() => profile.delivery_zones.map(toRow))
  const [formError, setFormError] = useState<string | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const update = (i: number, patch: Partial<ZoneRow>) => setZones(zones.map((z, j) => (j === i ? { ...z, ...patch } : z)))

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setFormError(null)
    if (pickup && !pickupAddress.trim()) return setFormError('Enter the pickup address, or turn pickup off.')
    const body: DeliveryZone[] = []
    for (const [i, z] of zones.entries()) {
      const fee = rupeesToPaisa(z.fee || '0')
      const days = Number(z.days)
      if (!z.city.trim() || !z.area_name.trim()) return setFormError(`Zone ${i + 1}: enter both city and area.`)
      if (fee === null) return setFormError(`Zone ${i + 1}: enter the delivery fee in rupees.`)
      if (!Number.isInteger(days) || days < 0) return setFormError(`Zone ${i + 1}: enter delivery time in whole days.`)
      body.push({ city: z.city.trim(), area_name: z.area_name.trim(), delivery_fee_paisa: fee, estimated_delivery_days: days, is_pickup_available: z.is_pickup_available })
    }
    setBusy(true)
    try {
      const updated = await api<SellerProfile>('/sellers/me', {
        method: 'PATCH',
        body: {
          pickup_enabled: pickup,
          pickup_address: pickup ? pickupAddress.trim() : pickupAddress.trim() || null,
          pickup_instructions: pickupInstructions.trim() || null,
          delivery_zones: body,
        },
      })
      setProfile(updated)
      setZones(updated.delivery_zones.map(toRow))
      setToast('Delivery and pickup settings saved.')
    } catch (err) {
      setFormError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AdminPage title="Delivery and pickup" intro="Where you deliver, what it costs the customer, and whether customers can collect from your shop.">
      <form className="seller-settings" onSubmit={submit} noValidate>
        {formError && <Notice tone="error">{formError}</Notice>}
        <section className="panel" aria-labelledby="zones-title">
          <div className="panel__head">
            <h2 className="admin-h3" id="zones-title">Delivery areas</h2>
            <button type="button" className="btn btn--soft btn--small" onClick={() => setZones([...zones, { city: profile.city, area_name: '', fee: '0', days: '2', is_pickup_available: false }])}>
              Add area
            </button>
          </div>
          {zones.length === 0 ? (
            <p className="muted">No delivery areas yet. Customers can only order for pickup until you add one.</p>
          ) : (
            <div className="zone-list">
              {zones.map((z, i) => (
                <fieldset key={i} className="zone">
                  <legend className="visually-hidden">Delivery area {i + 1}</legend>
                  <label>
                    <span>City</span>
                    <input className="input" value={z.city} onChange={(e) => update(i, { city: e.target.value })} />
                  </label>
                  <label>
                    <span>Area</span>
                    <input className="input" value={z.area_name} onChange={(e) => update(i, { area_name: e.target.value })} />
                  </label>
                  <label>
                    <span>Fee (Rs)</span>
                    <input className="input" inputMode="decimal" value={z.fee} onChange={(e) => update(i, { fee: e.target.value })} />
                  </label>
                  <label>
                    <span>Days</span>
                    <input className="input" inputMode="numeric" value={z.days} onChange={(e) => update(i, { days: e.target.value })} />
                  </label>
                  <button type="button" className="btn btn--ghost btn--small" onClick={() => setZones(zones.filter((_, j) => j !== i))}>
                    Remove
                  </button>
                </fieldset>
              ))}
            </div>
          )}
          {profile.delivery_zones.length > 0 && (
            <p className="small muted">
              Saved now: {profile.delivery_zones.map((z) => `${z.area_name} (${formatPKR(z.delivery_fee_paisa)})`).join(', ')}
            </p>
          )}
        </section>
        <section className="panel" aria-labelledby="pickup-title">
          <h2 className="admin-h3" id="pickup-title">Pickup from your shop</h2>
          <label className="check">
            <input type="checkbox" checked={pickup} onChange={(e) => setPickup(e.target.checked)} />
            <span>Customers can collect orders from my shop</span>
          </label>
          {pickup && (
            <div className="form-grid">
              <div className="field">
                <label htmlFor="pickup-address">Pickup address</label>
                <input id="pickup-address" className="input" value={pickupAddress} onChange={(e) => setPickupAddress(e.target.value)} />
              </div>
              <div className="field">
                <label htmlFor="pickup-instructions">Instructions (optional)</label>
                <input id="pickup-instructions" className="input" placeholder="For example: open 11 am to 9 pm, closed Friday" value={pickupInstructions} onChange={(e) => setPickupInstructions(e.target.value)} />
              </div>
            </div>
          )}
        </section>
        <div>
          <button type="submit" className="btn" disabled={busy}>
            {busy ? 'Saving…' : 'Save delivery and pickup'}
          </button>
        </div>
      </form>
      <p className="small muted">
        Account details such as your name and password are on <Link to="/account">My account</Link>.
      </p>
      <Toast message={toast} onDone={() => setToast(null)} />
    </AdminPage>
  )
}
