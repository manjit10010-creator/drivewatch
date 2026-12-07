import { useEffect, useState } from 'react'
import { getJson } from '../api'

function dmy(iso) {
  const [y, m, d] = iso.split('-')
  return `${d}/${m}/${y}`
}

// run_at is stored in UTC without a time zone mark; add one so the browser shows local time.
function localTime(iso) {
  const utc = /Z$|[+-]\d\d:\d\d$/.test(iso) ? iso : iso + 'Z'
  return new Date(utc).toLocaleString('en-GB')
}

export default function PipelineRuns() {
  const [data, setData] = useState(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    getJson('/pipeline/runs?limit=10')
      .then(setData)
      .catch(() => setFailed(true))
  }, [])

  return (
    <section>
      <h3 className="mb-3 font-medium">Recent daily runs</h3>
      {failed && (
        <p className="text-sm text-slate-400">
          No run log yet. It is written by the daily run (src/pipeline/daily.py).
        </p>
      )}
      {!failed && !data && <p className="text-sm text-slate-400">Loading</p>}
      {data && data.runs.length === 0 && <p className="text-sm text-slate-400">The run log is empty.</p>}
      {data && data.runs.length > 0 && (
        <div className="overflow-x-auto rounded-lg border border-slate-800">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-900 text-slate-400">
              <tr>
                <th className="px-3 py-2 font-medium">Day processed</th>
                <th className="px-3 py-2 font-medium">Status</th>
                <th className="px-3 py-2 text-right font-medium">Drives scored</th>
                <th className="px-3 py-2 text-right font-medium">High</th>
                <th className="px-3 py-2 text-right font-medium">Seconds</th>
                <th className="px-3 py-2 font-medium">Run at</th>
                <th className="px-3 py-2 font-medium">Note</th>
              </tr>
            </thead>
            <tbody>
              {data.runs.map((run) => {
                const bad = run.status !== 'ok'
                return (
                  <tr
                    key={run.run_at + run.date}
                    className={'border-t border-slate-800 ' + (bad ? 'bg-red-950/40 text-red-300' : 'text-slate-300')}
                  >
                    <td className="px-3 py-2">{dmy(run.date)}</td>
                    <td className="px-3 py-2">{run.status}</td>
                    <td className="px-3 py-2 text-right">{run.drives_scored.toLocaleString('en-GB')}</td>
                    <td className="px-3 py-2 text-right">{run.high.toLocaleString('en-GB')}</td>
                    <td className="px-3 py-2 text-right">{run.seconds}</td>
                    <td className="px-3 py-2">{localTime(run.run_at)}</td>
                    <td className="px-3 py-2">{run.message}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}