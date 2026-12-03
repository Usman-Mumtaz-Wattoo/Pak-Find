import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../../auth/AuthContext'
import { PasswordField } from '../../components/Fields'
import { Notice } from '../../components/States'
import { validatePassword } from '../../lib/validation'
import { AuthShell } from './AuthShell'

export default function ResetPassword() {
  const { setSupabasePassword } = useAuth()
  const navigate = useNavigate()
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    const passwordError = validatePassword(password)
    if (passwordError) return setError(passwordError)
    if (password !== confirm) return setError('The passwords do not match.')
    setBusy(true)
    setError(null)
    try {
      await setSupabasePassword(password)
      navigate('/login?reason=reset', { replace: true })
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not update your password.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthShell title="Choose a new password" intro={<p>Your password must be at least 8 characters, with letters and a number.</p>}>
      {error && <Notice tone="error">{error}</Notice>}
      <form onSubmit={submit} noValidate>
        <PasswordField label="New password" value={password} onChange={setPassword} autoComplete="new-password" />
        <PasswordField label="Confirm new password" value={confirm} onChange={setConfirm} autoComplete="new-password" />
        <button type="submit" className="btn btn--block" disabled={busy}>
          {busy ? 'Updating…' : 'Set new password'}
        </button>
      </form>
      <p className="auth__switch small"><Link to="/login">Back to log in</Link></p>
    </AuthShell>
  )
}
