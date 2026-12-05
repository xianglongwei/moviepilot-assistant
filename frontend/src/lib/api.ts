export type SessionSummary = { id: string; title: string; updated_at: string }
export type StoredMessage = {
  role: 'user' | 'assistant' | 'tool'
  content: string | null
  tool_calls?: Array<{ id: string; function: { name: string; arguments: string } }>
  tool_call_id?: string
}
export type SessionDetail = SessionSummary & { messages: StoredMessage[] }
export type McpTool = { name: string; description?: string; inputSchema?: Record<string, unknown> }
export type McpStatus = {
  connected: boolean
  tools: McpTool[]
  enabled_read_only_tools?: string[]
  error?: string
}

export async function getSessions(): Promise<SessionSummary[]> {
  const response = await fetch('/api/sessions')
  if (!response.ok) throw new Error('无法读取会话列表')
  return response.json()
}
export async function getSession(id: string): Promise<SessionDetail> {
  const response = await fetch('/api/sessions/' + encodeURIComponent(id))
  if (!response.ok) throw new Error('无法读取这条会话')
  return response.json()
}
export async function deleteSession(id: string): Promise<void> {
  const response = await fetch('/api/sessions/' + encodeURIComponent(id), { method: 'DELETE' })
  if (!response.ok) throw new Error('删除会话失败')
}
export async function getMcpStatus(): Promise<McpStatus> {
  const response = await fetch('/api/mcp/tools')
  if (!response.ok) throw new Error('无法读取 MCP 状态')
  return response.json()
}

export async function* streamChat(
  body: { session_id?: string; text: string },
  signal: AbortSignal,
): AsyncGenerator<{ event: string; data: Record<string, unknown> }> {
  const response = await fetch('/api/chat/stream', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify(body),
    signal,
  })
  if (!response.ok || !response.body) {
    const message = await response.text()
    throw new Error(message || '聊天请求失败：' + response.status)
  }
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  try {
    while (true) {
      const { value, done } = await reader.read()
      buffer += decoder.decode(value, { stream: !done })
      let boundary = findEventBoundary(buffer)
      while (boundary) {
        const block = buffer.slice(0, boundary.index)
        buffer = buffer.slice(boundary.index + boundary.length)
        const parsed = parseBlock(block.replace(/\r/g, ''))
        if (parsed) yield parsed
        boundary = findEventBoundary(buffer)
      }
      if (done) break
    }
    if (buffer.trim()) {
      const parsed = parseBlock(buffer.replace(/\r/g, ''))
      if (parsed) yield parsed
    }
  } finally {
    reader.releaseLock()
  }
}

function findEventBoundary(value: string): { index: number; length: number } | null {
  const match = /\r?\n\r?\n/.exec(value)
  return match && match.index !== undefined ? { index: match.index, length: match[0].length } : null
}

function parseBlock(block: string): { event: string; data: Record<string, unknown> } | null {
  let event = 'message'
  const data: string[] = []
  for (const line of block.split('\n')) {
    if (line.startsWith('event:')) event = line.slice(6).trim()
    if (line.startsWith('data:')) data.push(line.slice(5).trim())
  }
  if (!data.length) return null
  return { event, data: JSON.parse(data.join('\n')) }
}
