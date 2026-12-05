import { Cpu, KeyRound, MessageSquare, Plus, Settings, Trash2, Boxes } from 'lucide-react';
import type { ActiveTab, SessionItem } from '../types';

interface SidebarProps {
  serverName: string;
  activeTab: ActiveTab;
  onSelectTab: (tab: ActiveTab) => void;
  sessions: SessionItem[];
  activeSessionId: string | null;
  onSelectSession: (id: string) => void;
  onCreateSession: () => void;
  onDeleteSession: (id: string) => void;
  onlineCount: number;
}

export function Sidebar({
  serverName,
  activeTab,
  onSelectTab,
  sessions,
  activeSessionId,
  onSelectSession,
  onCreateSession,
  onDeleteSession,
  onlineCount,
}: SidebarProps) {
  return (
    <aside className="w-64 bg-slate-900 border-r border-slate-800 flex flex-col h-screen shrink-0">
      {/* Brand Header */}
      <div className="p-4 border-b border-slate-800">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-lg bg-teal-600 flex items-center justify-center font-bold text-white shadow">
            <Cpu className="w-4 h-4" />
          </div>
          <div className="min-w-0">
            <h1 className="text-sm font-semibold text-white truncate">{serverName}</h1>
            <p className="text-xs text-slate-400 flex items-center gap-1.5">
              <span className={`w-2 h-2 rounded-full ${onlineCount > 0 ? 'bg-emerald-400' : 'bg-slate-500'}`} />
              {onlineCount} 个 Agent 在线
            </p>
          </div>
        </div>
      </div>

      {/* New Chat Button */}
      <div className="p-3">
        <button
          onClick={() => {
            onSelectTab('chat');
            onCreateSession();
          }}
          className="w-full flex items-center justify-center gap-2 px-3 py-2 rounded-lg bg-teal-600 hover:bg-teal-500 text-white text-sm font-medium transition"
        >
          <Plus className="w-4 h-4" />
          新建会话
        </button>
      </div>

      {/* Session List */}
      <div className="flex-1 overflow-y-auto px-2 space-y-1">
        <div className="px-2 py-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
          历史会话
        </div>
        {sessions.length === 0 && (
          <p className="px-3 py-2 text-xs text-slate-500">暂无会话，点击上方创建</p>
        )}
        {sessions.map((s) => {
          const isActive = activeTab === 'chat' && activeSessionId === s.id;
          return (
            <div
              key={s.id}
              onClick={() => {
                onSelectTab('chat');
                onSelectSession(s.id);
              }}
              className={`group flex items-center justify-between px-3 py-2 rounded-lg cursor-pointer text-sm transition ${
                isActive
                  ? 'bg-slate-800 text-white font-medium'
                  : 'text-slate-300 hover:bg-slate-800/60'
              }`}
            >
              <div className="flex items-center gap-2 min-w-0">
                <MessageSquare className="w-4 h-4 shrink-0 text-slate-400" />
                <span className="truncate">{s.title}</span>
              </div>
              <button
                title="删除会话"
                onClick={(e) => {
                  e.stopPropagation();
                  onDeleteSession(s.id);
                }}
                className="opacity-0 group-hover:opacity-100 p-1 text-slate-400 hover:text-rose-400 transition"
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            </div>
          );
        })}
      </div>

      {/* Navigation Footer */}
      <nav className="p-2 border-t border-slate-800 space-y-1">
        <button
          onClick={() => onSelectTab('keys')}
          className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm transition ${
            activeTab === 'keys' ? 'bg-slate-800 text-teal-400 font-medium' : 'text-slate-300 hover:bg-slate-800/60'
          }`}
        >
          <KeyRound className="w-4 h-4" />
          Agent Key 管理
        </button>
        <button
          onClick={() => onSelectTab('extensions')}
          className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm transition ${
            activeTab === 'extensions' ? 'bg-slate-800 text-teal-400 font-medium' : 'text-slate-300 hover:bg-slate-800/60'
          }`}
        >
          <Boxes className="w-4 h-4" />
          扩展中心 (MCP/沙盒/算力)
        </button>
        <button
          onClick={() => onSelectTab('settings')}
          className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm transition ${
            activeTab === 'settings' ? 'bg-slate-800 text-teal-400 font-medium' : 'text-slate-300 hover:bg-slate-800/60'
          }`}
        >
          <Settings className="w-4 h-4" />
          系统配置
        </button>
      </nav>
    </aside>
  );
}
