import { useEffect, useState } from 'react'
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

function dmy(iso) {
  const [y, m, d] = iso.split('-')
  return `${d}/${m}/${y}`
}

function short(iso) {
  return `${iso.slice(8, 10)}/${iso.slice(5, 7)}`
}

function Signal({ title, value, note, streak, persist }) {
  const border = streak >= persist ? 'border-red-700' : streak > 0 ? 'border-amber-700' : 'border-slate-800'
  const text = streak >= persist ? 'text-red-400' : streak > 0 ? 'text-amber-400' : 'text-emerald-400'
  return (
    <div className={'rounded-lg border bg-slate-900 p-4 ' + border}>
      <p className="text-sm text-slate-400">{title}</p>
      <p className={'mt-1 text-2xl font-semibold ' + text}>{value}</p>
      <p className="mt-1 text-xs text-slate-500">{note}</p>
      <p className="mt-2 text-xs text-slate-400">
        {streak > 0
          ? `Past its limit ${streak} of ${persist} days in a row`
          : 'Within its limit today'}
      </p>
    </div>
  )
}

function Trend({ title, label, data, field, domain, limits }) {
  return (
    <div className="rounded-lg border border-slate-800 bg-slate-900 p-4">
      <p className="mb-2 text-sm text-slate-400">{title}</p>
      <div className="h-48">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 5, right: 10, bottom: 0, left: 0 }}>
            <CartesianGrid stroke="#1e293b" />
            <XAxis dataKey="date" tickFormatter={short} stroke="#64748b" fontSize={11} minTickGap={30} />
            <YAxis stroke="#64748b" fontSize={11} domain={domain} width={40} />
            <Tooltip
              labelFormatter={dmy}
              formatter={(v) => (v === null ? 'n/a' : Number(v).toFixed(3))}
              contentStyle={{ background: '#0f172a', border: '1px solid #1e293b' }}
            />
            {limits.map((y) => (
              <ReferenceLine key={y} y={y} stroke="#f87171" strokeDasharray="4 4" ifOverflow="extendDomain" />
            ))}
            <Line
              type="monotone"
              dataKey={field}
              name={label}
              stroke="#38bdf8"
              strokeWidth={2}
              dot={false}
              isAnimationActive={false}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <p className="mt-1 text-xs text-slate-500">Dashed red lines are the limits.</p>
    </div>
  )
}

export default function DriftPanel() {
  const [data, setData] = useState(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    getJson('/pipeline/drift')
      .then(setData)
      .catch(() => setFailed(true))
  }, [])

  if (failed) {
    return (
      <section>
        <h3 className="mb-3 font-medium">Drift and the retrain rule</h3>
        <p className="text-sm text-slate-400">
          No drift results yet. They are written by the daily run (src/pipeline/daily.py).
        </p>
      </section>
    )
  }
  if (!data) return <p className="text-slate-400">Loading</p>

  const { latest, limits, top_features: top, series } = data

  return (
    <section className="space-y-4">
      <h3 className="font-medium">Drift and the retrain rule on {dmy(latest.date)}</h3>

      {latest.recommendation ? (
        <div className="rounded-lg border border-red-700 bg-red-950/40 p-4 text-sm text-red-300">
          {latest.recommendation}. Nothing retrains by itself; this is a prompt to look at the model.
        </div>
      ) : (
        <div className="rounded-lg border border-slate-800 bg-slate-900 p-4 text-sm text-slate-300">
          No retrain recommendation. A signal has to stay past its limit {limits.persist} scored days in a row to
          trigger one, and even then nothing retrains by itself.
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-3">
        <Signal
          title="Input drift"
          value={`${latest.features_over} features over`}
          note={`Limit: ${limits.min_features} or more features above PSI ${limits.psi}`}
          streak={latest.input_streak}
          persist={limits.persist}
        />
        <Signal
          title="High-band share"
          value={`${latest.share_ratio.toFixed(2)}x validation`}
          note={`${(100 * latest.high_share).toFixed(2)}% of drives are high. Allowed: ${limits.share_low}x to ${limits.share_high}x`}
          streak={latest.share_streak}
          persist={limits.persist}
        />
        <Signal
          title="Recall of the high band"
          value={latest.recall === null ? 'Not enough data' : latest.recall.toFixed(3)}
          note={`Limit: below ${limits.min_recall}. Measured on ${latest.positives.toLocaleString('en-GB')} failing drive-days scored 59 to 30 days ago`}
          streak={latest.perf_streak}
          persist={limits.persist}
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Trend
          title="High-band share, as a multiple of the validation share"
          label="Share ratio"
          data={series}
          field="share_ratio"
          domain={[0, 'auto']}
          limits={[limits.share_low, limits.share_high]}
        />
        <Trend
          title="Recall of the high band (blank until 60 days are scored)"
          label="Recall"
          data={series}
          field="recall"
          domain={[0, 1]}
          limits={[limits.min_recall]}
        />
      </div>

      <div>
        <p className="mb-2 text-sm text-slate-400">Most drifted features on {dmy(latest.date)} (PSI)</p>
        <ul className="space-y-1 text-sm">
          {top.map((f) => (
            <li key={f.feature} className="flex justify-between rounded border border-slate-800 bg-slate-900 px-3 py-2">
              <span className={f.ignored ? 'text-slate-500' : 'text-slate-300'}>
                {f.feature}
                {f.ignored && <span className="ml-2 text-xs">(ignored by the rule)</span>}
              </span>
              <span className={f.ignored ? 'text-slate-500' : f.psi > limits.psi ? 'text-red-400' : 'text-slate-400'}>
                {f.psi.toFixed(3)}
              </span>
            </li>
          ))}
        </ul>
        <p className="mt-2 text-xs text-slate-500">
          PSI compares today with January to March 2026. Under 0.1 is stable, over {limits.psi} is a large shift.
          smart_9_raw is ignored by the rule (it grows as drives age) and the temperature features count as one.
        </p>
      </div>
    </section>
  )
}