import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import type { HtmlTagDescriptor, Plugin } from 'vite'

// Keeps the page <title>, theme-color meta tag, favicon/app icons and the web
// manifest in step with the single theme source: names come from
// src/theme/brand.json, colours from the Layer 1 primitives in src/theme/theme.css.
// No value is duplicated here. See frontend/uiux_reform.md §4.4.

type BrandJson = {
  productName: string
  appTitle: string
  description: string
  themeColorVar: string
  backgroundColorVar: string
  appIcons: { icon192: string; icon512: string; appleTouch: string }
}

type Icon = { file: string; url: string; source: Buffer }

const MANIFEST = 'manifest.webmanifest'

/** Literal value of a custom property in theme.css, e.g. `--ps-navy: #05304d;`. */
function readCssVar(css: string, name: string): string {
  const escaped = name.replace(/[-]/g, '\\-')
  const m = css.match(new RegExp(`${escaped}\\s*:\\s*([^;]+);`))
  const value = m?.[1].trim()
  if (!value || !/^#[0-9a-f]{3,8}$/i.test(value))
    throw new Error(`brand-meta: ${name} must be a literal hex colour in theme.css (got ${value ?? 'nothing'})`)
  return value
}

const escapeHtml = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')

export function brandMeta(opts: { brandFile: string; themeFile: string }): Plugin {
  let root = process.cwd()
  let base = '/'

  // Re-read on each use so edits to brand.json / theme.css show up on the next dev reload.
  const load = () => {
    const brand = JSON.parse(readFileSync(resolve(root, opts.brandFile), 'utf8')) as BrandJson
    const css = readFileSync(resolve(root, opts.themeFile), 'utf8')
    const icon = (path: string, name: string): Icon => {
      const source = readFileSync(resolve(root, path))
      const hash = createHash('sha256').update(source).digest('hex').slice(0, 8)
      const file = `icons/${name}.${hash}.png`
      return { file, url: `${base}${file}`, source }
    }
    const icons = {
      i192: icon(brand.appIcons.icon192, 'icon-192'),
      i512: icon(brand.appIcons.icon512, 'icon-512'),
      apple: icon(brand.appIcons.appleTouch, 'apple-touch-icon'),
    }
    const themeColor = readCssVar(css, brand.themeColorVar)
    const manifest = {
      name: brand.appTitle,
      short_name: brand.productName,
      description: brand.description,
      start_url: base,
      scope: base,
      display: 'standalone',
      theme_color: themeColor,
      background_color: readCssVar(css, brand.backgroundColorVar),
      icons: [
        { src: icons.i192.url, sizes: '192x192', type: 'image/png', purpose: 'any' },
        { src: icons.i512.url, sizes: '512x512', type: 'image/png', purpose: 'any' },
      ],
    }
    return { brand, icons, themeColor, manifest: `${JSON.stringify(manifest, null, 2)}\n` }
  }

  return {
    name: 'tamsquare:brand-meta',

    configResolved(config) {
      root = config.root
      base = config.base.endsWith('/') ? config.base : `${config.base}/`
    },

    transformIndexHtml(html) {
      const { brand, icons, themeColor } = load()
      const tags: HtmlTagDescriptor[] = [
        { tag: 'meta', attrs: { name: 'description', content: brand.description } },
        { tag: 'meta', attrs: { name: 'theme-color', content: themeColor } },
        { tag: 'link', attrs: { rel: 'icon', type: 'image/png', sizes: '192x192', href: icons.i192.url } },
        { tag: 'link', attrs: { rel: 'apple-touch-icon', href: icons.apple.url } },
        { tag: 'link', attrs: { rel: 'manifest', href: `${base}${MANIFEST}` } },
      ].map((t) => ({ ...t, injectTo: 'head' as const }))
      return { html: html.replace(/<title>.*?<\/title>/s, `<title>${escapeHtml(brand.appTitle)}</title>`), tags }
    },

    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        const path = (req.url ?? '').split('?')[0]
        if (!path.startsWith(base)) return next()
        const rel = path.slice(base.length)
        const { icons, manifest } = load()
        if (rel === MANIFEST) {
          res.setHeader('Content-Type', 'application/manifest+json')
          return res.end(manifest)
        }
        const hit = Object.values(icons).find((i) => i.file === rel)
        if (!hit) return next()
        res.setHeader('Content-Type', 'image/png')
        return res.end(hit.source)
      })
    },

    generateBundle() {
      const { icons, manifest } = load()
      for (const i of Object.values(icons)) this.emitFile({ type: 'asset', fileName: i.file, source: i.source })
      this.emitFile({ type: 'asset', fileName: MANIFEST, source: manifest })
    },
  }
}
