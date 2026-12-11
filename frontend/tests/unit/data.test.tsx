import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { GradeBadge, MetricCard, Money, StatusBadge, Stepper, TierBadge } from '../../src/components/data'

describe('data components', () => {
  it('GradeBadge and TierBadge carry their meaning as text', () => {
    render(
      <>
        <GradeBadge grade="B" />
        <TierBadge tier="A" />
        <StatusBadge status="awaiting_confirmation" />
      </>,
    )
    expect(screen.getByText('Grade B')).toBeInTheDocument()
    expect(screen.getByTitle('Tier A: official statistics')).toHaveTextContent('Tier A (Tier A: official statistics)')
    expect(screen.getByText('Needs confirmation')).toBeInTheDocument()
  })

  it('Money formats decimal strings without float maths and shows the full figure on hover', () => {
    render(<Money value="158600000.000000" currency="USD" />)
    expect(screen.getByText('USD 158.6M')).toHaveAttribute('title', 'USD 158,600,000')
  })

  it('MetricCard shows base, range, grade and the divergence driver', () => {
    render(
      <MetricCard
        title="TAM"
        range={{ low: '118000000', base: '158600000', high: '201000000' }}
        currency="USD"
        grade="B"
        divergence={{ driver: 'cloud adoption share' }}
      />,
    )
    expect(screen.getByRole('heading', { name: 'TAM', level: 3 })).toBeInTheDocument()
    expect(screen.getByText('USD 158.6M')).toBeInTheDocument()
    expect(screen.getByText('Base case')).toBeInTheDocument()
    expect(screen.getByText('Low 118M')).toBeInTheDocument()
    expect(screen.getByText('High 201M')).toBeInTheDocument()
    expect(screen.getByText('Grade B')).toBeInTheDocument()
    expect(screen.getByText(/mainly because of cloud adoption share/)).toBeInTheDocument()
  })

  it('Stepper marks the running step as current and names each status', () => {
    render(
      <Stepper
        aria-label="Progress"
        steps={[
          { id: 'a', label: 'Parse', status: 'succeeded' },
          { id: 'b', label: 'Fetch', status: 'running' },
          { id: 'c', label: 'Write', status: 'pending' },
        ]}
      />,
    )
    const items = screen.getAllByRole('listitem')
    expect(items[1]).toHaveAttribute('aria-current', 'step')
    expect(items[0]).toHaveTextContent('Parse (done)')
    expect(items[2]).toHaveTextContent('Write (not started)')
  })

  it('GradeBadge with explain opens a note on what the grades mean', async () => {
    render(<GradeBadge grade="B" explain />)
    await userEvent.click(screen.getByRole('button', { name: /Grade B/ }))
    expect(await screen.findByText('Evidence grade B')).toBeInTheDocument()
    expect(screen.getByText(/Mostly web evidence, or a single method/)).toBeInTheDocument()
  })
})
