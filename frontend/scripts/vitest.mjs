#!/usr/bin/env node
// Runs Vitest from the real-cased project folder. Editors on Windows (VS Code) can
// start shells in `c:\…` with a lowercase drive letter; Node then loads `vitest`
// twice (file:///c:/ and file:///C:/) and every suite fails with "Vitest failed to
// find the current suite". Upper-casing the drive letter makes both paths agree.
import { spawnSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'

const upperDrive = (p) => p.replace(/^[a-z]:/, (d) => d.toUpperCase())
const root = upperDrive(fileURLToPath(new URL('..', import.meta.url)))
const bin = upperDrive(fileURLToPath(new URL('../node_modules/vitest/vitest.mjs', import.meta.url)))
const r = spawnSync(process.execPath, [bin, ...process.argv.slice(2)], { cwd: root, stdio: 'inherit' })
process.exit(r.status ?? 1)
