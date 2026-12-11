import type { CalcNode, Measure, MethodInput, MethodTree, Tier } from '../../../api/types'

export interface FactInputUse {
  measure: Measure
  method: string
  role: string
}

/** One fact used somewhere in the method tree, with every place it is used. */
export interface FactInputRef {
  id: string
  label: string
  value: string
  tier: Tier
  uses: FactInputUse[]
}

/**
 * Every fact input in a method tree, de-duplicated by fact id, in first-seen order.
 * Truncated nodes (loaded on demand) are not walked, so their facts are not included.
 */
export function collectFactInputs(tree: MethodTree): FactInputRef[] {
  const byId = new Map<string, FactInputRef>()
  const visit = (node: CalcNode, measure: Measure, method: string, seen: Set<CalcNode>) => {
    if (seen.has(node)) return
    seen.add(node)
    node.inputs.forEach((input: MethodInput) => {
      if (input.kind === 'fact') {
        const use = { measure, method, role: input.role }
        const existing = byId.get(input.id)
        if (existing) existing.uses.push(use)
        else byId.set(input.id, { id: input.id, label: input.label, value: input.value, tier: input.tier, uses: [use] })
      } else if (input.kind === 'node' && input.node && !input.node.truncated) {
        visit(input.node, measure, method, seen)
      }
    })
  }
  tree.measures.forEach((m) =>
    m.methods.forEach((me) => {
      if (me.root) visit(me.root, m.measure, me.method, new Set())
    }),
  )
  return [...byId.values()]
}
