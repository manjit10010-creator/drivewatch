import { useEffect, useState } from 'react'
import { Link, Route, Routes } from 'react-router-dom'
import { getJson } from './api'
import FleetBoard from './components/FleetBoard'
import DriveInspector from './components/DriveInspector'

function ApiStatus() {
  const [up, setUp] = useState(null)

  useEffect(() => {
    getJson('/health')
      .then(() => setUp(true))
      .catch(() => setUp(false))
  }, [])

  const dot = up === null ? 'bg-slate-500' : up ? 'bg-emerald-500' : 'bg-red-500'
  const text = up === null ? 'Checking API' : up ? 'API up' : 'API unavailable'

  return (
    <div className="flex items-center gap-2 text-sm text-slate-400">
      <span className={'inline-block h-2.5 w-2.5 rounded-full ' + dot} />
      {text}
    </div>
  )
}

export default function App() {
  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="flex items-center justify-between border-b border-slate-800 px-8 py-5">
        <Link to="/">
          <h1 className="text-2xl font-semibold tracking-tight">DriveWatch</h1>
          <p className="text-sm text-slate-400">Which drives should be replaced first?</p>
        </Link>
        <ApiStatus />
      </header>

      <main className="mx-auto max-w-6xl px-8 py-8">
        <Routes>
          <Route
            path="/"
            element={
              <>
                <h2 className="mb-5 text-lg font-medium">Fleet board</h2>
                <FleetBoard />
              </>
            }
          />
          <Route path="/drive/:serial" element={<DriveInspector />} />
        </Routes>
      </main>
    </div>
  )
}
