import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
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
    expect(button).toHaveAttribute('aria-disabled', 'true')
    resolve()
    await vi.waitFor(() => expect(button).not.toHaveAttribute('aria-disabled'))
  })

  it('rejects whitespace-only input without calling onSubmit', async () => {
    const onSubmit = vi.fn()
    render(<QuestionForm onSubmit={onSubmit} />)
    await userEvent.type(screen.getByLabelText('Question'), '            ')
    await userEvent.click(screen.getByRole('button', { name: /send/i }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Enter a question')
    expect(screen.getByLabelText('Question')).toBeInvalid()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('flags a question over the limit as soon as it is too long', async () => {
    render(<QuestionForm onSubmit={vi.fn()} />)
    await userEvent.click(screen.getByLabelText('Question'))
    await userEvent.paste('x'.repeat(2001))
    expect(screen.getByText('2001/2000')).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('at most 2000 characters')
  })

  it('shows a server error next to the Send button', () => {
    render(<QuestionForm onSubmit={vi.fn()} error="You have reached the estimate limit." />)
    expect(screen.getByRole('alert')).toHaveTextContent('You have reached the estimate limit.')
  })
})

describe('QuestionForm draft', () => {
  afterEach(() => sessionStorage.clear())

  it('keeps the unsent question and restores it, with a way to discard it', async () => {
    const { unmount } = render(<QuestionForm onSubmit={vi.fn()} draftKey="t-draft" />)
    await userEvent.type(screen.getByLabelText('Question'), 'TAM for drone crop spraying')
    unmount()

    render(<QuestionForm onSubmit={vi.fn()} draftKey="t-draft" />)
    expect(screen.getByLabelText('Question')).toHaveValue('TAM for drone crop spraying')
    await userEvent.click(screen.getByRole('button', { name: 'Discard draft' }))
    expect(screen.getByLabelText('Question')).toHaveValue('')
    expect(sessionStorage.getItem('t-draft')).toBeNull()
  })
})
