import { useEffect, useState } from 'react'
import { getJson, postJson } from '../api'
import { describe } from '../featureNames'
import RiskBadge from './RiskBadge'

const SMART_ORDER = ['197', '187', '5', '198', '188', '199', '9', '12', '193']
const OTHER_GROUP = 'Temperature and reporting'

// Puts all features of one SMART attribute together, because they describe the same thing.
function groupFeatures(names) {
  const groups = new Map()
  for (const id of SMART_ORDER) groups.set('SMART ' + id, [])
  groups.set(OTHER_GROUP, [])
  for (const name of names) {
    const id = name.startsWith('miss_') ? null : name.match(/smart_(\d+)/)?.[1]
    const key = id ? 'SMART ' + id : OTHER_GROUP
    if (!groups.has(key)) groups.set(key, [])
    groups.get(key).push(name)
  }
  return [...groups].filter(([, list]) => list.length > 0)
}

const toText = (v) => (v === null ? '' : String(v))

export default function WhatIf({ serial }) {
  const [open, setOpen] = useState(false)
  const [stored, setStored] = useState(null)
  const [values, setValues] = useState({})
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  useEffect(() => {
    let ignore = false
    getJson('/drive/' + encodeURIComponent(serial) + '/explain')
      .then((data) => {
        if (ignore) return
        setStored(data)
        setValues(Object.fromEntries(Object.entries(data.features).map(([k, v]) => [k, toText(v)])))
      })
      .catch((err) => {
        if (!ignore) setError(err.message)
      })
    return () => {
      ignore = true
    }
  }, [serial])

  const isChanged = (name) => values[name] !== toText(stored.features[name])
  const changed = stored ? Object.keys(stored.features).filter(isChanged).length : 0

  function edit(name, text) {
    setValues((v) => ({ ...v, [name]: text }))
    setResult(null) // an old result must not sit next to new inputs
    setError(null)
  }

  function reset() {
    setValues(Object.fromEntries(Object.entries(stored.features).map(([k, v]) => [k, toText(v)])))
    setResult(null)
    setError(null)
  }

  async function score() {
    setBusy(true)
    setError(null)
    const body = { serial_number: serial }
    for (const [name, text] of Object.entries(values)) body[name] = text === '' ? null : Number(text)
    try {
      setResult(await postJson('/whatif', body))
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const button = 'rounded-md border border-slate-700 px-3 py-1.5 text-sm text-slate-200 hover:bg-slate-800 disabled:opacity-50'

  return (
    <div className="mb-4 rounded-lg border border-slate-800 bg-slate-900 p-4">
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-sm font-medium text-slate-300">What if</h3>
        <button type="button" className={button} aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? 'Close' : 'Try other values'}
        </button>
      </div>

      {open && !stored && !error && <p className="mt-3 text-sm text-slate-400">Loading...</p>}
      {open && error && <p className="mt-3 text-sm text-red-300">{error}</p>}

      {open && stored && (
        <>
          <p className="mt-3 text-xs text-slate-400">
            Starts from the values stored for {stored.date}. Each box is separate: changing a current value does not
            update its change or day counts. Leave a box empty for "not reported". Nothing is saved.
          </p>

          <div className="mt-3 grid gap-4 md:grid-cols-2">
            {groupFeatures(Object.keys(stored.features)).map(([group, names]) => (
              <fieldset key={group} className="rounded-md border border-slate-800 p-3">
                <legend className="px-1 text-xs uppercase tracking-wide text-slate-400">{group}</legend>
                {names.map((name) => (
                  <label key={name} className="mb-2 flex items-center justify-between gap-3 text-xs text-slate-300">
                    <span title={name}>{describe(name)}</span>
                    <input
                      type="number"
                      step="any"
                      value={values[name] ?? ''}
                      onChange={(e) => edit(name, e.target.value)}
                      className={
                        'w-32 shrink-0 rounded-md border bg-slate-950 px-2 py-1 tabular-nums ' +
                        (isChanged(name) ? 'border-sky-500' : 'border-slate-700')
                      }
                    />
                  </label>
                ))}
              </fieldset>
            ))}
          </div>

          <div className="mt-3 flex items-center gap-3">
            <button type="button" className={button} disabled={busy || changed === 0} onClick={score}>
              {busy ? 'Scoring...' : 'Score these values'}
            </button>
            <button type="button" className={button} disabled={busy || changed === 0} onClick={reset}>
              Reset
            </button>
            <span className="text-xs text-slate-400">{changed} changed</span>
          </div>

          {result && (
            <div className="mt-3 flex flex-wrap items-center gap-3 rounded-md bg-slate-800 p-3 text-sm">
              <span className="text-slate-400">Stored</span>
              <span className="tabular-nums">{stored.risk_score.toFixed(4)}</span>
              <RiskBadge band={stored.risk_band} />
              <span className="text-slate-400">What if</span>
              <span className="tabular-nums font-semibold">{result.risk_score.toFixed(4)}</span>
              <RiskBadge band={result.risk_band} />
            </div>
          )}
        </>
      )}
    </div>
  )
}
