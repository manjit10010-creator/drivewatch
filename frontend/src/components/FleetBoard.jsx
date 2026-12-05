import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { getJson } from '../api'
import RiskBadge from './RiskBadge'
import DateInput from './DateInput'

const TOP_OPTIONS = [20, 50, 100, 500, 1000]

const BAR_COLORS = {
  high: 'bg-red-500',
  medium: 'bg-amber-500',
  low: 'bg-emerald-500',
}

function Card({ label, value }) {
  return (
    <div className="rounded-lg border border-slate-800 bg-slate-900 px-4 py-3">
      <div className="text-xs uppercase tracking-wide text-slate-400">{label}</div>
      <div className="mt-1 text-xl font-semibold">{value}</div>
    </div>
  )
}

export default function FleetBoard() {
  // The filters live in the address (?model=...&date=...), so Back restores them.
  const [params, setParams] = useSearchParams()
  const model = params.get('model') || ''
  const date = params.get('date') || ''
  const topParam = Number(params.get('top'))
  const top = TOP_OPTIONS.includes(topParam) ? topParam : 50
  const search = params.get('q') || ''

  // replace: true means changing a filter does not add a Back-button step.
  const setParam = (key, value) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev)
        if (value) next.set(key, value)
        else next.delete(key)
        return next
      },
      { replace: true },
    )
  const setModel = (v) => setParam('model', v)
  const setDate = (v) => setParam('date', v)
  const setTop = (v) => setParam('top', String(v))
  const setSearch = (v) => setParam('q', v)
  const [models, setModels] = useState([])
  const [state, setState] = useState({ loading: true, data: null, error: null })

  // Fill the model dropdown once, from the latest day's top 1000.
  useEffect(() => {
    getJson('/fleet/risk', { top: 1000 })
      .then((d) => setModels([...new Set(d.drives.map((x) => x.model))].sort()))
      .catch(() => {})
  }, [])

  // Reload the board whenever a filter changes.
  useEffect(() => {
    let ignore = false
    setState((s) => ({ ...s, loading: true, error: null }))
    getJson('/fleet/risk', { top, model, date })
      .then((data) => {
        if (!ignore) setState({ loading: false, data, error: null })
      })
      .catch((err) => {
        if (!ignore) setState({ loading: false, data: null, error: err.message })
      })
    return () => {
      ignore = true
    }
  }, [top, model, date])

  const rows = useMemo(() => {
    if (!state.data) return []
    const q = search.trim().toLowerCase()
    return q
      ? state.data.drives.filter((d) => d.serial_number.toLowerCase().includes(q))
      : state.data.drives
  }, [state.data, search])

  const counts = useMemo(() => {
    const c = { high: 0, medium: 0, low: 0 }
    for (const d of rows) c[d.risk_band] = (c[d.risk_band] || 0) + 1
    return c
  }, [rows])

  const inputClass =
    'rounded-md border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500'

  return (
    <section>
      <div className="mb-6 flex flex-wrap items-end gap-4">
        <label className="flex flex-col gap-1 text-xs text-slate-400">
          Drive model
          <select className={inputClass} value={model} onChange={(e) => setModel(e.target.value)}>
            <option value="">All models</option>
            {models.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>
        </label>

        <label className="flex flex-col gap-1 text-xs text-slate-400">
          Date
          <div className="flex gap-2">
            <DateInput value={date} onChange={setDate} className={inputClass} />
            {date && (
              <button
                className="rounded-md border border-slate-700 px-3 text-sm text-slate-300 hover:bg-slate-800"
                onClick={() => setDate('')}
              >
                Latest
              </button>
            )}
          </div>
        </label>

        <label className="flex flex-col gap-1 text-xs text-slate-400">
          Show top
          <select className={inputClass} value={top} onChange={(e) => setTop(Number(e.target.value))}>
            {TOP_OPTIONS.map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </select>
        </label>

        <label className="flex flex-col gap-1 text-xs text-slate-400">
          Find a serial number
          <input
            className={inputClass}
            placeholder="e.g. ZHZ42"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </label>
      </div>

      {state.error && (
        <div className="mb-6 rounded-lg border border-red-500/40 bg-red-500/10 px-4 py-3 text-sm text-red-200">
          {state.error}
        </div>
      )}

      {state.data && (
        <div className="mb-6 grid grid-cols-2 gap-4 sm:grid-cols-4">
          <Card label="Scores for" value={state.data.date} />
          <Card label="Drives shown" value={rows.length} />
          <Card label="High risk" value={counts.high} />
          <Card label="Medium risk" value={counts.medium} />
        </div>
      )}

      <div className={'overflow-hidden rounded-lg border border-slate-800 ' + (state.loading ? 'opacity-60' : '')}>
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-900 text-xs uppercase tracking-wide text-slate-400">
            <tr>
              <th className="px-4 py-3">Rank</th>
              <th className="px-4 py-3">Serial number</th>
              <th className="px-4 py-3">Model</th>
              <th className="px-4 py-3">Risk score</th>
              <th className="px-4 py-3">Band</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800">
            {rows.map((d) => (
              <tr key={d.serial_number} className="hover:bg-slate-900/60">
                <td className="px-4 py-2.5 tabular-nums text-slate-400">{d.rank}</td>
                <td className="px-4 py-2.5 font-mono">
                  <Link
                    className="text-sky-400 hover:underline"
                    to={'/drive/' + encodeURIComponent(d.serial_number)}
                    state={{ from: params.toString() }}
                  >
                    {d.serial_number}
                  </Link>
                  {d.readings_missing && (
                    <span className="ml-2 rounded border border-amber-500/40 bg-amber-500/10 px-1.5 py-0.5 font-sans text-xs text-amber-300">
                      readings missing
                    </span>
                  )}
                </td>
                <td className="px-4 py-2.5 text-slate-300">{d.model}</td>
                <td className="px-4 py-2.5">
                  <div className="flex items-center gap-3">
                    <div className="h-1.5 w-28 overflow-hidden rounded-full bg-slate-800">
                      <div
                        className={'h-full ' + (BAR_COLORS[d.risk_band] || 'bg-slate-500')}
                        style={{ width: Math.min(100, d.risk_score * 100) + '%' }}
                      />
                    </div>
                    <span className="tabular-nums text-slate-300">{d.risk_score.toFixed(4)}</span>
                  </div>
                </td>
                <td className="px-4 py-2.5">
                  <RiskBadge band={d.risk_band} />
                </td>
              </tr>
            ))}
            {!state.loading && !state.error && rows.length === 0 && (
              <tr>
                <td colSpan="5" className="px-4 py-8 text-center text-slate-400">
                  No drives match.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <p className="mt-4 text-xs text-slate-500">
        Act on the ranking, not on the raw number: the model was trained on 3% of healthy rows, so scores
        are inflated and are not real probabilities. The band comes from validation false-alarm levels.
      </p>
    </section>
  )
}
