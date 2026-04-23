import { useEffect, useRef, useState, useCallback } from 'react'
import { Link } from 'react-router-dom'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { API_BASE } from '../api'
import './ChatPage.css'

// ── Types ─────────────────────────────────────────────────────────────────────

interface Source {
  source_file: string
  chunk_index: number
}

type MessageRole = 'user' | 'ai' | 'error'
type FeedbackRating = 'up' | 'down' | null

interface Message {
  id: number
  role: MessageRole
  text: string
  question?: string          // kept for feedback submission
  sources?: Source[]
  citationsOpen?: boolean
  feedback?: FeedbackRating
}

// ── Citations ─────────────────────────────────────────────────────────────────

function Citations({ sources, open, onToggle }: {
  sources: Source[]
  open: boolean
  onToggle: () => void
}) {
  const unique = [...new Set(sources.map((s) => s.source_file))]
  return (
    <div className="citations">
      <button className="citations-toggle" onClick={onToggle}>
        {open ? '▾' : '▸'} {unique.length} source{unique.length !== 1 ? 's' : ''}
      </button>
      {open && (
        <div className="citations-list">
          {unique.map((f) => (
            <span key={f} className="citation-chip">{f}</span>
          ))}
        </div>
      )}
    </div>
  )
}

// ── Feedback ──────────────────────────────────────────────────────────────────

function FeedbackBar({ msg, onFeedback }: {
  msg: Message
  onFeedback: (id: number, rating: 'up' | 'down') => void
}) {
  return (
    <div className="feedback-bar">
      <button
        className={`feedback-btn ${msg.feedback === 'up' ? 'active-up' : ''}`}
        onClick={() => onFeedback(msg.id, 'up')}
        title="Good answer"
        disabled={msg.feedback !== null && msg.feedback !== undefined}
      >+</button>
      <button
        className={`feedback-btn ${msg.feedback === 'down' ? 'active-down' : ''}`}
        onClick={() => onFeedback(msg.id, 'down')}
        title="Bad answer"
        disabled={msg.feedback !== null && msg.feedback !== undefined}
      >−</button>
    </div>
  )
}

// ── ChatPage ──────────────────────────────────────────────────────────────────

function generateSessionId(): string {
  return crypto.randomUUID()
}

function getOrCreateSessionId(): string {
  let id = sessionStorage.getItem('oscar_session_id')
  if (!id) {
    id = generateSessionId()
    sessionStorage.setItem('oscar_session_id', id)
  }
  return id
}

export default function ChatPage() {
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const [streaming, setStreaming] = useState(false)
  const [backendStatus, setBackendStatus] = useState<'ok' | 'warn' | 'err'>('warn')
  const [activeModel, setActiveModel] = useState<string | null>(null)
  const [useRag, setUseRag] = useState(true)
  const [sessionId, setSessionId] = useState<string>(getOrCreateSessionId)
  const messagesEndRef = useRef<HTMLDivElement>(null)
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const nextId = useRef(1)

  // ── Health check ────────────────────────────────────────────────────────────

  useEffect(() => {
    fetch(`${API_BASE}/health`)
      .then((r) => r.json())
      .then((d) => {
        setBackendStatus(d.status === 'ok' && d.ollama === 'ok' ? 'ok' : 'warn')
        if (d.llm_model) setActiveModel(d.llm_model)
      })
      .catch(() => setBackendStatus('err'))
  }, [])

  // ── Auto-scroll ─────────────────────────────────────────────────────────────

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  // ── Textarea auto-resize ────────────────────────────────────────────────────

  const handleInputChange = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    setInput(e.target.value)
    e.target.style.height = 'auto'
    e.target.style.height = `${Math.min(e.target.scrollHeight, 140)}px`
  }

  // ── Citations toggle ────────────────────────────────────────────────────────

  const toggleCitations = useCallback((id: number) => {
    setMessages((prev) =>
      prev.map((m) => (m.id === id ? { ...m, citationsOpen: !m.citationsOpen } : m))
    )
  }, [])

  // ── Feedback ────────────────────────────────────────────────────────────────

  const submitFeedback = useCallback(async (id: number, rating: 'up' | 'down') => {
    setMessages((prev) =>
      prev.map((m) => (m.id === id ? { ...m, feedback: rating } : m))
    )
    const msg = messages.find((m) => m.id === id)
    if (!msg) return
    await fetch(`${API_BASE}/feedback`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        message_id: id,
        rating,
        question: msg.question ?? '',
        answer: msg.text,
      }),
    }).catch(() => { /* fire-and-forget */ })
  }, [messages])

  // ── New conversation ─────────────────────────────────────────────────────────

  const newConversation = useCallback(() => {
    const id = generateSessionId()
    sessionStorage.setItem('oscar_session_id', id)
    setSessionId(id)
    setMessages([])
    nextId.current = 1
    textareaRef.current?.focus()
  }, [])

  // ── Send ─────────────────────────────────────────────────────────────────────

  const sendQuestion = useCallback(async () => {
    const question = input.trim()
    if (!question || streaming) return

    const userId = nextId.current++
    const aiId = nextId.current++

    setMessages((prev) => [...prev, { id: userId, role: 'user', text: question }])
    setInput('')
    if (textareaRef.current) textareaRef.current.style.height = 'auto'
    setStreaming(true)
    setMessages((prev) => [...prev, { id: aiId, role: 'ai', text: '', question }])

    try {
      const response = await fetch(`${API_BASE}/query`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question, use_rag: useRag, session_id: sessionId }),
      })

      if (!response.ok || !response.body) throw new Error(`HTTP ${response.status}`)

      const reader = response.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''

      while (true) {
        const { done, value } = await reader.read()
        if (done) break

        buffer += decoder.decode(value, { stream: true })
        const lines = buffer.split('\n')
        buffer = lines.pop() ?? ''

        for (const line of lines) {
          if (line.startsWith('event:')) continue

          if (line.startsWith('data: ')) {
            const payload = line.slice(6)

            // Sources array
            if (payload.startsWith('[')) {
              try {
                const sources: Source[] = JSON.parse(payload)
                setMessages((prev) =>
                  prev.map((m) => (m.id === aiId ? { ...m, sources } : m))
                )
              } catch { /* not sources */ }
              continue
            }

            if (payload === '[DONE]') break

            // Error payload
            if (payload.startsWith('{')) {
              try {
                const err = JSON.parse(payload)
                if (err.message) {
                  setMessages((prev) =>
                    prev.map((m) => m.id === aiId ? { ...m, role: 'error', text: err.message } : m)
                  )
                  break
                }
              } catch { /* not error */ }
            }

            // Token
            setMessages((prev) =>
              prev.map((m) => m.id === aiId ? { ...m, text: m.text + payload } : m)
            )
          }
        }
      }
    } catch {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === aiId
            ? { ...m, role: 'error', text: 'Could not reach the backend. Is the server running?' }
            : m
        )
      )
    } finally {
      setStreaming(false)
      textareaRef.current?.focus()
    }
  }, [input, streaming, useRag])

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      sendQuestion()
    }
  }

  // ── Render ───────────────────────────────────────────────────────────────────

  const lastAiId = messages.findLast((m) => m.role === 'ai')?.id

  return (
    <div className="app">
      <header className="header">
        <span className="header-icon">🏆</span>
        <div className="header-info">
          <p className="header-title">The Oscar Project</p>
          <p className="header-subtitle">Academy Awards AI Assistant</p>
        </div>

        {/* RAG toggle + active model */}
        <div className="header-controls">
          <button
            className={`rag-toggle ${useRag ? 'rag-on' : 'rag-off'}`}
            onClick={() => setUseRag((v) => !v)}
            title={useRag ? 'RAG enabled — using Oscar knowledge base' : 'RAG disabled — using LLM knowledge only'}
          >
            {useRag ? 'RAG ON' : 'RAG OFF'}
          </button>
          {activeModel && (
            <span className="active-model-chip" title="Active LLM model">{activeModel}</span>
          )}
        </div>

        <button
          className="new-chat-btn"
          onClick={newConversation}
          disabled={streaming}
          title="Start a new conversation (clears history)"
        >+ New</button>
        <Link to="/admin" className="nav-link">Admin</Link>
        <span
          className={`status-badge ${backendStatus}`}
          title={
            backendStatus === 'ok' ? 'Backend and Ollama are running'
            : backendStatus === 'warn' ? 'Checking connection…'
            : 'Backend unreachable'
          }
        >
          {backendStatus === 'ok' ? '■ LIVE' : backendStatus === 'warn' ? '■ WAIT' : '■ DOWN'}
        </span>
      </header>

      <main className="messages">
        {messages.length === 0 && (
          <div className="messages-empty">
            <span className="empty-icon">🏆</span>
            <p>Ask anything about the Academy Awards</p>
            <p className="empty-sub">nominees, winners, history, controversies</p>
            {!useRag && (
              <p className="rag-off-notice">RAG is off — answers come from the model's own knowledge</p>
            )}
          </div>
        )}

        {messages.map((msg) => {
          const isActive = streaming && msg.id === lastAiId
          const isThinking = isActive && msg.text === ''

          return (
            <div key={msg.id} className={`message ${msg.role}`}>
              {isThinking ? (
                <div className="bubble ai-bubble thinking">
                  <span className="thinking-label">Thinking</span>
                  <span className="cursor-blink" />
                </div>
              ) : (
                <div className={`bubble ${msg.role === 'ai' ? `ai-bubble ${isActive ? 'streaming' : ''}` : ''}`}>
                  {msg.role === 'ai' ? (
                    <div className="md">
                      <ReactMarkdown remarkPlugins={[remarkGfm]}>
                        {msg.text}
                      </ReactMarkdown>
                    </div>
                  ) : (
                    msg.text
                  )}
                </div>
              )}

              {msg.role === 'ai' && !isActive && msg.text && (
                <div className="message-footer">
                  {msg.sources && msg.sources.length > 0 && (
                    <Citations
                      sources={msg.sources}
                      open={!!msg.citationsOpen}
                      onToggle={() => toggleCitations(msg.id)}
                    />
                  )}
                  <FeedbackBar msg={msg} onFeedback={submitFeedback} />
                </div>
              )}
            </div>
          )
        })}

        <div ref={messagesEndRef} />
      </main>

      <div className="input-bar">
        {!useRag && <span className="rag-badge">RAG off</span>}
        <textarea
          ref={textareaRef}
          value={input}
          onChange={handleInputChange}
          onKeyDown={handleKeyDown}
          placeholder={useRag
            ? 'Ask about the Oscars… (Enter to send)'
            : 'Ask the model directly… (RAG disabled)'}
          rows={1}
          disabled={streaming}
        />
        <button
          className="send-btn"
          onClick={sendQuestion}
          disabled={!input.trim() || streaming}
          title="Send"
        >↑</button>
      </div>
    </div>
  )
}
