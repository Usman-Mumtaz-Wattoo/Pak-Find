import '../styles/seller.css'

const STEPS = ['Your account', 'Confirm e-mail', 'Store details', 'Documents', 'PakFind review']

/** Progress through seller registration. `current` is 0-based. */
export function SellerSteps({ current }: { current: number }) {
  return (
    <ol className="progress-steps seller-steps" aria-label="Seller registration steps">
      {STEPS.map((s, i) => (
        <li key={s} className={i === current ? 'is-current' : i < current ? 'is-done' : ''} aria-current={i === current ? 'step' : undefined}>
          {s}
        </li>
      ))}
    </ol>
  )
}
