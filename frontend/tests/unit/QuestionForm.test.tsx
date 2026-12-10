import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { QuestionForm } from '../../src/features/estimates/components/QuestionForm'

describe('QuestionForm', () => {
  it('rejects questions shorter than 10 characters', async () => {
    const onSubmit = vi.fn()
    render(<QuestionForm onSubmit={onSubmit} />)
    await userEvent.type(screen.getByLabelText('Question'), 'too short')
    await userEvent.click(screen.getByRole('button', { name: /send/i }))
    expect(await screen.findByRole('alert')).toHaveTextContent('at least 10 characters')
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('submits once while pending, with confidentiality', async () => {
    let resolve!: () => void
    const onSubmit = vi.fn(() => new Promise<void>((r) => (resolve = r)))
    render(<QuestionForm onSubmit={onSubmit} />)
    await userEvent.type(screen.getByLabelText('Question'), 'TAM for drone crop spraying in India, 2026')
    await userEvent.selectOptions(screen.getByLabelText('Confidentiality'), 'confidential')
    const button = screen.getByRole('button', { name: /send/i })
    await userEvent.click(button)
    await userEvent.click(button)
    await userEvent.keyboard('{Enter}')
    expect(onSubmit).toHaveBeenCalledTimes(1)
    expect(onSubmit).toHaveBeenCalledWith({
      question: 'TAM for drone crop spraying in India, 2026',
      confidentiality: 'confidential',
    })
    expect(button).toBeDisabled()
    resolve()
    await vi.waitFor(() => expect(button).not.toBeDisabled())
  })
})
