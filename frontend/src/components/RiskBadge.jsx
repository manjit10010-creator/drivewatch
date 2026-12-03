const STYLES = {
  high: 'bg-red-500/15 text-red-300 ring-red-500/40',
  medium: 'bg-amber-500/15 text-amber-300 ring-amber-500/40',
  low: 'bg-emerald-500/15 text-emerald-300 ring-emerald-500/40',
}

export default function RiskBadge({ band }) {
  const style = STYLES[band] || 'bg-slate-500/15 text-slate-300 ring-slate-500/40'
  return (
    <span
      className={'inline-block rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset ' + style}
    >
      {band}
    </span>
  )
}