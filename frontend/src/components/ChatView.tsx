import { useEffect, useRef, useState } from 'react';
import {
  Download,
  FileArchive,
  FileText,
  Image as ImageIcon,
  Paperclip,
  Send,
  Square,
  X,
} from 'lucide-react';
import { api, buildWsUrl } from '../api/client';
import type { AgentKey, ChatMessage, FileMeta, SessionItem } from '../types';

interface ChatViewProps {
  session: SessionItem | null;
  keys: AgentKey[];
  onSessionUpdated: (session: SessionItem) => void;
  onCreateSession: () => void;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function ChatView({ session, keys, onSessionUpdated, onCreateSession }: ChatViewProps) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [pendingFiles, setPendingFiles] = useState<FileMeta[]>([]);
  const [uploading, setUploading] = useState(false);
  const [sending, setSending] = useState(false);
  const [activeTaskId, setActiveTaskId] = useState<string | null>(null);
  const [statusHint, setStatusHint] = useState<string>('');
  const [lightboxUrl, setLightboxUrl] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string>('');

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const activeKeys = keys.filter((k) => k.status === 'active');
  const selectedKeyId = session?.agent_key_id || activeKeys[0]?.id || '';
  const selectedKey = keys.find((k) => k.id === selectedKeyId);

  useEffect(() => {
    if (!session) {
      setMessages([]);
      return;
    }
    let cancelled = false;
    api
      .listMessages(session.id)
      .then((list) => {
        if (!cancelled) setMessages(list);
      })
      .catch((err) => setErrorMsg(String(err)));

    const ws = new WebSocket(buildWsUrl(`/ws/client/${session.id}`));
    ws.onmessage = (ev) => {
      try {
        const frame = JSON.parse(ev.data);
        const { type, payload } = frame;
        if (type === 'task.token') {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === payload.message_id ? { ...m, content: m.content + payload.delta } : m
            )
          );
        } else if (type === 'task.progress') {
          setStatusHint(payload.detail || '');
        } else if (type === 'task.complete') {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === payload.message_id
                ? {
                    ...m,
                    content: payload.content ?? m.content,
                    attachments: payload.attachments || m.attachments,
                  }
                : m
            )
          );
          setActiveTaskId(null);
          setStatusHint('');
        } else if (type === 'task.error') {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === payload.message_id
                ? { ...m, content: `${m.content}\n\n[执行失败] ${payload.error}` }
                : m
            )
          );
          setActiveTaskId(null);
          setStatusHint('');
        } else if (type === 'task.status') {
          if (payload.status === 'cancelled') {
            setActiveTaskId(null);
            setStatusHint('任务已取消');
          } else if (payload.status === 'queued') {
            setStatusHint('任务已排队，等待目标 Agent 响应...');
          } else if (payload.status === 'assigned') {
            setStatusHint('已派发给 Agent，正在处理...');
          }
        }
      } catch {
        // ignore malformed frames
      }
    };

    return () => {
      cancelled = true;
      ws.close();
    };
  }, [session?.id]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, statusHint]);

  if (!session) {
    return (
      <div className="flex-1 flex flex-col items-center justify-center text-slate-400 p-8">
        <p className="text-lg font-medium text-slate-200 mb-2">欢迎使用 AgentNexus</p>
        <p className="text-sm mb-5 text-center max-w-md">
          先在左侧创建一个会话，或在“Agent Key 管理”中签发 Key 并启动外部 Agent，即可开始流式对话与多模态文件任务调度。
        </p>
        <button
          onClick={onCreateSession}
          className="px-4 py-2 rounded-lg bg-teal-600 hover:bg-teal-500 text-white text-sm font-medium"
        >
          立即新建会话
        </button>
      </div>
    );
  }

  const handleKeyChange = async (newKeyId: string) => {
    try {
      const updated = await api.updateSession(session.id, { agent_key_id: newKeyId || null });
      onSessionUpdated(updated);
    } catch (err) {
      setErrorMsg(String(err));
    }
  };

  const handleFileSelect = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setUploading(true);
    setErrorMsg('');
    try {
      for (const file of Array.from(files)) {
        const meta = await api.uploadFile(file);
        setPendingFiles((prev) => [...prev, meta]);
      }
    } catch (err) {
      setErrorMsg(`文件上传失败: ${String(err)}`);
    } finally {
      setUploading(false);
    }
  };

  const handleSend = async () => {
    const text = input.trim();
    if (!text || sending) return;
    if (!selectedKeyId) {
      setErrorMsg('请先在“Agent Key 管理”中创建并选择一个可用的 Agent Key');
      return;
    }
    setSending(true);
    setErrorMsg('');
    try {
      const res = await api.sendMessage(session.id, {
        content: text,
        agent_key_id: selectedKeyId,
        attachment_ids: pendingFiles.map((f) => f.id),
      });
      setMessages((prev) => [...prev, res.user_message, res.assistant_message]);
      setActiveTaskId(res.task.id);
      setInput('');
      setPendingFiles([]);
    } catch (err) {
      setErrorMsg(`发送失败: ${String(err)}`);
    } finally {
      setSending(false);
    }
  };

  const handleCancel = async () => {
    if (!activeTaskId) return;
    try {
      await api.cancelTask(activeTaskId);
      setActiveTaskId(null);
    } catch (err) {
      setErrorMsg(String(err));
    }
  };

  return (
    <div className="flex-1 flex flex-col h-screen bg-slate-950">
      {/* Top Bar with Agent Key Selector */}
      <header className="h-14 px-5 border-b border-slate-800 flex items-center justify-between bg-slate-900/60 shrink-0">
        <div className="min-w-0">
          <h2 className="text-sm font-semibold text-white truncate">{session.title}</h2>
          <p className="text-[11px] text-slate-400">会话 ID: {session.id}</p>
        </div>

        <div className="flex items-center gap-3">
          <label className="text-xs text-slate-400">调用 Agent Key:</label>
          <select
            value={selectedKeyId}
            onChange={(e) => handleKeyChange(e.target.value)}
            className="bg-slate-800 border border-slate-700 rounded-lg px-3 py-1.5 text-xs text-slate-100 focus:outline-none focus:border-teal-500"
          >
            {activeKeys.length === 0 && <option value="">请先创建 Agent Key</option>}
            {activeKeys.map((k) => (
              <option key={k.id} value={k.id}>
                {k.online ? '🟢' : '⚪'} {k.name} ({k.key_prefix}...)
              </option>
            ))}
          </select>
          {selectedKey && (
            <span
              className={`px-2 py-0.5 rounded-full text-[11px] font-medium ${
                selectedKey.online
                  ? 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/30'
                  : 'bg-slate-800 text-slate-400 border border-slate-700'
              }`}
            >
              {selectedKey.online ? '在线' : '离线（任务将排队）'}
            </span>
          )}
        </div>
      </header>

      {/* Message List */}
      <div className="flex-1 overflow-y-auto px-6 py-5 space-y-5">
        {messages.length === 0 && (
          <div className="text-center py-16 text-slate-500 text-sm">
            发送消息向目标 Agent 派发任务。支持文字流式输出，以及图片、ZIP 压缩包等多模态附件。
          </div>
        )}

        {messages.map((m) => {
          const isUser = m.role === 'user';
          return (
            <div key={m.id} className={`flex ${isUser ? 'justify-end' : 'justify-start'}`}>
              <div
                className={`max-w-3xl rounded-2xl px-4 py-3 text-sm leading-relaxed shadow ${
                  isUser
                    ? 'bg-teal-600 text-white rounded-br-sm'
                    : 'bg-slate-900 border border-slate-800 text-slate-100 rounded-bl-sm'
                }`}
              >
                <div className="whitespace-pre-wrap break-words">
                  {m.content || (!isUser && activeTaskId === m.task_id ? '等待 Agent 输出...' : '')}
                </div>

                {/* Attachments (Images + ZIP / Generic Files) */}
                {m.attachments && m.attachments.length > 0 && (
                  <div className="mt-3 space-y-2.5">
                    {m.attachments.map((att) =>
                      att.is_image ? (
                        <div key={att.id} className="rounded-lg overflow-hidden border border-slate-700/70 bg-slate-950/60">
                          <img
                            src={att.download_url}
                            alt={att.original_name}
                            onClick={() => setLightboxUrl(att.download_url)}
                            className="max-h-72 object-contain cursor-zoom-in mx-auto"
                          />
                          <div className="px-3 py-1.5 flex items-center justify-between text-xs text-slate-300 bg-slate-900/80">
                            <span className="flex items-center gap-1.5 truncate">
                              <ImageIcon className="w-3.5 h-3.5 text-teal-400" />
                              {att.original_name} ({formatBytes(att.size_bytes)})
                            </span>
                            <a
                              href={att.download_url}
                              download={att.original_name}
                              className="text-teal-400 hover:underline flex items-center gap-1"
                            >
                              <Download className="w-3.5 h-3.5" /> 下载
                            </a>
                          </div>
                        </div>
                      ) : (
                        <a
                          key={att.id}
                          href={att.download_url}
                          download={att.original_name}
                          className="flex items-center justify-between gap-3 px-3 py-2.5 rounded-lg bg-slate-800/80 hover:bg-slate-800 border border-slate-700 transition"
                        >
                          <div className="flex items-center gap-2.5 min-w-0">
                            {att.original_name.endsWith('.zip') ? (
                              <FileArchive className="w-5 h-5 text-amber-400 shrink-0" />
                            ) : (
                              <FileText className="w-5 h-5 text-sky-400 shrink-0" />
                            )}
                            <div className="min-w-0">
                              <div className="text-xs font-medium text-slate-100 truncate">
                                {att.original_name}
                              </div>
                              <div className="text-[11px] text-slate-400">
                                {formatBytes(att.size_bytes)} · SHA-256: {att.sha256.slice(0, 12)}...
                              </div>
                            </div>
                          </div>
                          <Download className="w-4 h-4 text-teal-400 shrink-0" />
                        </a>
                      )
                    )}
                  </div>
                )}
              </div>
            </div>
          );
        })}

        {statusHint && (
          <div className="text-xs text-teal-400 flex items-center gap-2 pl-2">
            <span className="w-2 h-2 rounded-full bg-teal-400 animate-pulse" />
            {statusHint}
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Composer */}
      <div className="p-4 border-t border-slate-800 bg-slate-900/50">
        {errorMsg && (
          <div className="mb-2 px-3 py-1.5 rounded-lg bg-rose-500/15 border border-rose-500/30 text-xs text-rose-300 flex justify-between">
            <span>{errorMsg}</span>
            <button onClick={() => setErrorMsg('')}>
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        )}

        {pendingFiles.length > 0 && (
          <div className="mb-2 flex flex-wrap gap-2">
            {pendingFiles.map((f) => (
              <span
                key={f.id}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-slate-800 border border-slate-700 text-xs text-slate-200"
              >
                {f.original_name} ({formatBytes(f.size_bytes)})
                <button
                  onClick={() => setPendingFiles((prev) => prev.filter((x) => x.id !== f.id))}
                  className="text-slate-400 hover:text-rose-400"
                >
                  <X className="w-3 h-3" />
                </button>
              </span>
            ))}
          </div>
        )}

        <div className="flex items-end gap-2">
          <input
            ref={fileInputRef}
            type="file"
            multiple
            className="hidden"
            onChange={(e) => handleFileSelect(e.target.files)}
          />
          <button
            onClick={() => fileInputRef.current?.click()}
            disabled={uploading}
            title="上传附件（图片、压缩包、日志等）"
            className="p-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-300 transition shrink-0"
          >
            <Paperclip className="w-4 h-4" />
          </button>

          <textarea
            rows={2}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                handleSend();
              }
            }}
            placeholder="输入任务指令...（试试 `/all` 让演示 Agent 返回流式文本 + 图表 PNG + ZIP 压缩包）"
            className="flex-1 resize-none rounded-xl bg-slate-800 border border-slate-700 px-3.5 py-2.5 text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-teal-500"
          />

          {activeTaskId ? (
            <button
              onClick={handleCancel}
              className="px-4 py-2.5 rounded-xl bg-rose-600 hover:bg-rose-500 text-white text-sm font-medium flex items-center gap-1.5 shrink-0"
            >
              <Square className="w-4 h-4" /> 取消
            </button>
          ) : (
            <button
              onClick={handleSend}
              disabled={sending || !input.trim()}
              className="px-4 py-2.5 rounded-xl bg-teal-600 hover:bg-teal-500 disabled:opacity-40 text-white text-sm font-medium flex items-center gap-1.5 shrink-0"
            >
              <Send className="w-4 h-4" /> 发送
            </button>
          )}
        </div>
      </div>

      {/* Lightbox Modal for Images */}
      {lightboxUrl && (
        <div
          onClick={() => setLightboxUrl(null)}
          className="fixed inset-0 bg-black/80 flex items-center justify-center z-50 p-6 cursor-zoom-out"
        >
          <img src={lightboxUrl} alt="preview" className="max-w-full max-h-full rounded-lg shadow-2xl" />
        </div>
      )}
    </div>
  );
}
