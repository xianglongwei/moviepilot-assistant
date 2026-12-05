<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import DOMPurify from 'dompurify'
import { marked } from 'marked'
import {
  Activity, Archive, ArrowUp, Bot, Check, ChevronDown, CircleHelp,
  Clock3, LoaderCircle, Plus, Radio, Send, Settings2, Square, Trash2,
  TriangleAlert, Wrench, X,
} from 'lucide-vue-next'
import {
  deleteSession, getMcpStatus, getSession, getSessions, streamChat,
  type McpStatus, type SessionSummary, type StoredMessage,
} from './lib/api'

type Segment =
  | { kind: 'text'; value: string }
  | { kind: 'tool'; id: string; name: string; status: string; detail?: string }
type ChatMessage = { key: string; role: 'user' | 'assistant'; content: string; segments: Segment[] }

const sessions = ref<SessionSummary[]>([])
const activeId = ref<string>()
const messages = ref<ChatMessage[]>([])
const draft = ref('')
const busy = ref(false)
const error = ref('')
const mcp = ref<McpStatus>({ connected: false, tools: [] })
const showTools = ref(false)
const feed = ref<HTMLElement>()
let controller: AbortController | undefined

const activeSession = computed(() => sessions.value.find(item => item.id === activeId.value))
const mcpLabel = computed(() => mcp.value.connected ? (mcp.value.enabled_read_only_tools?.length || 0) + ' / ' + mcp.value.tools.length + ' 个工具已启用' : 'MCP 未连接')
const canSend = computed(() => draft.value.trim().length > 0 && !busy.value)

function renderMarkdown(value: string): string {
  return DOMPurify.sanitize(marked.parse(value, { async: false }) as string)
}
function toChatMessages(items: StoredMessage[]): ChatMessage[] {
  return items.flatMap((item, index) => {
    if (item.role === 'tool') return []
    const content = item.content || ''
    if (!content && item.tool_calls?.length) {
      return [{
        key: 'stored-' + index, role: 'assistant' as const, content: '',
        segments: item.tool_calls.map(call => ({
          kind: 'tool' as const, id: call.id, name: call.function.name, status: '已完成',
        })),
      }]
    }
    return [{
      key: 'stored-' + index,
      role: item.role as 'user' | 'assistant',
      content,
      segments: content ? [{ kind: 'text' as const, value: content }] : [],
    }]
  })
}
async function refreshSessions() {
  try { sessions.value = await getSessions() }
  catch (cause) { error.value = cause instanceof Error ? cause.message : '读取会话失败' }
}
async function refreshMcp() {
  try { mcp.value = await getMcpStatus() }
  catch (cause) {
    mcp.value = { connected: false, tools: [], error: cause instanceof Error ? cause.message : '读取 MCP 状态失败' }
  }
}
async function openSession(session: SessionSummary) {
  if (busy.value) return
  error.value = ''
  try {
    const detail = await getSession(session.id)
    activeId.value = detail.id
    messages.value = toChatMessages(detail.messages)
    await scrollToBottom()
  } catch (cause) { error.value = cause instanceof Error ? cause.message : '打开会话失败' }
}
function newChat() {
  if (busy.value) return
  activeId.value = undefined
  messages.value = []
  draft.value = ''
  error.value = ''
}
async function removeSession(session: SessionSummary) {
  if (!window.confirm('删除“' + session.title + '”？此操作无法撤销。')) return
  try {
    await deleteSession(session.id)
    if (activeId.value === session.id) newChat()
    await refreshSessions()
  } catch (cause) { error.value = cause instanceof Error ? cause.message : '删除失败' }
}
async function sendMessage() {
  const text = draft.value.trim()
  if (!text || busy.value) return
  const requestSession = activeId.value
  draft.value = ''
  error.value = ''
  const userMessage: ChatMessage = {
    key: crypto.randomUUID(), role: 'user', content: text, segments: [{ kind: 'text', value: text }],
  }
  const assistantMessage: ChatMessage = {
    key: crypto.randomUUID(), role: 'assistant', content: '', segments: [],
  }
  messages.value.push(userMessage, assistantMessage)
  busy.value = true
  controller = new AbortController()
  await scrollToBottom()

  try {
    for await (const { event, data } of streamChat({ session_id: requestSession, text }, controller.signal)) {
      if (event === 'start' && typeof data.session_id === 'string') {
        activeId.value = data.session_id
      } else if (event === 'delta' && typeof data.text === 'string') {
        assistantMessage.content += data.text
        const tail = assistantMessage.segments.at(-1)
        if (tail?.kind === 'text') tail.value += data.text
        else assistantMessage.segments.push({ kind: 'text', value: data.text })
        await scrollToBottom()
      } else if (event === 'tool') {
        const id = String(data.id || '')
        const current = assistantMessage.segments.find(
          (segment): segment is Extract<Segment, { kind: 'tool' }> => segment.kind === 'tool' && segment.id === id,
        )
        const rawStatus = String(data.status || 'running')
        const status = rawStatus === 'running' ? '运行中' : rawStatus === 'done' ? '已完成' : rawStatus === 'error' ? '失败' : rawStatus
        if (current) {
          current.status = status
          current.detail = typeof data.message === 'string' ? data.message : undefined
        } else {
          assistantMessage.segments.push({
            kind: 'tool', id, name: String(data.name || '工具'), status,
            detail: typeof data.message === 'string' ? data.message : undefined,
          })
        }
        await scrollToBottom()
      } else if (event === 'error') {
        error.value = String(data.message || 'Agent 执行失败')
      }
    }
  } catch (cause) {
    if (!(cause instanceof DOMException && cause.name === 'AbortError')) {
      error.value = cause instanceof Error ? cause.message : '连接中断'
    }
  } finally {
    busy.value = false
    controller = undefined
    await refreshSessions()
    await scrollToBottom()
  }
}
function stopMessage() {
  controller?.abort()
}
function addSuggestion(text: string) { draft.value = text }
async function scrollToBottom() {
  await nextTick()
  if (feed.value) feed.value.scrollTop = feed.value.scrollHeight
}
function formatTime(value: string): string {
  return new Intl.DateTimeFormat('zh-CN', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }).format(new Date(value))
}
onMounted(async () => { await Promise.all([refreshSessions(), refreshMcp()]) })
</script>

<template>
  <main class="desk">
    <aside class="rail">
      <a class="brand" href="#" aria-label="MediaDesk 首页">
        <span class="brand-mark"><Archive :size="19" /></span>
        <span class="brand-name">mediadesk<span>assistant</span></span>
      </a>
      <button class="new-chat" type="button" @click="newChat">
        <Plus :size="17" /><span>新建对话</span><kbd>⌘ K</kbd>
      </button>
      <div class="rail-heading"><span>最近会话</span><span class="count">{{ sessions.length.toString().padStart(2, '0') }}</span></div>
      <nav class="session-list" aria-label="最近会话">
        <div v-for="session in sessions" :key="session.id" class="session-row" :class="{ active: activeId === session.id }">
          <button class="session-open" type="button" @click="openSession(session)">
            <span class="session-dot"></span>
            <span class="session-copy">
              <span class="session-title">{{ session.title || '新对话' }}</span>
              <span class="session-time">{{ formatTime(session.updated_at) }}</span>
            </span>
          </button>
          <button class="session-delete" type="button" aria-label="删除对话" @click="removeSession(session)">
            <Trash2 :size="14" />
          </button>
        </div>
        <p v-if="sessions.length === 0" class="empty-sessions">还没有对话记录</p>
      </nav>
      <div class="rail-bottom">
        <div class="profile-card">
          <div class="profile-avatar"><Bot :size="18" /></div>
          <div class="profile-copy"><strong>MediaPilot</strong><span>个人媒体助手</span></div>
          <button class="icon-button quiet" type="button" title="连接与工具" @click="showTools = !showTools"><Settings2 :size="16" /></button>
        </div>
        <button class="help-link" type="button" @click="showTools = !showTools"><CircleHelp :size="15" /> 连接与工具</button>
      </div>
    </aside>

    <section class="main-column">
      <header class="topbar">
        <div class="breadcrumbs"><span>工作区</span><span class="crumb-separator">/</span><strong>{{ activeSession?.title || '智能助手' }}</strong></div>
        <div class="top-actions">
          <button class="connection-pill" type="button" @click="showTools = !showTools">
            <span class="connection-light" :class="{ online: mcp.connected }"></span>{{ mcpLabel }}<ChevronDown :size="14" />
          </button>
          <button class="icon-button" type="button" aria-label="显示工具" @click="showTools = !showTools"><Activity :size="17" /></button>
        </div>
      </header>

      <section ref="feed" class="conversation" aria-live="polite">
        <div v-if="messages.length === 0" class="welcome">
          <div class="welcome-mark"><Bot :size="22" /></div>
          <p class="welcome-eyebrow"><span></span> MEDIA LIBRARY / READY</p>
          <h1>你的媒体库，<br />从这里开始整理。</h1>
          <p class="welcome-copy">问我媒体服务状态、搜索资源，或查看整理流程。我会先查清上下文，再一步步处理。</p>
          <div class="suggestions">
            <button type="button" @click="addSuggestion('检查 MoviePilot 服务状态')"><Activity :size="16" /><span><strong>检查服务</strong><small>查看运行状态与异常</small></span><ArrowUp :size="14" class="suggestion-arrow" /></button>
            <button type="button" @click="addSuggestion('帮我搜索一部电影')"><Radio :size="16" /><span><strong>找一部电影</strong><small>按片名和年份搜索</small></span><ArrowUp :size="14" class="suggestion-arrow" /></button>
            <button type="button" @click="addSuggestion('解释一下 Agent 如何调用工具')"><Wrench :size="16" /><span><strong>了解工具</strong><small>查看 Agent 的执行过程</small></span><ArrowUp :size="14" class="suggestion-arrow" /></button>
          </div>
        </div>
        <div v-else class="message-stack">
          <article v-for="message in messages" :key="message.key" class="message" :class="message.role">
            <div class="message-avatar"><span v-if="message.role === 'assistant'"><Bot :size="16" /></span><span v-else>你</span></div>
            <div class="message-body">
              <div class="message-heading"><strong>{{ message.role === 'assistant' ? 'MediaPilot' : '你' }}</strong><span>{{ message.role === 'assistant' ? 'ASSISTANT' : 'YOU' }}</span></div>
              <div v-for="(segment, index) in message.segments" :key="index" class="segment">
                <div v-if="segment.kind === 'tool'" class="tool-card">
                  <div class="tool-icon"><Wrench :size="14" /></div>
                  <div class="tool-info"><strong>{{ segment.name }}</strong><span v-if="segment.detail">{{ segment.detail }}</span></div>
                  <span class="tool-state" :class="{ running: segment.status === '运行中', complete: segment.status === '已完成', failed: segment.status === '失败' }">
                    <LoaderCircle v-if="segment.status === '运行中'" :size="13" class="spin" />
                    <Check v-else-if="segment.status === '已完成'" :size="13" />
                    <TriangleAlert v-else-if="segment.status === '失败'" :size="13" />
                    {{ segment.status }}
                  </span>
                </div>
                <div v-else class="markdown" v-html="renderMarkdown(segment.value)"></div>
              </div>
              <div v-if="message.role === 'assistant' && busy && message === messages.at(-1) && !message.segments.length" class="thinking">
                <LoaderCircle :size="14" class="spin" /> 正在连接模型
              </div>
            </div>
          </article>
          <div v-if="busy" class="run-line"><span></span> 正在处理本轮请求</div>
        </div>
      </section>

      <div v-if="error" class="error-banner" role="alert">
        <TriangleAlert :size="16" /><span>{{ error }}</span>
        <button class="icon-button quiet" type="button" aria-label="关闭错误" @click="error = ''"><X :size="14" /></button>
      </div>

      <footer class="composer-area">
        <form class="composer" @submit.prevent="sendMessage">
          <textarea v-model="draft" rows="1" maxlength="12000" placeholder="说说你想了解或处理什么…" aria-label="输入消息" @keydown.enter.exact.prevent="sendMessage"></textarea>
          <div class="composer-bottom">
            <div class="composer-hint"><span class="hint-dot"></span> AI 助手 · 工具调用受服务端权限控制</div>
            <div class="composer-actions">
              <span class="char-count">{{ draft.length }} / 12000</span>
              <button v-if="busy" class="send-button stop-button" type="button" aria-label="停止" @click="stopMessage"><Square :size="14" /></button>
              <button v-else class="send-button" type="submit" :disabled="!canSend" aria-label="发送消息"><Send :size="15" /></button>
            </div>
          </div>
        </form>
        <p class="composer-disclaimer">Agent 可能会出错。执行有影响的操作前，请核对目标和结果。</p>
      </footer>
    </section>

    <aside v-if="showTools" class="context-rail">
      <div class="context-header">
        <div><span class="context-kicker">运行信息</span><h2>Agent 状态</h2></div>
        <button class="icon-button quiet" type="button" aria-label="关闭运行信息" @click="showTools = false"><X :size="16" /></button>
      </div>
      <section class="context-section">
        <div class="section-label"><Radio :size="14" /> 工具连接</div>
        <div class="mcp-card">
          <div class="mcp-status"><span class="connection-light" :class="{ online: mcp.connected }"></span><strong>{{ mcp.connected ? 'MoviePilot MCP' : '等待连接' }}</strong></div>
          <p>{{ mcp.connected ? '工具目录已同步，可在对话中调用。' : (mcp.error || '在 backend/.env 中配置 MCP 地址和令牌。') }}</p>
          <div class="tool-count">{{ mcp.enabled_read_only_tools?.length || 0 }} 个可调用 / {{ mcp.tools.length }} 个已发现</div>
        </div>
        <ul v-if="mcp.tools.length" class="tool-list">
          <li v-for="tool in mcp.tools" :key="tool.name"><span><Wrench :size="13" /></span><strong>{{ tool.name }}</strong><small :class="{ permitted: mcp.enabled_read_only_tools?.includes(tool.name) }">{{ mcp.enabled_read_only_tools?.includes(tool.name) ? "可调用" : "已关闭" }}</small></li>
        </ul>
        <div v-else class="tool-empty">工具将在服务连接后显示</div>
      </section>
      <section class="context-section">
        <div class="section-label"><Clock3 :size="14" /> 当前会话</div>
        <div class="context-facts">
          <div><span>状态</span><strong><i class="fact-dot" :class="{ active: busy }"></i>{{ busy ? '执行中' : '空闲' }}</strong></div>
          <div><span>消息数</span><strong>{{ messages.length }}</strong></div>
          <div><span>会话</span><strong>{{ activeId ? activeId.slice(0, 8) : '新会话' }}</strong></div>
        </div>
      </section>
      <div class="context-note"><CircleHelp :size="15" /><p>工具由后端连接和执行。浏览器只接收状态，不直接持有 MCP 令牌。</p></div>
    </aside>
  </main>
</template>
