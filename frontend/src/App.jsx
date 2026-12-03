import { useEffect, useState } from 'react'

export default function App() {
  const [state, setState] = useState({ loading: true })

  useEffect(() => {
    fetch('/api/health')
      .then(async (res) => {
        const body = await res.json().catch(() => null)
        setState({ loading: false, status: res.status, ok: res.ok, body })
      })
      .catch((err) => setState({ loading: false, error: String(err) }))
  }, [])

  let badge = 'bg-slate-600'
  let label = 'Checking...'
  if (!state.loading) {
    if (state.error) {
      badge = 'bg-red-600'
      label = 'API not reachable'
    } else if (state.ok) {
      badge = 'bg-emerald-600'
      label = 'API is up'
    } else {
      badge = 'bg-amber-600'
      label = 'API answered with an error (HTTP ' + state.status + ')'
    }
  }

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 px-8 py-5">
        <h1 className="text-2xl font-semibold tracking-tight">DriveWatch</h1>
        <p className="text-sm text-slate-400">Which drives should be replaced first?</p>
      </header>

      <main className="mx-auto max-w-3xl px-8 py-10">
        <h2 className="mb-4 text-lg font-medium">Connection check</h2>
        <span className={'inline-block rounded-full px-3 py-1 text-sm font-medium ' + badge}>
          {label}
        </span>

        <pre className="mt-6 overflow-auto rounded-lg border border-slate-800 bg-slate-900 p-4 text-sm text-slate-300">
          {state.loading
            ? 'Waiting for /api/health ...'
            : state.error
              ? state.error
              : JSON.stringify(state.body, null, 2)}
        </pre>
      </main>
    </div>
  )
}