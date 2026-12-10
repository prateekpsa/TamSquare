import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { getCalcNode, getMethodTree } from '../../../api/results'
import type { CalcNode, MethodInput, Range } from '../../../api/types'
import { TierBadge, GradeBadge } from './badges'

type Ctx = { estimateId: string; onOpenFact: (id: string) => void; onOpenAssumption: (id: string) => void }

const fmtRange = (r?: Range | null) => (r ? `${trim(r.low)} / ${trim(r.base)} / ${trim(r.high)}` : '')
const trim = (s: string) => (s.includes('.') ? s.replace(/\.?0+$/, '') : s)

function TruncatedNode({ input, ctx }: { input: MethodInput; ctx: Ctx }) {
  const [open, setOpen] = useState(false)
  const q = useQuery({
    queryKey: ['calc-node', ctx.estimateId, input.id],
    queryFn: ({ signal }) => getCalcNode(ctx.estimateId, input.id, signal),
    enabled: open,
  })
  if (!open)
    return (
      <button type="button" className="text-blue-800 underline" onClick={() => setOpen(true)}>
        {input.label} (load more)
      </button>
    )
  if (q.isPending) return <span role="status">Loading {input.label}…</span>
  if (q.isError) return <span role="alert" className="text-red-800">Could not load {input.label}.</span>
  return <NodeView node={q.data} ctx={ctx} />
}

function InputView({ input, ctx }: { input: MethodInput; ctx: Ctx }) {
  const role = <span className="text-xs uppercase text-gray-600">{input.role}</span>
  if (input.kind === 'fact')
    return (
      <span className="flex flex-wrap items-center gap-2">
        {role}
        <button type="button" className="text-blue-800 underline" onClick={() => ctx.onOpenFact(input.id)}>{input.label}</button>
        {input.value && <span>{trim(input.value)}</span>}
        {input.tier && <TierBadge tier={input.tier} />}
      </span>
    )
  if (input.kind === 'assumption')
    return (
      <span className="flex flex-wrap items-center gap-2">
        {role}
        <button type="button" className="text-blue-800 underline" onClick={() => ctx.onOpenAssumption(input.id)}>{input.label}</button>
        <span className="text-gray-700">{fmtRange(input.range)}</span>
      </span>
    )
  if (input.node && !input.node.truncated) return <NodeView node={input.node} ctx={ctx} />
  return <span className="flex gap-2">{role}<TruncatedNode input={input} ctx={ctx} /></span>
}

function NodeView({ node, ctx }: { node: CalcNode; ctx: Ctx }) {
  return (
    <details open className="ml-2 border-l pl-3">
      <summary className="cursor-pointer py-0.5">
        <span className="font-medium">{node.label}</span>
        {node.expression && <code className="ml-2 text-xs text-gray-700">{node.expression}</code>}
        {node.range && <span className="ml-2 text-xs text-gray-700">{fmtRange(node.range)}</span>}
      </summary>
      <ul className="space-y-1">
        {node.inputs.map((i) => (
          <li key={`${i.kind}-${i.id}-${i.role}`}><InputView input={i} ctx={ctx} /></li>
        ))}
      </ul>
    </details>
  )
}

export default function MethodTree({ revision, ...ctx }: Ctx & { revision?: number }) {
  const q = useQuery({
    queryKey: ['method-tree', ctx.estimateId, revision],
    queryFn: ({ signal }) => getMethodTree(ctx.estimateId, revision, signal),
  })
  return (
    <section aria-labelledby="mt-h" className="space-y-2">
      <h2 id="mt-h" className="text-lg font-semibold">How it was calculated</h2>
      {q.isPending ? (
        <p role="status">Loading method tree…</p>
      ) : q.isError ? (
        <p role="alert" className="text-red-800">Could not load the method tree. <button type="button" className="underline" onClick={() => q.refetch()}>Retry</button></p>
      ) : (
        q.data.measures.map((m) => (
          <details key={m.measure} className="rounded border bg-white p-2">
            <summary className="cursor-pointer font-semibold">{m.measure}</summary>
            {m.methods.map((me) => (
              <div key={me.method} className="mt-2">
                <p className="flex flex-wrap items-center gap-2 text-sm">
                  <span className="font-medium">{me.method.replace(/_/g, ' ')}</span>
                  <span className="text-gray-600">{me.formula_id}</span>
                  <span>{me.status}</span>
                  {me.weight && <span>weight {trim(me.weight)}</span>}
                  {me.grade && <GradeBadge grade={me.grade} />}
                  <span className="text-gray-700">{fmtRange(me.range)}</span>
                </p>
                {me.root && <NodeView node={me.root} ctx={ctx} />}
              </div>
            ))}
          </details>
        ))
      )}
    </section>
  )
}
