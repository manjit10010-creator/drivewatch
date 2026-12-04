import { useEffect, useState } from 'react'
import { Link, Route, Routes } from 'react-router-dom'
import { getJson } from './api'
import FleetBoard from './components/FleetBoard'
import DriveInspector from './components/DriveInspector'
import AlertTriage from './components/AlertTriage'
import PipelineStatus from './components/PipelineStatus'
import TimeMachine from './components/TimeMachine'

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
        <nav className="ml-auto mr-8 flex gap-6 text-sm text-slate-300">
          <Link className="hover:text-white" to="/">
            Fleet board
          </Link>
          <Link className="hover:text-white" to="/alerts">
            Alerts
          </Link>
          <Link className="hover:text-white" to="/status">
            Pipeline status
          </Link>
          <Link className="hover:text-white" to="/time-machine">
            Time machine
          </Link>
        </nav>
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
          <Route path="/alerts" element={<AlertTriage />} />
          <Route
            path="/status"
            element={
              <>
                <h2 className="mb-5 text-lg font-medium">Pipeline status</h2>
                <PipelineStatus />
              </>
            }
          />
          <Route
            path="/time-machine"
            element={
              <>
                <h2 className="mb-5 text-lg font-medium">Time machine</h2>
                <TimeMachine />
              </>
            }
          />
        </Routes>
      </main>
    </div>
  )
}
