import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ApiError, errorMessage } from '../../api/client'
import { useAuth } from '../../auth/AuthContext'
import { landingFor } from '../../auth/roles'
import { PasswordField, TextField } from '../../components/Fields'
import { Notice } from '../../components/States'
import { validateEmail } from '../../lib/validation'
import { AuthShell } from './AuthShell'

export default function Login() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [email, setEmail] = useState(params.get('email') ?? '')
  const [password, setPassword] = useState('')
  const [errors, setErrors] = useState<{ email?: string | null; password?: string | null }>({})
  const [formError, setFormError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const reason = params.get('reason')

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const next = { email: validateEmail(email), password: password ? null : 'Enter your password.' }
    setErrors(next)
    setFormError(null)
    if (next.email || next.password) return
    setBusy(true)
    try {
      const user = await login(email.trim().toLowerCase(), password)
      navigate(landingFor(user, params.get('next')), { replace: true })
    } catch (error) {
      // Correct password but the e-mail is not verified yet: no session was created.
      // Send the person to the code screen with their address filled in.
      if (error instanceof ApiError && error.code === 'email_not_verified') {
        const next = params.get('next')
        navigate(`/verify-email?email=${encodeURIComponent(email.trim().toLowerCase())}&unverified=1${next ? `&next=${encodeURIComponent(next)}` : ''}`, { replace: true })
        return
      }
      setFormError(errorMessage(error))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthShell
      title="Log in to PakFind"
      intro={<p>One login for shoppers, sellers and the PakFind team. We take you to the right place for your account.</p>}
    >
      {reason === 'verified' && <Notice tone="success">Your e-mail address is verified. Log in to continue.</Notice>}
      {reason === 'reset' && <Notice tone="success">Your password was changed. Log in with your new password.</Notice>}
      {formError && <Notice tone="error">{formError}</Notice>}
      <form onSubmit={submit} noValidate>
        <TextField
          label="E-mail address"
          type="email"
          autoComplete="email"
          value={email}
          onChange={setEmail}
          error={errors.email}
          required
        />
        <PasswordField
          label="Password"
          autoComplete="current-password"
          value={password}
          onChange={setPassword}
          error={errors.password}
          required
        />
        <div className="auth__row">
          <Link to={`/forgot-password${email ? `?email=${encodeURIComponent(email)}` : ''}`}>Forgot your password?</Link>
        </div>
        <button type="submit" className="btn btn--block" disabled={busy}>
          {busy ? 'Logging in…' : 'Log in'}
        </button>
      </form>
      <p className="auth__switch">
        New to PakFind? <Link to="/register">Create a shopper account</Link>
      </p>
      <p className="auth__switch auth__switch--seller">
        Selling on PakFind? <Link to="/sell/register">Register your business</Link>
      </p>
    </AuthShell>
  )
}
