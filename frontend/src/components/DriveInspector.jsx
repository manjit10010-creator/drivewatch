import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { getJson } from '../api'
import RiskBadge from './RiskBadge'

// Same thresholds as reports/risk_bands.json. Update here if the bands change.
const SCORE_LINES = [
  { y: 0.2907, label: 'high', color: '#f87171' },
  { y: 0.0473, label: 'medium', color: '#fbbf24' },
]

const SMART_CHARTS = [
  { key: 'smart_197_raw', title: 'Pending sectors (SMART 197)' },
  { key: 'smart_187_raw', title: 'Uncorrectable errors (SMART 187)' },
  { key: 'smart_5_raw', title: 'Reallocated sectors (SMART 5)' },
  { key: 'temp_c', title: 'Temperature (C)' },
]

const dayMonth = (iso) => iso.slice(8, 10) + '/' + iso.slice(5, 7)

function Card({ label, children }) {
  return (
    <div className="rounded-lg border border-slate-800 bg-slate-900 px-4 py-3">
      <div className="text-xs uppercase tracking-wide text-slate-400">{label}</div>
      <div className="mt-1 text-xl font-semibold">{children}</div>
    </div>
  )
}

function Chart({ title, data, dataKey, domain, lines = [] }) {
  return (
    <div className="rounded-lg border border-slate-800 bg-slate-900 p-4">
      <h3 className="mb-3 text-sm font-medium text-slate-300">{title}</h3>
      <ResponsiveContainer width="100%" height={220}>
        <LineChart data={data} margin={{ top: 5, right: 10, bottom: 0, left: 0 }}>
          <CartesianGrid stroke="#1e293b" vertical={false} />
          <XAxis dataKey="date" tickFormatter={dayMonth} stroke="#64748b" fontSize={12} />
          <YAxis domain={domain} stroke="#64748b" fontSize={12} width={60} />
          <Tooltip
            contentStyle={{ background: '#0f172a', border: '1px solid #334155' }}
            labelStyle={{ color: '#94a3b8' }}
          />
          {lines.map((l) => (
            <ReferenceLine
              key={l.label}
              y={l.y}
              stroke={l.color}
              strokeDasharray="4 4"
              label={{ value: l.label, fill: l.color, fontSize: 11, position: 'insideBottomRight' }}
            />
          ))}
          <Line
            type="linear"
            dataKey={dataKey}
            stroke="#38bdf8"
            strokeWidth={2}
            dot={false}
            isAnimationActive={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}

export default function DriveInspector() {
  const { serial } = useParams()
  const [state, setState] = useState({ serial: null, data: null, error: null })

  useEffect(() => {
    let ignore = false
    getJson('/drive/' + encodeURIComponent(serial))
      .then((data) => {
        if (!ignore) setState({ serial, data, error: null })
      })
      .catch((err) => {
        if (!ignore) setState({ serial, data: null, error: err.message })
      })
    return () => {
      ignore = true
    }
  }, [serial])

  const loading = state.serial !== serial
  const { data, error } = state

  return (
    <section>
      <Link to="/" className="text-sm text-sky-400 hover:underline">
        Back to fleet board
      </Link>
      <h2 className="mt-3 mb-5 font-mono text-lg font-medium">{serial}</h2>

      {loading && <p className="text-sm text-slate-400">Loading...</p>}

      {!loading && error && (
        <div className="rounded-lg border border-red-500/40 bg-red-500/10 px-4 py-3 text-sm text-red-200">
          {error}
        </div>
      )}

      {!loading && data && (
        <>
          <p className="mb-4 text-sm text-slate-400">
            {data.model} - latest scores from {data.latest_date}
          </p>

          <div className="mb-6 grid grid-cols-3 gap-4">
            <Card label="Rank that day">{data.latest_rank}</Card>
            <Card label="Risk score">{data.latest_score.toFixed(4)}</Card>
            <Card label="Band">
              <RiskBadge band={data.latest_band} />
            </Card>
          </div>

          <div className="mb-4">
            <Chart
              title="Risk score history"
              data={data.history}
              dataKey="risk_score"
              domain={[0, 1]}
              lines={SCORE_LINES}
            />
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            {SMART_CHARTS.map((c) => (
              <Chart key={c.key} title={c.title} data={data.history} dataKey={c.key} />
            ))}
          </div>

          <p className="mt-4 text-xs text-slate-500">
            SMART values are shown as recorded. A sudden drop in a counter is in the source data.
          </p>
        </>
      )}
    </section>
  )
}
