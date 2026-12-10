/// <reference types="vitest/config" />
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { brandMeta } from './vite/brand-meta.ts'

// The dev server proxies /api to Django so the app stays same-origin
// (cookies + CSRF, no CORS) as in production (security.md §4.4).
export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
    // Title, theme-color, icons and web manifest from src/theme (single theme source).
    brandMeta({ brandFile: 'src/theme/brand.json', themeFile: 'src/theme/theme.css' }),
  ],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8000', changeOrigin: false },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./tests/setup.ts'],
    include: ['tests/unit/**/*.test.{ts,tsx}', 'src/**/*.test.{ts,tsx}'],
  },
})
