import { useEffect, useRef, useState } from 'react'

const pad = (n) => String(n).padStart(2, '0')

// Returns 'YYYY-MM-DD' if (y, m, d) is a real date in a sensible range, otherwise null.
function toIso(y, m, d) {
  if (y < 1990 || y > 2100 || m < 1 || m > 12 || d < 1 || d > 31) return null
  const dt = new Date(Date.UTC(y, m - 1, d))
  if (dt.getUTCFullYear() !== y || dt.getUTCMonth() !== m - 1 || dt.getUTCDate() !== d) return null
  return y + '-' + pad(m) + '-' + pad(d)
}

// Understands 2026-06-15, 2026/6/15, 15/06/2026, 15-06-2026, 20260615 and 15062026.
// Year first means year-month-day; year last means day-month-year.
function parseDateText(raw) {
  const s = raw.trim()
  let m = s.match(/^(\d{4})\D+(\d{1,2})\D+(\d{1,2})$/)
  if (m) return toIso(+m[1], +m[2], +m[3])
  m = s.match(/^(\d{1,2})\D+(\d{1,2})\D+(\d{4})$/)
  if (m) {
    const iso = toIso(+m[3], +m[2], +m[1])
    if (iso) return iso
  }
  const digits = s.replace(/\D/g, '')
  if (digits.length === 8) {
    const ymd = toIso(+digits.slice(0, 4), +digits.slice(4, 6), +digits.slice(6, 8))
    if (ymd) return ymd
    return toIso(+digits.slice(4, 8), +digits.slice(2, 4), +digits.slice(0, 2))
  }
  return null
}

// The display format. To show year-first instead, change this function and maskDigits below.
function isoToDisplay(iso) {
  if (!iso) return ''
  const [y, m, d] = iso.split('-')
  return d + '/' + m + '/' + y
}

// Typing digits builds dd/mm/yyyy and adds the slashes for you.
function maskDigits(digits) {
  let out = digits.slice(0, 2)
  if (digits.length > 2) out += '/' + digits.slice(2, 4)
  if (digits.length > 4) out += '/' + digits.slice(4, 8)
  return out
}

export default function DateInput({ value, onChange, className = '' }) {
  const [text, setText] = useState(isoToDisplay(value))
  const pickerRef = useRef(null)

  // When the date changes from outside (the Latest button, the calendar), update the text.
  useEffect(() => {
    setText((prev) => (parseDateText(prev) === (value || null) ? prev : isoToDisplay(value)))
  }, [value])

  function handleChange(e) {
    const raw = e.target.value
    if (raw.trim() === '') {
      setText('')
      onChange('')
      return
    }
    const iso = parseDateText(raw)
    if (iso) {
      setText(isoToDisplay(iso))
      onChange(iso)
      return
    }
    setText(maskDigits(raw.replace(/\D/g, '')))
  }

  const invalid = text.length === 10 && parseDateText(text) === null

  return (
    <div className="relative">
      <input
        type="text"
        autoComplete="off"
        placeholder="dd/mm/yyyy"
        title="Type 15/06/2026, or paste 2026-06-15"
        className={className + ' w-40 pr-9' + (invalid ? ' ring-1 ring-red-500' : '')}
        value={text}
        onChange={handleChange}
      />
      <button
        type="button"
        aria-label="Open calendar"
        className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-100"
        onClick={() => pickerRef.current && pickerRef.current.showPicker && pickerRef.current.showPicker()}
      >
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
          <rect x="3" y="4" width="18" height="18" rx="2" />
          <path d="M16 2v4M8 2v4M3 10h18" />
        </svg>
      </button>
      <input
        ref={pickerRef}
        type="date"
        tabIndex={-1}
        aria-hidden="true"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="pointer-events-none absolute right-0 top-0 h-full w-9 opacity-0"
      />
      {invalid && <div className="mt-1 text-xs text-red-400">Not a real date</div>}
    </div>
  )
}