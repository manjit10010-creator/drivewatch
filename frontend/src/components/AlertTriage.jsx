import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { getJson, postJson } from '../api'

const LABELS = { true_positive: 'Real problem', false_positive: 'False alarm' }
const keyOf = (serial, date) => serial + '|' + date

function AlertRow({ drive, date, answer, onSaved }) {
  const [note, setNote] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState(null)

  async function send(verdict) {
    setSaving(true)
    setError(null)
    try {
      const saved = await postJson('/feedback', {
        serial_number: drive.serial_number,
        alert_date: date,
        verdict,
        note: note.trim() || null,
      })
      onSaved(saved)
      setNote('')
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  const button = (verdict, color) => (
    <button
      type="button"
      disabled={saving}
      onClick={() => send(verdict)}
      className={
        'rounded-md border px-3 py-1.5 text-xs disabled:opacity-50 ' +
        (answer?.verdict === verdict ? color : 'border-slate-700 text-slate-300 hover:bg-slate-800')
      }
    >
      {LABELS[verdict]}
    </button>
  )

  return (
    <tr>
      <td className="px-4 py-3 tabular-nums text-slate-400">{drive.rank}</td>
      <td className="px-4 py-3 font-mono">
        <Link className="text-sky-400 hover:underline" to={'/drive/' + drive.serial_number}>
          {drive.serial_number}
        </Link>
        <div className="font-sans text-xs text-slate-500">{drive.model}</div>
      </td>
      <td className="px-4 py-3 tabular-nums">{drive.risk_score.toFixed(4)}</td>
      <td className="px-4 py-3">
        <input
          className="w-full rounded-md border border-slate-700 bg-slate-900 px-2 py-1.5 text-sm"
          placeholder={answer?.note || 'Optional note'}
          maxLength={500}
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
        {error && <div className="mt-1 text-xs text-red-400">{error}</div>}
      </td>
      <td className="px-4 py-3">
        <div className="flex gap-2">
          {button('true_positive', 'border-red-500 bg-red-500/20 text-red-200')}
          {button('false_positive', 'border-emerald-500 bg-emerald-500/20 text-emerald-200')}
        </div>
      </td>
    </tr>
  )
}

export default function AlertTriage() {
  const [state, setState] = useState({ loading: true, date: null, drives: [], error: null })
  const [answers, setAnswers] = useState({})
  const [hideAnswered, setHideAnswered] = useState(false)

  useEffect(() => {
    let ignore = false
    Promise.all([getJson('/fleet/risk', { top: 50 }), getJson('/feedback', { limit: 500 })])
      .then(([fleet, records]) => {
        if (ignore) return
        const latest = {}
        // Records arrive newest first, so the first one seen for an alert is the current answer.
        for (const r of records) latest[keyOf(r.serial_number, r.alert_date)] ??= r
        setAnswers(latest)
        const drives = fleet.drives.filter((d) => d.risk_band === 'high')
        setState({ loading: false, date: fleet.date, drives, error: null })
      })
      .catch((err) => {
        if (!ignore) setState({ loading: false, date: null, drives: [], error: err.message })
      })
    return () => {
      ignore = true
    }
  }, [])

  const { loading, date, drives, error } = state
  const answered = drives.filter((d) => answers[keyOf(d.serial_number, date)]).length
  const rows = hideAnswered ? drives.filter((d) => !answers[keyOf(d.serial_number, date)]) : drives
  const saved = (r) => setAnswers((a) => ({ ...a, [keyOf(r.serial_number, r.alert_date)]: r }))

  return (
    <section>
      <h2 className="mb-2 text-lg font-medium">Alert triage</h2>
      {loading && <p className="text-sm text-slate-400">Loading...</p>}
      {error && (
        <div className="rounded-lg border border-red-500/40 bg-red-500/10 px-4 py-3 text-sm text-red-200">
          {error}
        </div>
      )}
      {!loading && !error && (
        <>
          <div className="mb-4 flex items-center justify-between text-sm text-slate-400">
            <span>
              High-risk drives in the top 50 on {date}: {answered} of {drives.length} answered
            </span>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={hideAnswered} onChange={(e) => setHideAnswered(e.target.checked)} />
              Hide answered
            </label>
          </div>
          <div className="overflow-hidden rounded-lg border border-slate-800">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-900 text-xs uppercase tracking-wide text-slate-400">
                <tr>
                  <th className="px-4 py-3">Rank</th>
                  <th className="px-4 py-3">Drive</th>
                  <th className="px-4 py-3">Score</th>
                  <th className="px-4 py-3">Note</th>
                  <th className="px-4 py-3">Your answer</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {rows.map((d) => (
                  <AlertRow
                    key={d.serial_number}
                    drive={d}
                    date={date}
                    answer={answers[keyOf(d.serial_number, date)]}
                    onSaved={saved}
                  />
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-4 text-xs text-slate-500">
            Every answer is stored and kept. To correct one, click the other button; the newest answer counts.
          </p>
        </>
      )}
    </section>
  )
}
