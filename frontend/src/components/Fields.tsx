import { useId, useRef, useState, type ChangeEvent, type ClipboardEvent, type InputHTMLAttributes, type KeyboardEvent } from 'react'

interface FieldProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'onChange'> {
  label: string
  value: string
  onChange: (value: string) => void
  error?: string | null
  hint?: string
}

export function TextField({ label, value, onChange, error, hint, id, ...rest }: FieldProps) {
  const autoId = useId()
  const inputId = id ?? autoId
  const describedBy = [hint ? `${inputId}-hint` : null, error ? `${inputId}-error` : null].filter(Boolean).join(' ') || undefined
  return (
    <div className="field">
      <label htmlFor={inputId}>{label}</label>
      <input
        id={inputId}
        className="input"
        value={value}
        onChange={(e: ChangeEvent<HTMLInputElement>) => onChange(e.target.value)}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        {...rest}
      />
      {hint && !error && (
        <span className="hint" id={`${inputId}-hint`}>
          {hint}
        </span>
      )}
      {error && (
        <span className="error" id={`${inputId}-error`}>
          {error}
        </span>
      )}
    </div>
  )
}

export function PasswordField({ label, value, onChange, error, hint, id, ...rest }: FieldProps) {
  const autoId = useId()
  const inputId = id ?? autoId
  const [visible, setVisible] = useState(false)
  const describedBy = [hint ? `${inputId}-hint` : null, error ? `${inputId}-error` : null].filter(Boolean).join(' ') || undefined
  return (
    <div className="field">
      <label htmlFor={inputId}>{label}</label>
      <div className="input-with-action">
        <input
          id={inputId}
          className="input"
          type={visible ? 'text' : 'password'}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          aria-invalid={error ? true : undefined}
          aria-describedby={describedBy}
          {...rest}
        />
        <button
          type="button"
          onClick={() => setVisible((v) => !v)}
          aria-label={visible ? 'Hide password' : 'Show password'}
          aria-controls={inputId}
        >
          {visible ? 'Hide' : 'Show'}
        </button>
      </div>
      {hint && !error && (
        <span className="hint" id={`${inputId}-hint`}>
          {hint}
        </span>
      )}
      {error && (
        <span className="error" id={`${inputId}-error`}>
          {error}
        </span>
      )}
    </div>
  )
}

/** Six single-digit boxes that behave like one field: typing advances, paste fills all. */
export function OtpInput({
  value,
  onChange,
  label = 'Verification code',
  disabled,
  error,
}: {
  value: string
  onChange: (value: string) => void
  label?: string
  disabled?: boolean
  error?: string | null
}) {
  const refs = useRef<(HTMLInputElement | null)[]>([])
  const groupId = useId()
  const digits = Array.from({ length: 6 }, (_, i) => value[i] ?? '')

  const setAt = (index: number, digit: string) => {
    const next = digits.slice()
    next[index] = digit
    onChange(next.join('').slice(0, 6))
  }

  const handleChange = (index: number, raw: string) => {
    const clean = raw.replace(/\D/g, '')
    if (!clean) {
      setAt(index, '')
      return
    }
    if (clean.length > 1) {
      const merged = (digits.slice(0, index).join('') + clean).slice(0, 6)
      onChange(merged)
      refs.current[Math.min(merged.length, 5)]?.focus()
      return
    }
    setAt(index, clean)
    if (index < 5) refs.current[index + 1]?.focus()
  }

  const handleKey = (index: number, e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Backspace' && !digits[index] && index > 0) refs.current[index - 1]?.focus()
    if (e.key === 'ArrowLeft' && index > 0) refs.current[index - 1]?.focus()
    if (e.key === 'ArrowRight' && index < 5) refs.current[index + 1]?.focus()
  }

  const handlePaste = (e: ClipboardEvent<HTMLInputElement>) => {
    const pasted = e.clipboardData.getData('text').replace(/\D/g, '').slice(0, 6)
    if (pasted) {
      e.preventDefault()
      onChange(pasted)
      refs.current[Math.min(pasted.length, 5)]?.focus()
    }
  }

  return (
    <fieldset className="otp" aria-describedby={error ? `${groupId}-error` : undefined}>
      <legend>{label}</legend>
      <div className="otp__boxes">
        {digits.map((digit, i) => (
          <input
            key={i}
            ref={(el) => {
              refs.current[i] = el
            }}
            className="otp__box"
            inputMode="numeric"
            autoComplete={i === 0 ? 'one-time-code' : 'off'}
            pattern="[0-9]*"
            maxLength={6}
            value={digit}
            disabled={disabled}
            aria-label={`Digit ${i + 1} of 6`}
            aria-invalid={error ? true : undefined}
            onChange={(e) => handleChange(i, e.target.value)}
            onKeyDown={(e) => handleKey(i, e)}
            onPaste={handlePaste}
            onFocus={(e) => e.target.select()}
          />
        ))}
      </div>
      {error && (
        <span className="error" id={`${groupId}-error`}>
          {error}
        </span>
      )}
    </fieldset>
  )
}
