import { useState, type FormEvent } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import type { AssistantAskResponse } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { ActionDialog, Toast } from '../admin/common'

/**
 * Shopper actions on a product page, all backed by real endpoints:
 * Buyer-Seller Communication Assistant (POST /assistant/ask),
 * ask the seller a question (POST /enquiries) and report a listing (POST /products/{id}/reports).
 */
export function ProductActions({ productId, productTitle, isOwnProduct }: { productId: string; productTitle: string; isOwnProduct: boolean }) {
  const { user } = useAuth()
  const location = useLocation()
  const [dialog, setDialog] = useState<'ask' | 'report' | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const [assistantOpen, setAssistantOpen] = useState(false)
  const [assistantQuestion, setAssistantQuestion] = useState('')
  const [assistantBusy, setAssistantBusy] = useState(false)
  const [assistantError, setAssistantError] = useState<string | null>(null)
  const [assistantReply, setAssistantReply] = useState<AssistantAskResponse | null>(null)

  const submitAssistant = async (e: FormEvent) => {
    e.preventDefault()
    if (assistantQuestion.trim().length < 3) {
      setAssistantError('Write a question (at least 3 characters).')
      return
    }
    setAssistantBusy(true)
    setAssistantError(null)
    try {
      const res = await api<AssistantAskResponse>('/assistant/ask', {
        method: 'POST',
        body: { product_id: productId, question: assistantQuestion.trim() },
      })
      setAssistantReply(res)
      setAssistantQuestion('')
    } catch (err) {
      setAssistantError(errorMessage(err))
    } finally {
      setAssistantBusy(false)
    }
  }

  if (!user) {
    return (
      <p className="small muted product-actions product-actions--guest">
        <Link to={`/login?next=${encodeURIComponent(location.pathname)}`}>Log in</Link> to ask the seller a question, check availability with PakFind Assistant, or report this listing.
      </p>
    )
  }
  if (isOwnProduct) return null

  return (
    <div className="product-actions">
      <button type="button" className="btn btn--soft btn--small" onClick={() => setAssistantOpen((v) => !v)}>
        {assistantOpen ? 'Hide availability assistant' : 'Check availability & ask assistant'}
      </button>
      <button type="button" className="btn btn--ghost btn--small" onClick={() => setDialog('ask')}>
        Ask the seller a question
      </button>
      <button type="button" className="link-button small" onClick={() => setDialog('report')}>
        Report this listing
      </button>
      {assistantOpen && (
        <div className="assistant-panel" role="region" aria-label="Availability assistant">
          <form onSubmit={submitAssistant} className="assistant-panel__form">
            <label htmlFor="assistant-q" className="visually-hidden">Ask about stock, size, color, or delivery</label>
            <input
              id="assistant-q"
              className="input assistant-panel__input"
              placeholder="e.g. Is size M in black currently in stock?"
              value={assistantQuestion}
              onChange={(e) => setAssistantQuestion(e.target.value)}
            />
            <button type="submit" className="btn btn--small" disabled={assistantBusy}>
              {assistantBusy ? 'Checking…' : 'Ask'}
            </button>
          </form>
          {assistantError && <p className="error small" role="alert" style={{ marginTop: 8 }}>{assistantError}</p>}
          {assistantReply && (
            <div className="assistant-panel__reply">
              <p><strong>{assistantReply.answer}</strong></p>
              <p className="small muted">
                Status: {assistantReply.resolution_status.replace(/_/g, ' ')} · Topic: {assistantReply.question_topic} ·{' '}
                {assistantReply.ai_capability_status === 'pending_external_ai'
                  ? 'Rule-based check (external AI pending)'
                  : assistantReply.provider_name}
              </p>
            </div>
          )}
        </div>
      )}
      <ActionDialog
        open={dialog === 'ask'}
        title="Ask the seller"
        description={<>Your question goes to the seller of “{productTitle}”. Replies appear in your account. Phone numbers and links are hidden from messages for your safety.</>}
        fields={[
          { name: 'subject', label: 'Subject', initial: `Question about ${productTitle}`.slice(0, 200), minLength: 3 },
          { name: 'message', label: 'Your question', type: 'textarea', minLength: 2 },
        ]}
        submitLabel="Send question"
        onClose={() => setDialog(null)}
        onSubmit={async (v) => {
          await api('/enquiries', { method: 'POST', body: { product_id: productId, subject: String(v.subject).trim(), initial_message: String(v.message).trim() } })
          setToast('Question sent. You will see the reply in your account.')
        }}
      />
      <ActionDialog
        open={dialog === 'report'}
        title="Report this listing"
        description="PakFind reviews every report. Tell us what is wrong."
        fields={[
          {
            name: 'reason',
            label: 'Reason',
            type: 'select',
            options: [
              { value: 'counterfeit', label: 'Looks counterfeit' },
              { value: 'misleading_brand', label: 'Misleading brand claim' },
              { value: 'prohibited_item', label: 'Prohibited item' },
              { value: 'other', label: 'Something else' },
            ],
          },
          { name: 'details', label: 'Details', type: 'textarea', minLength: 10, hint: 'At least 10 characters.' },
        ]}
        submitLabel="Send report"
        onClose={() => setDialog(null)}
        onSubmit={async (v) => {
          await api(`/products/${productId}/reports`, { method: 'POST', body: { reason: v.reason, details: String(v.details).trim() } })
          setToast('Report sent. Thank you.')
        }}
      />
      <Toast message={toast} onDone={() => setToast(null)} />
    </div>
  )
}
