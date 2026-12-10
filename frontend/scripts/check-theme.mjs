#!/usr/bin/env node
// Theme guard: visual values may only live in src/theme/ (frontend/uiux_reform.md §4.5).
//
//   npm run lint:theme              blocking rules fail; report-only rules print counts
//   npm run lint:theme -- --strict  every rule blocks (the Phase 5 default)
//   npm run lint:theme -- --verbose list every report-only hit as file:line
//
// Escape hatch for a real false positive: end the line with `// theme-ignore-line`.

import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, relative, sep } from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT = fileURLToPath(new URL('..', import.meta.url))
const SCAN_DIRS = ['src']
const SKIP_DIRS = new Set([join('src', 'theme')])
const EXTENSIONS = new Set(['.ts', '.tsx', '.css'])
const IGNORE_MARK = 'theme-ignore-line'

const PALETTE =
  'slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose'
const COLOR_UTILS = 'bg|text|border|border-[trblxy]|ring|ring-offset|fill|stroke|divide|outline|decoration|accent|caret|placeholder|shadow|from|via|to'

/** level: 'error' blocks now; 'report' prints a count until Phase 5 makes it blocking. */
const RULES = [
  {
    id: 'raw-colour',
    level: 'error',
    help: 'Raw colour value. Use a semantic token class, or cssColor() from src/theme/tokens.ts in JS.',
    re: /(?<![\w&/])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})\b|\b(?:rgba?|hsla?|hwb|oklch|oklab|lab|lch|color-mix)\(/g,
  },
  {
    id: 'inline-style',
    level: 'error',
    help: 'Inline style. The CSP forbids it (style-src \'self\'); use token classes.',
    re: /\bstyle=\{/g,
  },
  {
    id: 'default-palette',
    level: 'report',
    help: 'Tailwind default palette class. Use a semantic token (text-fg-muted, bg-surface, border-border, …).',
    re: new RegExp(`(?<![\\w-])(?:${COLOR_UTILS})-(?:(?:${PALETTE})-\\d{2,3}|white|black)(?:\\/\\d{1,3})?(?![\\w-])`, 'g'),
  },
  {
    id: 'arbitrary-value',
    level: 'report',
    help: 'Arbitrary value class. Add a token to theme.css (e.g. max-w-dialog) and use that.',
    // `w-[90vw]` but not variants such as `data-[state=open]:` (followed by a colon).
    re: /(?<![\w-])(?:[a-z]+-)+\[[^\]\s]+\](?!:)/g,
  },
]

function* walk(dir) {
  for (const name of readdirSync(dir)) {
    const full = join(dir, name)
    const rel = relative(ROOT, full)
    if (statSync(full).isDirectory()) {
      if (!SKIP_DIRS.has(rel)) yield* walk(full)
    } else if (EXTENSIONS.has(name.slice(name.lastIndexOf('.')))) {
      yield full
    }
  }
}

const args = new Set(process.argv.slice(2))
const strict = args.has('--strict')
const verbose = args.has('--verbose')

const hits = new Map(RULES.map((r) => [r.id, []]))
for (const dir of SCAN_DIRS) {
  for (const file of walk(join(ROOT, dir))) {
    const rel = relative(ROOT, file).split(sep).join('/')
    readFileSync(file, 'utf8')
      .split(/\r?\n/)
      .forEach((line, i) => {
        if (line.includes(IGNORE_MARK)) return
        for (const rule of RULES) {
          for (const m of line.matchAll(rule.re)) hits.get(rule.id).push(`${rel}:${i + 1}  ${m[0]}`)
        }
      })
  }
}

let failed = false
for (const rule of RULES) {
  const list = hits.get(rule.id)
  const blocking = strict || rule.level === 'error'
  if (!list.length) {
    console.log(`  ok    ${rule.id}`)
    continue
  }
  if (blocking) failed = true
  console.log(`  ${blocking ? 'FAIL ' : 'report'} ${rule.id}: ${list.length}  (${rule.help})`)
  if (blocking || verbose) for (const h of list) console.log(`         ${h}`)
}

if (failed) {
  console.error('\ncheck-theme: visual values belong in src/theme/theme.css.')
  process.exit(1)
}
console.log('\ncheck-theme: passed' + (strict ? ' (strict).' : '. Report-only rules become blocking in Phase 5.'))
