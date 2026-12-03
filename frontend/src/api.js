// The one place that talks to the DriveWatch API.
// The browser calls /api/...; the proxy (Vite now, nginx later) forwards it to FastAPI.
export async function getJson(path, params = {}) {
  const qs = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== '' && value !== null && value !== undefined) qs.set(key, value)
  }
  const query = qs.toString()
  const res = await fetch('/api' + path + (query ? '?' + query : ''))

  let body = null
  try {
    body = await res.json()
  } catch {
    body = null
  }

  if (!res.ok) {
    const detail = body && body.detail
    let message = 'HTTP ' + res.status
    if (typeof detail === 'string') message = detail
    else if (Array.isArray(detail)) message = detail.map((d) => d.msg).join('; ')
    throw new Error(message)
  }
  return body
}

export async function postJson(path, data) {
  const res = await fetch('/api' + path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  })

  let body = null
  try {
    body = await res.json()
  } catch {
    body = null
  }

  if (!res.ok) {
    const detail = body && body.detail
    let message = 'HTTP ' + res.status
    if (typeof detail === 'string') message = detail
    else if (Array.isArray(detail)) message = detail.map((d) => d.msg).join('; ')
    throw new Error(message)
  }
  return body
}
