import { useEffect, useRef, useState, useCallback } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { API_BASE } from '../api'
import { authHeaders, clearToken } from '../auth'
import './AdminPage.css'

// ── Types ─────────────────────────────────────────────────────────────────────

interface SystemStatus {
  ollama: string
  ollama_latency_ms: number | null
  available_models: string[]
  active_llm_model: string
  active_embed_model: string
  chroma_collection: string
  chroma_size_mb: number
  uploads_size_mb: number
  indexed_files: number
  total_chunks: number
  uptime_seconds: number
  ram: { total_mb: number; available_mb: number; used_mb: number }
}

interface UploadedFile {
  filename: string
  size_bytes: number
  uploaded_at: string
  ingested: boolean
  chunk_count: number
  stale: boolean
  last_ingested: string | null
}

interface IndexedFile {
  source_file: string
  chunk_count: number
}

interface FeedbackEntry {
  timestamp: string
  message_id: number
  rating: 'up' | 'down'
  question: string
  answer_preview: string
}

interface FeedbackSummary {
  entries: FeedbackEntry[]
  total: number
  up: number
  down: number
}

interface ModelInfo {
  name: string
  size_bytes: number
  parameter_size: string
  quantization_level: string
  last_switched: string | null
  last_role: 'llm' | 'embed' | null
}

interface PullProgress {
  status: string
  pct: number
  completed: number
  total: number
}

interface IngestLogEntry {
  timestamp: string
  file: string
  chunks: number
  strategy: string
  duration_ms: number
}

interface ChromaStatFile {
  source_file: string
  chunk_count: number
  pct: number
}

interface RagConfig {
  strategy: string
  chunk_size: number
  chunk_overlap: number
  semantic_breakpoint_threshold: number
  top_k: number
  score_threshold: number | null
  hybrid_search: boolean
  semantic_weight: number
  keyword_weight: number
  reranking_enabled: boolean
  reranker_top_r: number
  memory_turns: number
}

interface PromptsData {
  summarizer: string
  main: string
  direct: string
}

// ── Helpers ───────────────────────────────────────────────────────────────────

function fmtBytes(b: number) {
  if (b < 1024) return `${b} B`
  if (b < 1024 * 1024) return `${(b / 1024).toFixed(1)} KB`
  return `${(b / (1024 * 1024)).toFixed(1)} MB`
}

function fmtDate(iso: string) {
  return new Date(iso).toLocaleString()
}

function fmtUptime(s: number) {
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const sec = s % 60
  if (h > 0) return `${h}h ${m}m`
  if (m > 0) return `${m}m ${sec}s`
  return `${sec}s`
}

function fmtMs(ms: number) {
  if (ms < 1000) return `${ms}ms`
  return `${(ms / 1000).toFixed(1)}s`
}

// ── Sub-components ────────────────────────────────────────────────────────────

function IngestionIcon({ ingested }: { ingested: boolean }) {
  return ingested
    ? <span className="ingest-icon ok" title="Ingested">✓</span>
    : <span className="ingest-icon pending" title="Not ingested">✗</span>
}

// ── AdminPage ─────────────────────────────────────────────────────────────────

export default function AdminPage() {
  const navigate = useNavigate()
  const [status, setStatus] = useState<SystemStatus | null>(null)
  const [files, setFiles] = useState<UploadedFile[]>([])
  const [indexed, setIndexed] = useState<IndexedFile[]>([])
  const [feedback, setFeedback] = useState<FeedbackSummary | null>(null)
  const [models, setModels] = useState<ModelInfo[]>([])
  const [activeModels, setActiveModels] = useState<{ llm: string; embed: string } | null>(null)
  const [loading, setLoading] = useState(true)
  const [ingestLog, setIngestLog] = useState<string | null>(null)
  const [ingestLoading, setIngestLoading] = useState(false)
  const [resetConfirm, setResetConfirm] = useState(false)
  const [dragOver, setDragOver] = useState(false)
  const [modelSwitching, setModelSwitching] = useState(false)
  const [modelMsg, setModelMsg] = useState<{ text: string; warn: boolean } | null>(null)
  const [pullInput, setPullInput] = useState('')
  const [pulling, setPulling] = useState(false)
  const [pullProgress, setPullProgress] = useState<PullProgress | null>(null)
  const [pullError, setPullError] = useState<string | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<string | null>(null)
  const [embedTarget, setEmbedTarget] = useState<string | null>(null)
  // Phase 12 state
  const [selected, setSelected] = useState<Set<string>>(new Set())
  // Phase 13 state
  const [ragConfig, setRagConfig] = useState<RagConfig | null>(null)
  const [ragConfigDraft, setRagConfigDraft] = useState<RagConfig | null>(null)
  const [ragSaving, setRagSaving] = useState(false)
  const [ragMsg, setRagMsg] = useState<{ text: string; warn: boolean } | null>(null)
  const [prompts, setPrompts] = useState<PromptsData | null>(null)
  const [promptsDraft, setPromptsDraft] = useState<PromptsData | null>(null)
  const [promptSaving, setPromptSaving] = useState(false)
  const [promptMsg, setPromptMsg] = useState<{ text: string; warn: boolean } | null>(null)
  const [bulkDeleteConfirm, setBulkDeleteConfirm] = useState(false)
  const [preview, setPreview] = useState<{ filename: string; content: string } | null>(null)
  const [previewLoading, setPreviewLoading] = useState<string | null>(null)
  const [ingestHistory, setIngestHistory] = useState<IngestLogEntry[]>([])
  const [chromaStats, setChromaStats] = useState<ChromaStatFile[]>([])
  const fileInputRef = useRef<HTMLInputElement>(null)

  // ── Auth check + fetch ─────────────────────────────────────────────────────

  const apiFetch = useCallback(async (url: string, opts?: RequestInit) => {
    const res = await fetch(url, { ...opts, headers: { ...authHeaders(), ...(opts?.headers ?? {}) } })
    if (res.status === 401) {
      clearToken()
      navigate('/admin/login', { replace: true })
      throw new Error('Unauthorized')
    }
    return res
  }, [navigate])

  const fetchModels = useCallback(async () => {
    const res = await apiFetch(`${API_BASE}/admin/models`)
    const data = await res.json()
    setModels(data.models ?? [])
    setActiveModels({ llm: data.active_llm_model, embed: data.active_embed_model })
  }, [apiFetch])

  const fetchIngestHistory = useCallback(async () => {
    try {
      const res = await apiFetch(`${API_BASE}/admin/ingest/log`)
      const data = await res.json()
      setIngestHistory(data.entries ?? [])
    } catch { /* non-critical */ }
  }, [apiFetch])

  const fetchChromaStats = useCallback(async () => {
    try {
      const res = await apiFetch(`${API_BASE}/admin/chromadb/stats`)
      const data = await res.json()
      setChromaStats(data.files ?? [])
    } catch { /* non-critical */ }
  }, [apiFetch])

  const fetchRagConfig = useCallback(async () => {
    try {
      const res = await apiFetch(`${API_BASE}/admin/rag/config`)
      const data: RagConfig = await res.json()
      setRagConfig(data)
      setRagConfigDraft(data)
    } catch { /* non-critical */ }
  }, [apiFetch])

  const fetchPrompts = useCallback(async () => {
    try {
      const res = await apiFetch(`${API_BASE}/admin/prompts`)
      const data = await res.json()
      setPrompts(data.prompts)
      setPromptsDraft(data.prompts)
    } catch { /* non-critical */ }
  }, [apiFetch])

  const saveRagConfig = useCallback(async () => {
    if (!ragConfigDraft) return
    setRagSaving(true); setRagMsg(null)
    try {
      const res = await apiFetch(`${API_BASE}/admin/rag/config`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(ragConfigDraft),
      })
      const data = await res.json()
      if (!res.ok) {
        setRagMsg({ text: data.detail ?? 'Save failed.', warn: true })
      } else {
        setRagConfig(data.config)
        setRagConfigDraft(data.config)
        setRagMsg({ text: data.warning ?? 'RAG configuration saved.', warn: !!data.warning })
      }
    } catch {
      setRagMsg({ text: 'Failed to reach backend.', warn: true })
    } finally {
      setRagSaving(false)
    }
  }, [apiFetch, ragConfigDraft])

  const savePrompts = useCallback(async () => {
    if (!promptsDraft) return
    setPromptSaving(true); setPromptMsg(null)
    try {
      const res = await apiFetch(`${API_BASE}/admin/prompts`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(promptsDraft),
      })
      const data = await res.json()
      if (!res.ok) {
        setPromptMsg({ text: data.detail ?? 'Save failed.', warn: true })
      } else {
        setPrompts(promptsDraft)
        setPromptMsg({ text: `Prompts saved: ${data.fields.join(', ')}.`, warn: false })
      }
    } catch {
      setPromptMsg({ text: 'Failed to reach backend.', warn: true })
    } finally {
      setPromptSaving(false)
    }
  }, [apiFetch, promptsDraft])

  const resetPrompts = useCallback(async () => {
    setPromptSaving(true); setPromptMsg(null)
    try {
      const res = await apiFetch(`${API_BASE}/admin/prompts/reset`, { method: 'POST' })
      const data = await res.json()
      setPrompts(data.prompts)
      setPromptsDraft(data.prompts)
      setPromptMsg({ text: 'Prompts reset to defaults.', warn: false })
    } catch {
      setPromptMsg({ text: 'Failed to reach backend.', warn: true })
    } finally {
      setPromptSaving(false)
    }
  }, [apiFetch])

  const fetchAll = useCallback(async () => {
    setLoading(true)
    try {
      const [s, f, d, fb] = await Promise.all([
        apiFetch(`${API_BASE}/admin/status`).then((r) => r.json()),
        apiFetch(`${API_BASE}/admin/files`).then((r) => r.json()),
        apiFetch(`${API_BASE}/admin/documents`).then((r) => r.json()),
        fetch(`${API_BASE}/feedback`).then((r) => r.json()),
      ])
      setStatus(s)
      setFiles(f.files ?? [])
      setIndexed(d.indexed_files ?? [])
      setFeedback(fb)
      await Promise.all([fetchModels(), fetchIngestHistory(), fetchChromaStats(), fetchRagConfig(), fetchPrompts()])
    } catch (e) {
      if ((e as Error).message !== 'Unauthorized') setStatus(null)
    } finally {
      setLoading(false)
    }
  }, [apiFetch, fetchModels, fetchIngestHistory, fetchChromaStats, fetchRagConfig, fetchPrompts])

  useEffect(() => { fetchAll() }, [fetchAll])

  // ── Upload ─────────────────────────────────────────────────────────────────

  const uploadFiles = useCallback(async (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return
    const form = new FormData()
    for (const f of fileList) form.append('files', f)
    const res = await apiFetch(`${API_BASE}/admin/files/upload`, { method: 'POST', body: form })
    const data = await res.json()
    const rejected = data.files?.filter((f: { status: string }) => f.status === 'rejected') ?? []
    if (rejected.length) {
      setIngestLog(`Rejected: ${rejected.map((f: { filename: string }) => f.filename).join(', ')} — unsupported format.`)
    }
    fetchAll()
  }, [apiFetch, fetchAll])

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault(); setDragOver(false); uploadFiles(e.dataTransfer.files)
  }

  // ── Delete file ────────────────────────────────────────────────────────────

  const deleteFile = useCallback(async (filename: string) => {
    await apiFetch(`${API_BASE}/admin/files/${encodeURIComponent(filename)}`, { method: 'DELETE' })
    setSelected((prev) => { const s = new Set(prev); s.delete(filename); return s })
    fetchAll()
  }, [apiFetch, fetchAll])

  // ── Bulk select ────────────────────────────────────────────────────────────

  const toggleSelect = useCallback((filename: string) => {
    setSelected((prev) => {
      const s = new Set(prev)
      if (s.has(filename)) s.delete(filename)
      else s.add(filename)
      return s
    })
  }, [])

  const toggleSelectAll = useCallback(() => {
    setSelected((prev) => {
      if (prev.size === files.length) return new Set()
      return new Set(files.map((f) => f.filename))
    })
  }, [files])

  // ── Bulk delete ────────────────────────────────────────────────────────────

  const bulkDelete = useCallback(async () => {
    setBulkDeleteConfirm(false)
    await apiFetch(`${API_BASE}/admin/files/bulk-delete`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ filenames: Array.from(selected) }),
    })
    setSelected(new Set())
    fetchAll()
  }, [apiFetch, selected, fetchAll])

  // ── Bulk ingest ────────────────────────────────────────────────────────────

  const bulkIngest = useCallback(async () => {
    setIngestLoading(true); setIngestLog(null)
    const res = await apiFetch(`${API_BASE}/admin/ingest`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ filenames: Array.from(selected) }),
    })
    const data = await res.json()
    if (data.status === 'ingestion_started') {
      setIngestLog(`Ingesting: ${data.files_queued.join(', ')} — running in background…`)
      setTimeout(fetchAll, 4000)
      setTimeout(fetchAll, 9000)
    }
    setIngestLoading(false)
    setSelected(new Set())
  }, [apiFetch, selected, fetchAll])

  // ── File preview ───────────────────────────────────────────────────────────

  const openPreview = useCallback(async (filename: string) => {
    setPreviewLoading(filename)
    try {
      const res = await apiFetch(`${API_BASE}/admin/files/${encodeURIComponent(filename)}/preview`)
      const data = await res.json()
      setPreview({ filename, content: data.preview ?? '(empty)' })
    } catch {
      setPreview({ filename, content: '(preview unavailable)' })
    } finally {
      setPreviewLoading(null)
    }
  }, [apiFetch])

  // ── Ingest ─────────────────────────────────────────────────────────────────

  const triggerIngest = useCallback(async (force = false, filename?: string) => {
    setIngestLoading(true); setIngestLog(null)
    const res = await apiFetch(`${API_BASE}/admin/ingest`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ force, filename: filename ?? null }),
    })
    const data = await res.json()
    if (data.status === 'nothing_to_ingest') {
      setIngestLog('All files are already indexed. Use force re-ingest to re-process.')
    } else if (data.status === 'ingestion_started') {
      setIngestLog(`Ingesting: ${data.files_queued.join(', ')} — running in background…`)
      setTimeout(fetchAll, 4000)
      setTimeout(fetchAll, 9000)
    }
    setIngestLoading(false)
  }, [apiFetch, fetchAll])

  // ── Reset ChromaDB ─────────────────────────────────────────────────────────

  const resetChromaDB = useCallback(async () => {
    await apiFetch(`${API_BASE}/admin/chromadb/reset`, { method: 'DELETE' })
    setResetConfirm(false); setIngestLog('ChromaDB collection wiped.'); fetchAll()
  }, [apiFetch, fetchAll])

  // ── Model switching ────────────────────────────────────────────────────────

  const setModel = useCallback(async (modelName: string, role: 'llm' | 'embed') => {
    setModelSwitching(true); setModelMsg(null); setEmbedTarget(null)
    try {
      const res = await apiFetch(`${API_BASE}/admin/models/set`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ model_name: modelName, role }),
      })
      const data = await res.json()
      if (!res.ok) {
        setModelMsg({ text: data.detail ?? 'Switch failed.', warn: true })
      } else {
        setModelMsg({
          text: data.warning ?? `${role === 'llm' ? 'LLM' : 'Embed'} model switched to ${modelName}.`,
          warn: !!data.warning,
        })
      }
    } catch {
      setModelMsg({ text: 'Failed to reach backend.', warn: true })
    } finally {
      setModelSwitching(false)
      fetchModels()
    }
  }, [apiFetch, fetchModels])

  // ── Pull model (SSE) ───────────────────────────────────────────────────────

  const pullModel = useCallback(async () => {
    const name = pullInput.trim()
    if (!name || pulling) return
    setPulling(true)
    setPullError(null)
    setPullProgress({ status: 'Starting…', pct: 0, completed: 0, total: 0 })

    try {
      const res = await apiFetch(`${API_BASE}/admin/models/pull`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ model_name: name }),
      })

      if (!res.body) throw new Error('No response body')

      const reader = res.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''

      while (true) {
        const { done, value } = await reader.read()
        if (done) break

        buffer += decoder.decode(value, { stream: true })
        const lines = buffer.split('\n')
        buffer = lines.pop() ?? ''

        for (const line of lines) {
          if (!line.startsWith('data: ')) continue
          const payload = line.slice(6)
          if (payload === '[DONE]') break
          try {
            const evt = JSON.parse(payload) as PullProgress & { detail?: string }
            if (evt.status === 'error') {
              setPullError(evt.detail ?? 'Pull failed.')
              setPullProgress(null)
              break
            }
            setPullProgress({ status: evt.status, pct: evt.pct, completed: evt.completed, total: evt.total })
          } catch { /* ignore parse errors */ }
        }
      }

      if (!pullError) {
        setPullInput('')
        setPullProgress(null)
        await fetchModels()
      }
    } catch (e) {
      setPullError(`Pull failed: ${(e as Error).message}`)
      setPullProgress(null)
    } finally {
      setPulling(false)
    }
  }, [pullInput, pulling, apiFetch, fetchModels, pullError])

  // ── Delete model ───────────────────────────────────────────────────────────

  const deleteModel = useCallback(async (modelName: string) => {
    setDeleteTarget(null)
    try {
      const res = await apiFetch(`${API_BASE}/admin/models/${encodeURIComponent(modelName)}`, {
        method: 'DELETE',
      })
      const data = await res.json()
      if (!res.ok) {
        setModelMsg({ text: data.detail ?? 'Delete failed.', warn: true })
      } else {
        setModelMsg({ text: `Model ${modelName} deleted.`, warn: false })
        await fetchModels()
      }
    } catch {
      setModelMsg({ text: 'Failed to reach backend.', warn: true })
    }
  }, [apiFetch, fetchModels])

  // ── Logout ─────────────────────────────────────────────────────────────────

  const logout = () => { clearToken(); navigate('/admin/login', { replace: true }) }

  // ── Render ─────────────────────────────────────────────────────────────────

  const upPct = feedback && feedback.total > 0
    ? Math.round((feedback.up / feedback.total) * 100)
    : null

  const activeLlm = activeModels?.llm ?? status?.active_llm_model ?? ''
  const activeEmbed = activeModels?.embed ?? status?.active_embed_model ?? ''

  const allSelected = files.length > 0 && selected.size === files.length
  const someSelected = selected.size > 0

  return (
    <div className="admin-page">
      <header className="header">
        <span className="header-icon">⚙</span>
        <div className="header-info">
          <p className="header-title">Admin Panel</p>
          <p className="header-subtitle">The Oscar Project</p>
        </div>
        <Link to="/" className="nav-link">← Chat</Link>
        <button className="logout-btn" onClick={logout}>Sign out</button>
      </header>

      <div className="admin-body">
        {loading && <p className="admin-loading">Loading…</p>}

        {/* ── System Status ── */}
        {status && (
          <section className="admin-section">
            <h2 className="admin-section-title">System Status</h2>
            <div className="status-grid">
              <div className={`status-card ${status.ollama === 'ok' ? 'ok' : 'err'}`}>
                <span className="status-card-label">Ollama</span>
                <span className="status-card-value">{status.ollama}</span>
                {status.ollama_latency_ms !== null && (
                  <span className="status-card-meta">{status.ollama_latency_ms} ms latency</span>
                )}
              </div>
              <div className="status-card">
                <span className="status-card-label">LLM Model</span>
                <span className="status-card-value mono">{status.active_llm_model}</span>
              </div>
              <div className="status-card">
                <span className="status-card-label">Embed Model</span>
                <span className="status-card-value mono">{status.active_embed_model}</span>
              </div>
              <div className="status-card">
                <span className="status-card-label">ChromaDB</span>
                <span className="status-card-value">{status.chroma_size_mb} MB</span>
                <span className="status-card-meta">{status.total_chunks} chunks · {status.indexed_files} files</span>
              </div>
              <div className="status-card">
                <span className="status-card-label">Uploads</span>
                <span className="status-card-value">{status.uploads_size_mb} MB</span>
                <span className="status-card-meta">{files.length} files on disk</span>
              </div>
              {status.ram?.total_mb && (
                <div className="status-card">
                  <span className="status-card-label">RAM</span>
                  <span className="status-card-value">{status.ram.available_mb} MB free</span>
                  <span className="status-card-meta">of {status.ram.total_mb} MB total</span>
                  <div className="ram-bar">
                    <div
                      className="ram-bar-fill"
                      style={{ width: `${Math.round((status.ram.used_mb / status.ram.total_mb) * 100)}%` }}
                    />
                  </div>
                </div>
              )}
              <div className="status-card">
                <span className="status-card-label">Uptime</span>
                <span className="status-card-value">{fmtUptime(status.uptime_seconds)}</span>
              </div>
            </div>
          </section>
        )}

        {/* ── File Manager ── */}
        <section className="admin-section">
          <h2 className="admin-section-title">File Manager</h2>

          <div
            className={`drop-zone ${dragOver ? 'drag-over' : ''}`}
            onDragOver={(e) => { e.preventDefault(); setDragOver(true) }}
            onDragLeave={() => setDragOver(false)}
            onDrop={handleDrop}
            onClick={() => fileInputRef.current?.click()}
          >
            <span className="drop-zone-icon">▤</span>
            <p>Drop files here or <strong>click to upload</strong></p>
            <p className="drop-zone-hint">Supported: CSV · TXT · PDF · JSON · Markdown</p>
            <input
              ref={fileInputRef}
              type="file"
              multiple
              accept=".csv,.txt,.pdf,.json,.md"
              style={{ display: 'none' }}
              onChange={(e) => uploadFiles(e.target.files)}
            />
          </div>

          {files.length > 0 ? (
            <>
              {/* Bulk action bar */}
              {someSelected && (
                <div className="bulk-action-bar">
                  <span className="bulk-action-count">{selected.size} selected</span>
                  <button
                    className="btn-sm btn-primary-sm"
                    onClick={bulkIngest}
                    disabled={ingestLoading}
                  >Ingest selected</button>
                  {!bulkDeleteConfirm ? (
                    <button
                      className="btn-sm btn-danger-sm"
                      onClick={() => setBulkDeleteConfirm(true)}
                    >Delete selected</button>
                  ) : (
                    <>
                      <span className="confirm-text">Delete {selected.size} files?</span>
                      <button className="btn-sm btn-danger-sm" onClick={bulkDelete}>Confirm</button>
                      <button className="btn-sm" onClick={() => setBulkDeleteConfirm(false)}>Cancel</button>
                    </>
                  )}
                  <button className="btn-sm" onClick={() => setSelected(new Set())}>Clear</button>
                </div>
              )}

              <div className="table-wrap">
                <table className="admin-table files-table">
                  <thead>
                    <tr>
                      <th className="file-select-col">
                        <input
                          type="checkbox"
                          className="file-checkbox"
                          checked={allSelected}
                          onChange={toggleSelectAll}
                          title="Select all"
                        />
                      </th>
                      <th>Filename</th>
                      <th>Size</th>
                      <th>Uploaded</th>
                      <th style={{ textAlign: 'center' }}>Ingested</th>
                      <th style={{ textAlign: 'right' }}>Chunks</th>
                      <th></th>
                    </tr>
                  </thead>
                  <tbody>
                    {files.map((f) => (
                      <tr key={f.filename} className={selected.has(f.filename) ? 'row-selected' : ''}>
                        <td className="file-select-col">
                          <input
                            type="checkbox"
                            className="file-checkbox"
                            checked={selected.has(f.filename)}
                            onChange={() => toggleSelect(f.filename)}
                          />
                        </td>
                        <td className="mono file-name-cell">
                          <button
                            className="file-preview-btn"
                            onClick={() => openPreview(f.filename)}
                            disabled={previewLoading === f.filename}
                            title="Preview file"
                          >
                            {previewLoading === f.filename ? '…' : f.filename}
                          </button>
                        </td>
                        <td>{fmtBytes(f.size_bytes)}</td>
                        <td>{fmtDate(f.uploaded_at)}</td>
                        <td style={{ textAlign: 'center' }}>
                          <IngestionIcon ingested={f.ingested} />
                          {f.stale && <span className="stale-badge" title={`File changed after last ingestion (${f.last_ingested ? fmtDate(f.last_ingested) : 'unknown'})`}>STALE</span>}
                        </td>
                        <td style={{ textAlign: 'right' }}>
                          {f.ingested ? f.chunk_count : '—'}
                        </td>
                        <td>
                          <div className="row-actions">
                            {(!f.ingested || f.stale) && (
                              <button
                                className="btn-sm btn-primary-sm"
                                onClick={() => triggerIngest(f.stale, f.filename)}
                                disabled={ingestLoading}
                              >{f.stale ? 'Re-ingest' : 'Ingest'}</button>
                            )}
                            <button
                              className="btn-sm btn-danger-sm"
                              onClick={() => deleteFile(f.filename)}
                            >Delete</button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          ) : (
            <p className="admin-empty">No files uploaded yet.</p>
          )}

          <div className="admin-actions">
            <button
              className="btn-primary"
              onClick={() => triggerIngest(false)}
              disabled={ingestLoading || files.length === 0}
            >{ingestLoading ? 'Starting…' : 'Ingest new files'}</button>
            <button
              className="btn-secondary"
              onClick={() => triggerIngest(true)}
              disabled={ingestLoading || files.length === 0}
            >Force re-ingest all</button>
          </div>

          {ingestLog && <p className="ingest-log">{ingestLog}</p>}
        </section>

        {/* ── Ingestion History ── */}
        {ingestHistory.length > 0 && (
          <section className="admin-section">
            <h2 className="admin-section-title">Ingestion History</h2>
            <div className="table-wrap">
              <table className="admin-table">
                <thead>
                  <tr>
                    <th>File</th>
                    <th>Strategy</th>
                    <th style={{ textAlign: 'right' }}>Chunks</th>
                    <th style={{ textAlign: 'right' }}>Duration</th>
                    <th>Timestamp</th>
                  </tr>
                </thead>
                <tbody>
                  {ingestHistory.map((e, i) => (
                    <tr key={i}>
                      <td className="mono">{e.file}</td>
                      <td><span className="strategy-badge">{e.strategy}</span></td>
                      <td style={{ textAlign: 'right' }}>{e.chunks}</td>
                      <td style={{ textAlign: 'right' }} className="mono">{fmtMs(e.duration_ms)}</td>
                      <td style={{ whiteSpace: 'nowrap', fontSize: 12 }}>{fmtDate(e.timestamp)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}

        {/* ── ChromaDB ── */}
        <section className="admin-section">
          <h2 className="admin-section-title">ChromaDB</h2>
          {chromaStats.length > 0 ? (
            <div className="chroma-stats">
              {chromaStats.map((f) => (
                <div key={f.source_file} className="chroma-bar-row">
                  <span className="chroma-bar-label mono">{f.source_file}</span>
                  <div className="chroma-bar-inline">
                    <div
                      className="chroma-bar-inline-fill"
                      style={{ width: `${f.pct}%` }}
                    />
                  </div>
                  <span className="chroma-bar-count">{f.chunk_count} chunks</span>
                  <span className="chroma-bar-pct">{f.pct}%</span>
                </div>
              ))}
            </div>
          ) : indexed.length > 0 ? (
            <div className="table-wrap">
              <table className="admin-table">
                <thead>
                  <tr>
                    <th>Source file</th>
                    <th style={{ textAlign: 'right' }}>Chunks</th>
                  </tr>
                </thead>
                <tbody>
                  {indexed.map((d) => (
                    <tr key={d.source_file}>
                      <td className="mono">{d.source_file}</td>
                      <td style={{ textAlign: 'right' }}>{d.chunk_count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="admin-empty">No documents indexed yet.</p>
          )}
          <div className="admin-actions">
            {!resetConfirm ? (
              <button className="btn-danger" onClick={() => setResetConfirm(true)}>Reset ChromaDB</button>
            ) : (
              <div className="confirm-row">
                <span className="confirm-text">Delete all indexed documents. Are you sure?</span>
                <button className="btn-danger" onClick={resetChromaDB}>Yes, wipe it</button>
                <button className="btn-secondary" onClick={() => setResetConfirm(false)}>Cancel</button>
              </div>
            )}
          </div>
        </section>

        {/* ── RAG Configuration ── */}
        {ragConfigDraft && (
          <section className="admin-section">
            <h2 className="admin-section-title">RAG Configuration</h2>

            {/* Chunking strategy */}
            <div className="rag-card">
              <p className="rag-card-title">Chunking Strategy</p>
              <div className="rag-radio-group">
                {(['semantic', 'recursive', 'sentence', 'fixed'] as const).map((s) => (
                  <label key={s} className="rag-radio-label">
                    <input
                      type="radio"
                      name="strategy"
                      value={s}
                      checked={ragConfigDraft.strategy === s}
                      onChange={() => setRagConfigDraft({ ...ragConfigDraft, strategy: s })}
                    />
                    <span>{s}</span>
                  </label>
                ))}
              </div>
              <p className="rag-hint">
                {ragConfigDraft.strategy === 'semantic' && 'Splits by embedding similarity — best quality for prose.'}
                {ragConfigDraft.strategy === 'recursive' && 'Fixed-size with configurable overlap — fast, predictable.'}
                {ragConfigDraft.strategy === 'sentence' && 'Sentence-aware splitting — preserves sentence boundaries.'}
                {ragConfigDraft.strategy === 'fixed' && 'Hard character limit — maximum control over chunk size.'}
              </p>
              {ragConfigDraft.strategy === 'semantic' ? (
                <div className="rag-field-row">
                  <label className="rag-field-label">Breakpoint threshold (percentile)</label>
                  <input
                    type="number" className="rag-input" min={50} max={99} step={1}
                    value={ragConfigDraft.semantic_breakpoint_threshold}
                    onChange={(e) => setRagConfigDraft({ ...ragConfigDraft, semantic_breakpoint_threshold: Number(e.target.value) })}
                  />
                </div>
              ) : (
                <div className="rag-field-row">
                  <label className="rag-field-label">Chunk size (chars)</label>
                  <input
                    type="number" className="rag-input" min={100} max={4000} step={50}
                    value={ragConfigDraft.chunk_size}
                    onChange={(e) => setRagConfigDraft({ ...ragConfigDraft, chunk_size: Number(e.target.value) })}
                  />
                  <label className="rag-field-label">Overlap (chars)</label>
                  <input
                    type="number" className="rag-input" min={0} max={500} step={10}
                    value={ragConfigDraft.chunk_overlap}
                    onChange={(e) => setRagConfigDraft({ ...ragConfigDraft, chunk_overlap: Number(e.target.value) })}
                  />
                </div>
              )}
              <p className="rag-warn-note">
                Changing chunking parameters does not automatically re-ingest existing files.
              </p>
            </div>

            {/* Retrieval parameters */}
            <div className="rag-card">
              <p className="rag-card-title">Retrieval</p>
              <div className="rag-field-row">
                <label className="rag-field-label">Top-K results</label>
                <input
                  type="number" className="rag-input" min={1} max={50} step={1}
                  value={ragConfigDraft.top_k}
                  onChange={(e) => setRagConfigDraft({ ...ragConfigDraft, top_k: Number(e.target.value) })}
                />
                <label className="rag-field-label">Score threshold (optional)</label>
                <input
                  type="number" className="rag-input" min={0} max={1} step={0.05}
                  placeholder="none"
                  value={ragConfigDraft.score_threshold ?? ''}
                  onChange={(e) => setRagConfigDraft({
                    ...ragConfigDraft,
                    score_threshold: e.target.value === '' ? null : Number(e.target.value),
                  })}
                />
              </div>
            </div>

            {/* Hybrid search */}
            <div className="rag-card">
              <div className="rag-toggle-row">
                <p className="rag-card-title">Hybrid Search (BM25 + Vector)</p>
                <label className="rag-switch">
                  <input
                    type="checkbox"
                    checked={ragConfigDraft.hybrid_search}
                    onChange={(e) => setRagConfigDraft({ ...ragConfigDraft, hybrid_search: e.target.checked })}
                  />
                  <span>{ragConfigDraft.hybrid_search ? 'ON' : 'OFF'}</span>
                </label>
              </div>
              {ragConfigDraft.hybrid_search && (
                <div className="rag-field-row">
                  <label className="rag-field-label">Semantic weight</label>
                  <input
                    type="number" className="rag-input" min={0} max={1} step={0.05}
                    value={ragConfigDraft.semantic_weight}
                    onChange={(e) => setRagConfigDraft({ ...ragConfigDraft, semantic_weight: Number(e.target.value) })}
                  />
                  <label className="rag-field-label">Keyword weight</label>
                  <input
                    type="number" className="rag-input" min={0} max={1} step={0.05}
                    value={ragConfigDraft.keyword_weight}
                    onChange={(e) => setRagConfigDraft({ ...ragConfigDraft, keyword_weight: Number(e.target.value) })}
                  />
                </div>
              )}
            </div>

            {/* Reranking */}
            <div className="rag-card">
              <div className="rag-toggle-row">
                <p className="rag-card-title">Cross-Encoder Reranking</p>
                <label className="rag-switch">
                  <input
                    type="checkbox"
                    checked={ragConfigDraft.reranking_enabled}
                    onChange={(e) => setRagConfigDraft({ ...ragConfigDraft, reranking_enabled: e.target.checked })}
                  />
                  <span>{ragConfigDraft.reranking_enabled ? 'ON' : 'OFF'}</span>
                </label>
              </div>
              {ragConfigDraft.reranking_enabled && (
                <div className="rag-field-row">
                  <label className="rag-field-label">Reranker top-R</label>
                  <input
                    type="number" className="rag-input" min={1} max={ragConfigDraft.top_k} step={1}
                    value={ragConfigDraft.reranker_top_r}
                    onChange={(e) => setRagConfigDraft({ ...ragConfigDraft, reranker_top_r: Number(e.target.value) })}
                  />
                </div>
              )}
              <p className="rag-hint">Requires sentence-transformers. Adds ~1–2s per query on CPU. Off by default.</p>
            </div>

            {/* Conversation memory */}
            <div className="rag-card">
              <p className="rag-card-title">Conversation Memory</p>
              <div className="rag-field-row">
                <label className="rag-field-label">Max turns to remember</label>
                <input
                  type="number" className="rag-input" min={0} max={20} step={1}
                  value={ragConfigDraft.memory_turns}
                  onChange={(e) => setRagConfigDraft({ ...ragConfigDraft, memory_turns: Number(e.target.value) })}
                />
              </div>
              <p className="rag-hint">Set to 0 to disable. Memory resets when the server restarts.</p>
            </div>

            <div className="admin-actions">
              <button
                className="btn-primary"
                onClick={saveRagConfig}
                disabled={ragSaving}
              >{ragSaving ? 'Saving…' : 'Save RAG Config'}</button>
              <button
                className="btn-secondary"
                onClick={() => { setRagConfigDraft(ragConfig); setRagMsg(null) }}
                disabled={ragSaving}
              >Discard</button>
            </div>
            {ragMsg && <p className={`ingest-log ${ragMsg.warn ? 'warn' : ''}`}>{ragMsg.text}</p>}
          </section>
        )}

        {/* ── Prompt Editor ── */}
        {promptsDraft && (
          <section className="admin-section">
            <h2 className="admin-section-title">Prompt Editor</h2>

            {(['summarizer', 'main', 'direct'] as const).map((key) => (
              <div key={key} className="rag-card">
                <p className="rag-card-title">
                  {key === 'summarizer' && 'Summarizer system prompt'}
                  {key === 'main' && 'Main system prompt (RAG mode)'}
                  {key === 'direct' && 'Direct system prompt (no RAG)'}
                </p>
                <textarea
                  className="prompt-textarea"
                  value={promptsDraft[key]}
                  onChange={(e) => setPromptsDraft({ ...promptsDraft, [key]: e.target.value })}
                  rows={6}
                />
              </div>
            ))}

            <div className="admin-actions">
              <button
                className="btn-primary"
                onClick={savePrompts}
                disabled={promptSaving}
              >{promptSaving ? 'Saving…' : 'Save prompts'}</button>
              <button
                className="btn-secondary"
                onClick={resetPrompts}
                disabled={promptSaving}
              >Reset to default</button>
              <button
                className="btn-secondary"
                onClick={() => { setPromptsDraft(prompts); setPromptMsg(null) }}
                disabled={promptSaving}
              >Discard</button>
            </div>
            {promptMsg && <p className={`ingest-log ${promptMsg.warn ? 'warn' : ''}`}>{promptMsg.text}</p>}
          </section>
        )}

        {/* ── Model Management ── */}
        <section className="admin-section">
          <h2 className="admin-section-title">Model Management</h2>

          {/* Pull new model */}
          <div className="pull-section">
            <input
              className="pull-input"
              placeholder="Model name — e.g. mistral:7b"
              value={pullInput}
              onChange={(e) => setPullInput(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && pullModel()}
              disabled={pulling}
            />
            <button
              className="btn-primary"
              onClick={pullModel}
              disabled={pulling || !pullInput.trim()}
            >{pulling ? 'Pulling…' : 'Pull'}</button>
          </div>

          {pullProgress && (
            <div className="pull-progress">
              <span className="pull-status">{pullProgress.status}</span>
              <div className="pull-bar">
                <div
                  className="pull-bar-fill"
                  style={{ width: `${pullProgress.pct}%` }}
                />
              </div>
              <span className="pull-pct">{pullProgress.pct}%</span>
            </div>
          )}
          {pullError && <p className="ingest-log warn">{pullError}</p>}

          {/* Model cards */}
          {models.length > 0 ? (
            <div className="model-cards">
              {models.map((m) => {
                const isLlm = m.name === activeLlm
                const isEmbed = m.name === activeEmbed
                const isActive = isLlm || isEmbed
                const isDeleteTarget = deleteTarget === m.name
                const isEmbedTarget = embedTarget === m.name

                return (
                  <div
                    key={m.name}
                    className={`model-card ${isLlm ? 'model-card-llm' : ''} ${isEmbed ? 'model-card-embed' : ''}`}
                  >
                    {/* Card header */}
                    <div className="model-card-header">
                      <span className="model-card-name">{m.name}</span>
                      <div className="model-card-tags">
                        {isLlm && <span className="model-tag model-tag-llm">LLM</span>}
                        {isEmbed && <span className="model-tag model-tag-embed">EMBED</span>}
                      </div>
                    </div>

                    {/* Meta row */}
                    <div className="model-card-meta">
                      {m.parameter_size && <span>{m.parameter_size}</span>}
                      {m.quantization_level && <span>{m.quantization_level}</span>}
                      <span>{fmtBytes(m.size_bytes)}</span>
                      {m.last_switched && (
                        <span className="model-card-history" title={m.last_switched}>
                          Last {m.last_role?.toUpperCase()} · {fmtDate(m.last_switched)}
                        </span>
                      )}
                    </div>

                    {/* Embed confirmation */}
                    {isEmbedTarget ? (
                      <div className="model-card-confirm">
                        <span className="confirm-text">
                          Switching embed model requires ChromaDB reset + full re-ingestion. Continue?
                        </span>
                        <div className="row-actions">
                          <button
                            className="btn-sm btn-danger-sm"
                            onClick={() => setModel(m.name, 'embed')}
                          >Confirm</button>
                          <button
                            className="btn-sm"
                            onClick={() => setEmbedTarget(null)}
                          >Cancel</button>
                        </div>
                      </div>

                    /* Delete confirmation */
                    ) : isDeleteTarget ? (
                      <div className="model-card-confirm">
                        <span className="confirm-text">Remove {m.name} from Ollama?</span>
                        <div className="row-actions">
                          <button
                            className="btn-sm btn-danger-sm"
                            onClick={() => deleteModel(m.name)}
                          >Delete</button>
                          <button
                            className="btn-sm"
                            onClick={() => setDeleteTarget(null)}
                          >Cancel</button>
                        </div>
                      </div>

                    /* Normal actions */
                    ) : (
                      <div className="model-card-actions">
                        <button
                          className={`btn-sm ${isLlm ? 'btn-active' : 'btn-primary-sm'}`}
                          disabled={modelSwitching || isLlm}
                          onClick={() => setModel(m.name, 'llm')}
                          title={isLlm ? 'Active LLM model' : `Set ${m.name} as LLM`}
                        >
                          {isLlm ? 'Active LLM' : 'Set LLM'}
                        </button>
                        <button
                          className={`btn-sm ${isEmbed ? 'btn-active' : ''}`}
                          disabled={modelSwitching || isEmbed}
                          onClick={() => setEmbedTarget(m.name)}
                          title={isEmbed ? 'Active embed model' : `Set ${m.name} as embed model`}
                        >
                          {isEmbed ? 'Active Embed' : 'Set Embed'}
                        </button>
                        <button
                          className="btn-sm btn-danger-sm"
                          disabled={isActive}
                          title={isActive ? 'Cannot delete active model — switch first' : `Delete ${m.name}`}
                          onClick={() => setDeleteTarget(m.name)}
                        >
                          Delete
                        </button>
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          ) : (
            !loading && <p className="admin-empty">No models found. Pull a model to get started.</p>
          )}

          {modelMsg && (
            <p className={`ingest-log ${modelMsg.warn ? 'warn' : ''}`}>{modelMsg.text}</p>
          )}
        </section>

        {/* ── Feedback ── */}
        <section className="admin-section">
          <h2 className="admin-section-title">User Feedback</h2>
          {feedback && feedback.total > 0 ? (
            <>
              <div className="feedback-summary">
                <div className="feedback-stat">
                  <span className="feedback-stat-value">{feedback.total}</span>
                  <span className="feedback-stat-label">Total ratings</span>
                </div>
                <div className="feedback-stat">
                  <span className="feedback-stat-value ok">+ {feedback.up}</span>
                  <span className="feedback-stat-label">Positive</span>
                </div>
                <div className="feedback-stat">
                  <span className="feedback-stat-value err">− {feedback.down}</span>
                  <span className="feedback-stat-label">Negative</span>
                </div>
                {upPct !== null && (
                  <div className="feedback-stat wide">
                    <div className="feedback-bar-wrap">
                      <div className="feedback-bar-fill" style={{ width: `${upPct}%` }} />
                    </div>
                    <span className="feedback-stat-label">{upPct}% positive</span>
                  </div>
                )}
              </div>

              <div className="table-wrap">
                <table className="admin-table feedback-table">
                  <thead>
                    <tr>
                      <th></th>
                      <th>Question</th>
                      <th className="col-answer">Answer preview</th>
                      <th>Date</th>
                    </tr>
                  </thead>
                  <tbody>
                    {[...feedback.entries].reverse().slice(0, 20).map((e, i) => (
                      <tr key={i}>
                        <td style={{ fontWeight: 700, fontSize: 13 }}>{e.rating === 'up' ? '+' : '−'}</td>
                        <td className="feedback-q">{e.question}</td>
                        <td className="feedback-a col-answer">{e.answer_preview}</td>
                        <td style={{ whiteSpace: 'nowrap', fontSize: 12 }}>{fmtDate(e.timestamp)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          ) : (
            <p className="admin-empty">No feedback submitted yet.</p>
          )}
        </section>
      </div>

      {/* ── File Preview Modal ── */}
      {preview && (
        <div className="preview-overlay" onClick={() => setPreview(null)}>
          <div className="preview-modal" onClick={(e) => e.stopPropagation()}>
            <div className="preview-header">
              <span className="preview-filename mono">{preview.filename}</span>
              <button className="preview-close" onClick={() => setPreview(null)}>✕</button>
            </div>
            <pre className="preview-content">{preview.content}</pre>
          </div>
        </div>
      )}
    </div>
  )
}
