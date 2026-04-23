// In dev (npm run dev): falls back to http://localhost:8000
// In Docker: baked in at build time via the VITE_API_BASE build arg
export const API_BASE: string =
  import.meta.env.VITE_API_BASE ?? 'http://localhost:8000'
