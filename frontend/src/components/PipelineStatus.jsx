import { useEffect, useState } from 'react'
import { getJson } from '../api'
import PipelineRuns from './PipelineRuns'
import DriftPanel from './DriftPanel'

const BANDS = [
  { key: 'high', label: 'High', colour: 'text-red-400' },
  { key: 'medium', label: 'Medium', colour: 'text-amber-400' },
  { key: 'low', label: 'Low', colour: 'text-emerald-400' },
]

function dmy(iso) {
  const [y, m, d] = iso.split('-')
  return `${d}/${m}/${y}`
}

function daysBeforeToday(iso) {
  const [y, m, d] = iso.split('-').map(Number)
  const now = new Date()
  const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate())
  return Math.round((today - Date.UTC(y, m - 1, d)) / 86400000)
}

function Card({ title, value, note, colour = 'text-slate-100' }) {
  return (
    <div className="rounded-lg border border-slate-800 bg-slate-900 p-4">
      <p className="text-sm text-slate-400">{title}</p>
      <p className={'mt-1 text-2xl font-semibold ' + colour}>{value}</p>
      {note && <p className="mt-1 text-xs text-slate-500">{note}</p>}
    </div>
  )
}

function Check({ ok, good, bad, unknown }) {
  const dot = ok === null ? 'bg-slate-500' : ok ? 'bg-emerald-500' : 'bg-amber-500'
  return (
    <li className="flex items-center gap-3">
      <span className={'inline-block h-2.5 w-2.5 shrink-0 rounded-full ' + dot} />
      {ok === null ? unknown : ok ? good : bad}
    </li>
  )
}

export default function PipelineStatus() {
  const [status, setStatus] = useState(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    getJson('/pipeline/status')
      .then(setStatus)
      .catch(() => setFailed(true))
  }, [])

  if (failed) return <p className="text-red-400">Could not load the pipeline status. Is the API running?</p>
  if (!status) return <p className="text-slate-400">Loading</p>

  const updated = status.warehouse_updated
    ? new Date(status.warehouse_updated).toLocaleString('en-GB')
    : 'unknown'

  return (
    <div className="space-y-8">
      <div className="grid gap-4 sm:grid-cols-3">
        <Card
          title="Latest scored day"
          value={dmy(status.data_date)}
          note={`${daysBeforeToday(status.data_date)} days before today`}
        />
        <Card
          title="Model behind these scores"
          value={`Version ${status.score_model_version}`}
          note={
            status.loaded_model_version === null
              ? 'The API has no model loaded'
              : `API has version ${status.loaded_model_version} loaded`
          }
        />
        <Card title="Warehouse file last changed" value={updated} />
      </div>

      <section>
        <h3 className="mb-3 font-medium">Drives by risk band on {dmy(status.data_date)}</h3>
        <div className="grid gap-4 sm:grid-cols-3">
          {BANDS.map((band) => (
            <Card
              key={band.key}
              title={band.label}
              colour={band.colour}
              value={status.bands[band.key].toLocaleString('en-GB')}
              note={`${((100 * status.bands[band.key]) / status.drives_scored).toFixed(1)}% of ${status.drives_scored.toLocaleString('en-GB')} drives`}
            />
          ))}
        </div>
      </section>

      <section>
        <h3 className="mb-3 font-medium">Checks</h3>
        <ul className="space-y-2 text-sm text-slate-300">
          <Check
            ok={status.features_date === null ? null : !status.scores_behind_features}
            good="Scores cover the newest features"
            bad={`Features run to ${status.features_date && dmy(status.features_date)}, newer than the scores: re-run fleet scoring`}
            unknown="No stored features to compare with"
          />
          <Check
            ok={status.model_matches}
            good="The loaded model is the one that made the scores"
            bad="The loaded model differs from the one that made the scores"
            unknown="No model loaded, so versions cannot be compared"
          />
        </ul>
      </section>

      <PipelineRuns />
      <DriftPanel />

      <p className="text-xs text-slate-500">
        Scored history: {status.scored_days} days from {dmy(status.first_date)},{' '}
        {status.score_rows.toLocaleString('en-GB')} rows.
      </p>
    </div>
  )
}
