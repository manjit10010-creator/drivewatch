import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { getJson } from '../api'

const DAY_MS = 86400000
const COLOURS = { high: 'text-red-400', medium: 'text-amber-400', low: 'text-emerald-400' }

const toNumber = (iso) => Date.parse(iso + 'T00:00:00Z') / DAY_MS
const toIso = (n) => new Date(n * DAY_MS).toISOString().slice(0, 10)
const dmy = (iso) => iso.split('-').reverse().join('/')

export default function TimeMachine() {
  const [params, setParams] = useSearchParams()
  const date = params.get('date') || ''
  const top = params.get('top') || '20'
  const [data, setData] = useState(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    let current = true // ignore answers that arrive after the date has moved on
    getJson(`/timemachine?top=${top}` + (date ? `&date=${date}` : ''))
      .then((body) => {
        if (!current) return
        setData(body)
        setFailed(false)
      })
      .catch(() => current && setFailed(true))
    return () => {
      current = false
    }
  }, [date, top])

  if (failed) {
    return <p className="text-red-400">Could not load this day. Is the API running and the history built?</p>
  }
  if (!data) return <p className="text-slate-400">Loading</p>

  const first = toNumber(data.first_date)
  const last = toNumber(data.last_date)
  const now = date ? toNumber(date) : last
  const go = (n, size = top) =>
    setParams({ date: toIso(Math.min(last, Math.max(first, n))), top: size }, { replace: true })
  const button = 'rounded border border-slate-700 px-3 py-1 text-sm hover:bg-slate-800'

  return (
    <div className="space-y-6">
      <div className="rounded-lg border border-slate-800 bg-slate-900 p-4">
        <div className="flex flex-wrap items-center gap-3">
          <button className={button} onClick={() => go(now - 7)}>-7 days</button>
          <button className={button} onClick={() => go(now - 1)}>-1</button>
          <span className="text-xl font-semibold">{dmy(toIso(now))}</span>
          <button className={button} onClick={() => go(now + 1)}>+1</button>
          <button className={button} onClick={() => go(now + 7)}>+7 days</button>
          <label className="ml-auto text-sm text-slate-400">
            List size{' '}
            <select
              className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100"
              value={top}
              onChange={(e) => go(now, e.target.value)}
            >
              <option value="20">20</option>
              <option value="50">50</option>
              <option value="100">100</option>
            </select>
          </label>
        </div>
        <input
          type="range"
          className="mt-4 w-full"
          min={first}
          max={last}
          value={now}
          onChange={(e) => go(Number(e.target.value))}
        />
        <p className="flex justify-between text-xs text-slate-500">
          <span>{dmy(data.first_date)}</span>
          <span>{dmy(data.last_date)}</span>
        </p>
      </div>

      <p className="text-lg">
        Of the {data.drives.length} riskiest drives on {dmy(data.date)},{' '}
        <strong className="text-red-400">{data.caught} failed</strong> within {data.horizon_days} days.
      </p>
      <p className="text-sm text-slate-400">
        {data.failures_in_window} of {data.drives_scored.toLocaleString('en-GB')} scored drives failed in that
        window. A random list of the same size would hold about {data.expected_by_chance} of them.
      </p>

      <table className="w-full text-left text-sm">
        <thead className="text-slate-400">
          <tr>
            <th className="py-2">Rank</th>
            <th>Serial number</th>
            <th>Model</th>
            <th>Score then</th>
            <th>What happened</th>
          </tr>
        </thead>
        <tbody>
          {data.drives.map((d) => (
            <tr key={d.serial_number} className="border-t border-slate-800">
              <td className="py-2">{d.rank}</td>
              <td className="font-mono">{d.serial_number}</td>
              <td>{d.model}</td>
              <td className={COLOURS[d.risk_band]}>{d.risk_score.toFixed(4)}</td>
              <td className={d.failed_on ? 'text-red-400' : 'text-slate-500'}>
                {d.failed_on
                  ? `Failed ${dmy(d.failed_on)} (${d.days_to_failure} days later)`
                  : `No failure in ${data.horizon_days} days`}
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <p className="text-xs text-slate-500">
        These dates were not used for training, but they were used to choose the model, so results are slightly
        optimistic. &quot;No failure&quot; does not mean healthy: a drive can fail later or be removed first.
      </p>
    </div>
  )
}
