import { fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { OtpInput, PasswordField } from './Fields'

function OtpHarness({ onValue }: { onValue: (v: string) => void }) {
  const [v, setV] = useState('')
  return <OtpInput value={v} onChange={(x) => { setV(x); onValue(x) }} />
}

describe('OtpInput', () => {
  it('fills all six boxes from a pasted code', () => {
    let value = ''
    render(<OtpHarness onValue={(v) => (value = v)} />)
    const first = screen.getByLabelText('Digit 1 of 6')
    fireEvent.paste(first, { clipboardData: { getData: () => '12 34 56' } })
    expect(value).toBe('123456')
    expect((screen.getByLabelText('Digit 6 of 6') as HTMLInputElement).value).toBe('6')
  })
  it('ignores letters', () => {
    let value = ''
    render(<OtpHarness onValue={(v) => (value = v)} />)
    fireEvent.change(screen.getByLabelText('Digit 1 of 6'), { target: { value: 'a' } })
    expect(value).toBe('')
  })
})

describe('PasswordField', () => {
  it('toggles visibility with an accessible button', () => {
    render(<PasswordField label="Password" value="secret" onChange={() => {}} />)
    const input = screen.getByLabelText('Password') as HTMLInputElement
    expect(input.type).toBe('password')
    fireEvent.click(screen.getByRole('button', { name: /show password/i }))
    expect(input.type).toBe('text')
  })
})
