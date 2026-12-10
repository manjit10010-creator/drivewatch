import { useEffect, useState } from 'react'
import { Link, useLocation, useParams } from 'react-router-dom'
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
import WhyThisScore from './WhyThisScore'
import WhatIf from './WhatIf'

// Same thresholds as reports/risk_bands_v2.json (model version 2). Update here if the bands change.
const SCORE_LINES = [
  { y: 0.3464, label: 'high', color: '#f87171' },
  { y: 0.0632, label: 'medium', color: '#fbbf24' },
]

const SOURCE_NOTE =
  'Measured by the drive itself, recorded once a day by Backblaze, shown here unchanged.'
const ABOVE_ZERO =
  'Above 0 is a reason to investigate (Backblaze rule of thumb), not proof of failure. A rising trend is more worrying than one value.'

// watch(value) decides whether the latest value is highlighted.
const SMART_CHARTS = [
  {
    key: 'smart_197_raw',
    title: 'Pending sectors (SMART 197)',
    meaning: 'Unstable sectors waiting to be retested or replaced. This number can fall again.',
    limit: ABOVE_ZERO,
    watch: (v) => v > 0,
  },
  {
    key: 'smart_187_raw',
    title: 'Uncorrectable errors (SMART 187)',
    meaning: 'Read errors that the drive could not repair with error correction.',
    limit: ABOVE_ZERO,
    watch: (v) => v > 0,
  },
  {
    key: 'smart_5_raw',
    title: 'Reallocated sectors (SMART 5)',
    meaning: 'Bad areas of the disk that were replaced with spare ones.',
    limit: ABOVE_ZERO,
    watch: (v) => v > 0,
  },
  {
    key: 'temp_c',
    title: 'Temperature (C)',
    meaning: 'The temperature reported by the drive.',
    limit:
      'Guide only: about 5 to 55 C. Makers rate surrounding air or case temperature, and the limit differs by model.',
    watch: (v) => v < 5 || v > 55,
  },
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

function Chart({ title, data, dataKey, domain, lines = [], info }) {
  const [open, setOpen] = useState(false)
  const latest = data.length ? data[data.length - 1][dataKey] : null
  const flagged = info && latest != null && info.watch(latest)
  return (
    <div className="rounded-lg border border-slate-800 bg-slate-900 p-4">
      <div className="mb-3 flex items-center justify-between gap-3">
        <h3 className="text-sm font-medium text-slate-300">{title}</h3>
        {info && (
          <button
            type="button"
            aria-label={'About ' + title}
            aria-expanded={open}
            onClick={() => setOpen(!open)}
            className="h-6 w-6 shrink-0 rounded-full border border-slate-600 text-xs text-slate-300 hover:bg-slate-800"
          >
            i
          </button>
        )}
      </div>
      {info && (
        <p className={'mb-3 text-xs ' + (flagged ? 'text-amber-300' : 'text-slate-400')}>
          Latest: {latest ?? 'no reading'}
          {flagged ? ' - worth a look' : ''}
        </p>
      )}
      {info && open && (
        <div className="mb-3 space-y-1 rounded-md bg-slate-800 p-3 text-xs text-slate-300">
          <p>{info.meaning}</p>
          <p>{info.limit}</p>
          <p className="text-slate-400">{SOURCE_NOTE}</p>
        </div>
      )}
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
  const from = useLocation().state?.from
  const backTo = from ? '/?' + from : '/'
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
      <Link to={backTo} className="text-sm text-sky-400 hover:underline">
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

          {data.readings_missing && (
            <div className="mb-6 rounded-lg border border-amber-500/40 bg-amber-500/10 px-4 py-3 text-sm text-amber-200">
              Readings missing: this drive reported no temperature or power-on hours on {data.latest_date}. Error
              counters shown as 0 for that day are not real readings. Check the drive itself before relying on the score.
            </div>
          )}

          <WhyThisScore key={serial} serial={serial} />

          <WhatIf key={'whatif-' + serial} serial={serial} />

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
              <Chart key={c.key} title={c.title} data={data.history} dataKey={c.key} info={c} />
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
