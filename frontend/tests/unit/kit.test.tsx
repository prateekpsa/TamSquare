import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../src/api/client'
import {
  Badge,
  Button,
  Callout,
  Checkbox,
  ConfirmDialog,
  Dialog,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
  Drawer,
  EmptyState,
  ErrorState,
  Field,
  IconButton,
  Input,
  Select,
  Skeleton,
  Switch,
  Table,
  TBody,
  Td,
  Th,
  THead,
  Tr,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
  Textarea,
} from '../../src/components/ui'

// Radix menus/popper call these DOM APIs that jsdom does not implement.
describe('Button', () => {
  it('defaults to type="button"', () => {
    render(<Button>Save</Button>)
    expect(screen.getByRole('button', { name: 'Save' })).toHaveAttribute('type', 'button')
  })

  it('loading keeps focus, marks busy and ignores clicks', async () => {
    const onClick = vi.fn()
    render(<Button loading onClick={onClick}>Save</Button>)
    const btn = screen.getByRole('button', { name: 'Save' })
    // aria-disabled, not disabled: a keyboard user keeps their place, and the name is not "Working… Save".
    expect(btn).not.toBeDisabled()
    expect(btn).toHaveAttribute('aria-disabled', 'true')
    expect(btn).toHaveAttribute('aria-busy', 'true')
    expect(within(btn).queryByRole('status')).not.toBeInTheDocument()
    btn.focus()
    await userEvent.click(btn)
    expect(onClick).not.toHaveBeenCalled()
    expect(btn).toHaveFocus()
  })

  it('renders variants differently', () => {
    render(
      <>
        <Button>Primary</Button>
        <Button variant="danger">Danger</Button>
      </>,
    )
    expect(screen.getByRole('button', { name: 'Danger' }).className).not.toBe(
      screen.getByRole('button', { name: 'Primary' }).className,
    )
  })
})

describe('IconButton', () => {
  it('takes its accessible name from label', () => {
    render(<IconButton label="Delete row" icon={<svg />} />)
    expect(screen.getByRole('button', { name: 'Delete row' })).toBeInTheDocument()
  })
})

describe('Badge', () => {
  it('renders tones differently', () => {
    render(
      <>
        <Badge tone="success">ok</Badge>
        <Badge tone="danger">bad</Badge>
      </>,
    )
    expect(screen.getByText('ok').className).not.toBe(screen.getByText('bad').className)
  })
})

describe('Field', () => {
  it('labels Input, Textarea and Select', () => {
    render(
      <>
        <Field label="Name">
          <Input />
        </Field>
        <Field label="Notes">
          <Textarea />
        </Field>
        <Field label="Region">
          <Select>
            <option>EU</option>
          </Select>
        </Field>
      </>,
    )
    expect(screen.getByLabelText('Name').tagName).toBe('INPUT')
    expect(screen.getByLabelText('Notes').tagName).toBe('TEXTAREA')
    expect(screen.getByLabelText('Region').tagName).toBe('SELECT')
  })

  it('links hint and error via aria-describedby and marks invalid', () => {
    render(
      <Field label="Email" hint="Work address" error="Required field">
        <Input />
      </Field>,
    )
    const input = screen.getByLabelText('Email')
    expect(input).toHaveAccessibleDescription('Work address Required field')
    expect(input).toHaveAttribute('aria-invalid', 'true')
  })

  it('without error the control is not invalid', () => {
    render(
      <Field label="Email" hint="Work address">
        <Input />
      </Field>,
    )
    const input = screen.getByLabelText('Email')
    expect(input).toHaveAccessibleDescription('Work address')
    expect(input).not.toHaveAttribute('aria-invalid')
    expect(input).not.toBeRequired()
  })

  it('required sets required on the control', () => {
    render(
      <Field label="Title" required>
        <Input />
      </Field>,
    )
    expect(screen.getByRole('textbox', { name: 'Title' })).toBeRequired()
  })
})

describe('Select', () => {
  it('works with userEvent.selectOptions', async () => {
    const onChange = vi.fn()
    render(
      <Field label="Region">
        <Select defaultValue="eu" onChange={(e) => onChange(e.target.value)}>
          <option value="eu">EU</option>
          <option value="us">US</option>
        </Select>
      </Field>,
    )
    const select = screen.getByLabelText('Region')
    await userEvent.setup().selectOptions(select, 'us')
    expect(select).toHaveValue('us')
    expect(onChange).toHaveBeenCalledWith('us')
  })
})

describe('Checkbox', () => {
  function Controlled({ spy }: { spy: (v: boolean) => void }) {
    const [checked, setChecked] = useState(false)
    return (
      <Checkbox
        checked={checked}
        label="Include drafts"
        onCheckedChange={(v) => {
          spy(v)
          setChecked(v)
        }}
      />
    )
  }

  it('has role checkbox and toggles when the label is clicked', async () => {
    const spy = vi.fn()
    render(<Controlled spy={spy} />)
    const box = screen.getByRole('checkbox', { name: 'Include drafts' })
    expect(box).not.toBeChecked()
    await userEvent.setup().click(screen.getByText('Include drafts'))
    expect(spy).toHaveBeenCalledWith(true)
    expect(box).toBeChecked()
  })
})

describe('Switch', () => {
  function Controlled({ spy }: { spy: (v: boolean) => void }) {
    const [checked, setChecked] = useState(false)
    return (
      <Switch
        checked={checked}
        label="Auto refresh"
        onCheckedChange={(v) => {
          spy(v)
          setChecked(v)
        }}
      />
    )
  }

  it('has role switch and toggles when the label is clicked', async () => {
    const spy = vi.fn()
    render(<Controlled spy={spy} />)
    const sw = screen.getByRole('switch', { name: 'Auto refresh' })
    await userEvent.setup().click(screen.getByText('Auto refresh'))
    expect(spy).toHaveBeenCalledWith(true)
    expect(sw).toBeChecked()
  })

  it('toggles with Space', async () => {
    const spy = vi.fn()
    render(<Controlled spy={spy} />)
    const sw = screen.getByRole('switch', { name: 'Auto refresh' })
    sw.focus()
    const user = userEvent.setup()
    await user.keyboard(' ')
    expect(spy).toHaveBeenLastCalledWith(true)
    expect(sw).toBeChecked()
    await user.keyboard(' ')
    expect(spy).toHaveBeenLastCalledWith(false)
    expect(sw).not.toBeChecked()
  })
})

describe('Tabs', () => {
  it('ArrowRight moves to the next tab and shows its panel', async () => {
    render(
      <Tabs defaultValue="a">
        <TabsList aria-label="Sections">
          <TabsTrigger value="a">Alpha</TabsTrigger>
          <TabsTrigger value="b">Beta</TabsTrigger>
        </TabsList>
        <TabsContent value="a">Alpha panel</TabsContent>
        <TabsContent value="b">Beta panel</TabsContent>
      </Tabs>,
    )
    const user = userEvent.setup()
    const alpha = screen.getByRole('tab', { name: 'Alpha' })
    expect(alpha).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('tabpanel')).toHaveTextContent('Alpha panel')

    await user.click(alpha)
    await user.keyboard('{ArrowRight}')
    const beta = screen.getByRole('tab', { name: 'Beta' })
    expect(beta).toHaveFocus()
    expect(beta).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('tabpanel', { name: 'Beta' })).toHaveTextContent('Beta panel')
  })
})

describe('Table', () => {
  it('renders column headers and is named by its caption', () => {
    render(
      <Table caption="Sources" captionHidden>
        <THead>
          <Tr>
            <Th>Name</Th>
            <Th numeric>Value</Th>
          </Tr>
        </THead>
        <TBody>
          <Tr>
            <Td>A</Td>
            <Td numeric>1</Td>
          </Tr>
        </TBody>
      </Table>,
    )
    const table = screen.getByRole('table', { name: 'Sources' })
    expect(within(table).getAllByRole('columnheader').map((h) => h.textContent)).toEqual(['Name', 'Value'])
    expect(within(table).getByRole('cell', { name: '1' })).toBeInTheDocument()
  })
})

describe('Dialog', () => {
  it('renders a dialog named by its title and closes on Escape', async () => {
    const onOpenChange = vi.fn()
    render(
      <Dialog open onOpenChange={onOpenChange} title="Edit source">
        <p>Body</p>
      </Dialog>,
    )
    const dialog = screen.getByRole('dialog', { name: 'Edit source' })
    expect(within(dialog).getByText('Body')).toBeInTheDocument()
    await userEvent.setup().keyboard('{Escape}')
    expect(onOpenChange).toHaveBeenCalledWith(false)
  })

  it('close button calls onOpenChange(false)', async () => {
    const onOpenChange = vi.fn()
    render(<Dialog open onOpenChange={onOpenChange} title="Edit source" />)
    await userEvent.setup().click(screen.getByRole('button', { name: 'Close' }))
    expect(onOpenChange).toHaveBeenCalledWith(false)
  })
})

describe('Drawer', () => {
  it('renders a dialog named by its title and closes on Escape', async () => {
    const onOpenChange = vi.fn()
    render(<Drawer open onOpenChange={onOpenChange} title="Details" description="Run details" />)
    expect(screen.getByRole('dialog', { name: 'Details' })).toHaveAccessibleDescription('Run details')
    await userEvent.setup().keyboard('{Escape}')
    expect(onOpenChange).toHaveBeenCalledWith(false)
  })
})

describe('ConfirmDialog', () => {
  function renderConfirm() {
    const onOpenChange = vi.fn()
    const onConfirm = vi.fn()
    render(
      <ConfirmDialog
        open
        onOpenChange={onOpenChange}
        title="Cancel run?"
        description="This stops the run."
        confirmLabel="Stop run"
        tone="danger"
        onConfirm={onConfirm}
      />,
    )
    return { onOpenChange, onConfirm }
  }

  it('is an alertdialog with focus on Cancel', () => {
    renderConfirm()
    const dlg = screen.getByRole('alertdialog', { name: 'Cancel run?' })
    expect(dlg).toHaveAccessibleDescription('This stops the run.')
    expect(within(dlg).getByRole('button', { name: 'Cancel' })).toHaveFocus()
  })

  it('Cancel calls onOpenChange(false)', async () => {
    const { onOpenChange, onConfirm } = renderConfirm()
    await userEvent.setup().click(screen.getByRole('button', { name: 'Cancel' }))
    expect(onOpenChange).toHaveBeenCalledWith(false)
    expect(onConfirm).not.toHaveBeenCalled()
  })

  it('confirm calls onConfirm', async () => {
    const { onConfirm } = renderConfirm()
    await userEvent.setup().click(screen.getByRole('button', { name: 'Stop run' }))
    expect(onConfirm).toHaveBeenCalledTimes(1)
  })
})

describe('DropdownMenu', () => {
  it('opens from the keyboard and selecting an item calls onSelect', async () => {
    const onEdit = vi.fn()
    const onDelete = vi.fn()
    render(
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button>Actions</Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent>
          <DropdownMenuItem onSelect={onEdit}>Edit</DropdownMenuItem>
          <DropdownMenuItem tone="danger" onSelect={onDelete}>
            Delete
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>,
    )
    const user = userEvent.setup()
    screen.getByRole('button', { name: 'Actions' }).focus()
    await user.keyboard('{Enter}')
    const menu = await screen.findByRole('menu')
    expect(within(menu).getAllByRole('menuitem').map((i) => i.textContent)).toEqual(['Edit', 'Delete'])

    await user.click(within(menu).getByRole('menuitem', { name: 'Delete' }))
    expect(onDelete).toHaveBeenCalledTimes(1)
    expect(onEdit).not.toHaveBeenCalled()
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
  })
})

describe('Callout', () => {
  it('passes role through and renders title and body', () => {
    render(
      <Callout tone="danger" role="alert" title="Failed">
        Could not save.
      </Callout>,
    )
    const alert = screen.getByRole('alert')
    expect(alert).toHaveTextContent('Failed')
    expect(alert).toHaveTextContent('Could not save.')
  })

  it('has no role by default', () => {
    render(<Callout>Note</Callout>)
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
  })
})

describe('Skeleton', () => {
  it('is hidden from assistive tech', () => {
    const { container } = render(<Skeleton />)
    expect(container.firstChild).toHaveAttribute('aria-hidden', 'true')
  })
})

describe('EmptyState', () => {
  it('shows title, description and action', () => {
    render(<EmptyState title="No estimates" description="Create one to start." action={<Button>New estimate</Button>} />)
    expect(screen.getByText('No estimates')).toBeInTheDocument()
    expect(screen.getByText('Create one to start.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'New estimate' })).toBeInTheDocument()
  })
})

describe('ErrorState', () => {
  it('shows the message, Request ID for an ApiError and a Try again button', async () => {
    const onRetry = vi.fn()
    render(<ErrorState error={new ApiError(500, 'server_error', 'Boom', null, 'req-123')} onRetry={onRetry} />)
    const alert = screen.getByRole('alert')
    expect(alert).toHaveTextContent('Something went wrong')
    expect(alert).toHaveTextContent('Boom')
    expect(alert).toHaveTextContent('Request ID: req-123')
    await userEvent.setup().click(screen.getByRole('button', { name: 'Try again' }))
    expect(onRetry).toHaveBeenCalledTimes(1)
  })

  it('uses a not-found message for a 404 ApiError', () => {
    render(<ErrorState error={new ApiError(404, 'not_found', 'raw')} />)
    expect(screen.getByText('Not found, or you do not have access.')).toBeInTheDocument()
    expect(screen.queryByText(/Request ID/)).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument()
  })
})
