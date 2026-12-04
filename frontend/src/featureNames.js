// Plain words for model feature names, shared by "Why this score" and the what-if panel.
const NAMES = {
  5: 'reallocated sectors',
  9: 'power-on hours',
  12: 'power cycles',
  187: 'uncorrectable errors',
  188: 'command timeouts',
  193: 'head load cycles',
  197: 'pending sectors',
  198: 'offline uncorrectable sectors',
  199: 'interface CRC errors',
}
const OTHER = {
  temp_c: 'Temperature',
  n_obs_30: 'Days reported in the last 30',
  temp_std_14: 'Temperature variation, 14 days',
  temp_std_30: 'Temperature variation, 30 days',
  miss_smart_187: 'SMART 187 not reported',
}

// Turns a model feature name such as delta7_smart_5 into plain words.
export function describe(f) {
  if (OTHER[f]) return OTHER[f]
  let m = f.match(/^err_days30_smart_(\d+)$/)
  if (m) return 'Days with ' + NAMES[m[1]] + ' above 0, last 30'
  m = f.match(/^delta(\d+)_smart_(\d+)$/)
  if (m) return 'Change in ' + NAMES[m[2]] + ', ' + m[1] + ' days'
  m = f.match(/^smart_(\d+)_raw$/)
  if (m) return 'Current ' + NAMES[m[1]]
  return f
}
