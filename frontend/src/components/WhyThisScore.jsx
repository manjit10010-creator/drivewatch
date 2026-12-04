import { useEffect, useState } from 'react'
import { getJson } from '../api'
import { describe } from '../featureNames'

const show = (v) => (v === null ? 'not reported' : Math.round(v * 100) / 100)

export default function WhyThisScore({ serial }) {
  const [state, setState] = useState({ data: null, error: null })

  useEffect(() => {
    let ignore = false
    getJson('/drive/' + encodeURIComponent(serial) + '/explain')
      .then((data) => {
        if (!ignore) setState({ data, error: null })
      })
      .catch((err) => {
        if (!ignore) setState({ data: null, error: err.message })
      })
    return () => {
      ignore = true
    }
  }, [serial])

  const { data, error } = state
  const biggest = data ? Math.max(...data.top_features.map((t) => Math.abs(t.contribution))) : 0

  return (
    <div className="mb-4 rounded-lg border border-slate-800 bg-slate-900 p-4">
      <h3 className="mb-3 text-sm font-medium text-slate-300">Why this score</h3>
      {error && <p className="text-sm text-red-300">{error}</p>}
      {!data && !error && <p className="text-sm text-slate-400">Loading...</p>}
      {data && (
        <>
          <ul className="space-y-3">
            {data.top_features.map((t) => (
              <li key={t.feature}>
                <div className="flex justify-between gap-4 text-sm">
                  <span title={t.feature}>{describe(t.feature)}</span>
                  <span className="shrink-0 tabular-nums text-slate-400">{show(t.value)}</span>
                </div>
                <div className="mt-1 flex items-center gap-3">
                  <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-slate-800">
                    <div
                      className={'h-full ' + (t.contribution > 0 ? 'bg-red-500' : 'bg-emerald-500')}
                      style={{ width: (Math.abs(t.contribution) / biggest) * 100 + '%' }}
                    />
                  </div>
                  <span className="w-28 shrink-0 text-xs text-slate-400">
                    {t.contribution > 0 ? 'raises risk' : 'lowers risk'}
                  </span>
                </div>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-xs text-slate-500">
            The five features that moved the model most on {data.date}. This is how the model decided, not
            proof of what is wrong with the drive.
          </p>
        </>
      )}
    </div>
  )
}
