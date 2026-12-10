// Phase 0 shell. Routing, providers and features arrive in Phase 3
// (file_structure.md §3).
export default function App() {
  return (
    <main className="mx-auto flex min-h-screen max-w-2xl flex-col justify-center gap-3 p-8">
      <h1 className="text-3xl font-semibold tracking-tight">TamSquare</h1>
      <p className="text-slate-600">
        Traceable TAM, SAM and SOM estimates. Every number links to its source.
      </p>
      <p className="text-sm text-slate-500">Project skeleton (Phase 0). The web app is built in Phase 3.</p>
    </main>
  )
}
