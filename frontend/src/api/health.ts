// Mirrors the Health model in src/pressure_cooker/api/routers/health.py
export type Health = {
  api: 'ok'
  ollama: { reachable: boolean; missing_models: string[] }
}

export async function getHealth(signal: AbortSignal): Promise<Health> {
  const response = await fetch('/api/health', { signal })
  if (!response.ok) throw new Error(`Health check failed (${response.status})`)
  return response.json() as Promise<Health>
}
