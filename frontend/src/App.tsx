import { useEffect, useState } from 'react'
import { getHealth, type Health } from './api/health'

type Status = { state: 'loading' } | { state: 'offline' } | { state: 'ready'; health: Health }

function describe(status: Status): string {
  if (status.state === 'loading') return 'Warming up…'
  if (status.state === 'offline') return "The kitchen isn't open yet. Try make start."
  const { reachable, missing_models } = status.health.ollama
  if (!reachable) return 'The app is running. The local model is resting.'
  if (missing_models.length > 0) return `Still to download: ${missing_models.join(', ')}`
  return 'Everything is ready.'
}

export default function App() {
  const [status, setStatus] = useState<Status>({ state: 'loading' })

  useEffect(() => {
    const controller = new AbortController()
    getHealth(controller.signal)
      .then((health) => setStatus({ state: 'ready', health }))
      .catch(() => {
        if (!controller.signal.aborted) setStatus({ state: 'offline' })
      })
    return () => controller.abort()
  }, [])

  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-3 bg-orange-50 p-6 text-center text-stone-800">
      <span className="text-6xl" aria-hidden="true">
        🍲
      </span>
      <h1 className="text-2xl font-semibold">pressure_cooker</h1>
      <p role="status" className="text-stone-600">
        {describe(status)}
      </p>
    </main>
  )
}
