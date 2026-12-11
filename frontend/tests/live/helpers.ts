import { type Page, expect } from '@playwright/test'
import fs from 'node:fs'
import path from 'node:path'

export const SHOTS = process.env.WT_SHOTS ?? 'test-results-live/shots'
export const STATE = path.join(SHOTS, 'state.json')

export function readState(): Record<string, string> {
  try { return JSON.parse(fs.readFileSync(STATE, 'utf-8')) } catch { return {} }
}
export function writeState(patch: Record<string, string>): void {
  fs.mkdirSync(SHOTS, { recursive: true })
  fs.writeFileSync(STATE, JSON.stringify({ ...readState(), ...patch }, null, 2))
}
export async function shot(page: Page, name: string): Promise<void> {
  fs.mkdirSync(SHOTS, { recursive: true })
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: true })
}
export async function signIn(page: Page): Promise<void> {
  await page.goto('/login')
  await page.getByLabel('Email').fill(process.env.WT_EMAIL ?? '')
  await page.getByLabel('Password').fill(process.env.WT_PASSWORD ?? '')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page).not.toHaveURL(/\/login/)
}
