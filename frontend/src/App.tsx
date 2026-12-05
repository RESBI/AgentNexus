import { useCallback, useEffect, useState } from 'react';
import { api, buildWsUrl } from './api/client';
import { ChatView } from './components/ChatView';
import { ExtensionsPanel } from './components/ExtensionsPanel';
import { KeyManager } from './components/KeyManager';
import { SettingsPanel } from './components/SettingsPanel';
import { Sidebar } from './components/Sidebar';
import type { ActiveTab, AgentKey, ExtensionItem, SessionItem, SystemConfig } from './types';

export default function App() {
  const [activeTab, setActiveTab] = useState<ActiveTab>('chat');
  const [keys, setKeys] = useState<AgentKey[]>([]);
  const [sessions, setSessions] = useState<SessionItem[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [config, setConfig] = useState<SystemConfig | null>(null);
  const [extensions, setExtensions] = useState<ExtensionItem[]>([]);

  const loadAll = useCallback(async () => {
    try {
      const [k, s, c, e] = await Promise.all([
        api.listKeys(),
        api.listSessions(),
        api.getConfig(),
        api.listExtensions(),
      ]);
      setKeys(k);
      setSessions(s);
      setConfig(c);
      setExtensions(e);
      if (s.length > 0 && !activeSessionId) {
        setActiveSessionId(s[0].id);
      }
    } catch {
      // backend might still be starting
    }
  }, [activeSessionId]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  // Global WS for real-time agent online/offline presence updates
  useEffect(() => {
    const ws = new WebSocket(buildWsUrl('/ws/client'));
    ws.onmessage = (ev) => {
      try {
        const frame = JSON.parse(ev.data);
        if (frame.type === 'agent.presence') {
          const { key_id, online, capabilities } = frame.payload;
          setKeys((prev) =>
            prev.map((k) =>
              k.id === key_id ? { ...k, online, capabilities: capabilities || k.capabilities } : k
            )
          );
        }
      } catch {
        // ignore
      }
    };
    return () => ws.close();
  }, []);

  const handleCreateSession = async () => {
    const created = await api.createSession({
      title: `会话 ${sessions.length + 1}`,
      agent_key_id: config?.default_agent_key_id || keys.find((k) => k.status === 'active')?.id || null,
    });
    setSessions((prev) => [created, ...prev]);
    setActiveSessionId(created.id);
    setActiveTab('chat');
  };

  const handleDeleteSession = async (id: string) => {
    await api.deleteSession(id);
    setSessions((prev) => prev.filter((s) => s.id !== id));
    if (activeSessionId === id) {
      setActiveSessionId(null);
    }
  };

  const activeSession = sessions.find((s) => s.id === activeSessionId) || null;
  const onlineCount = keys.filter((k) => k.online && k.status === 'active').length;

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-slate-950 text-slate-100">
      <Sidebar
        serverName={config?.server_name || 'AgentNexus'}
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        sessions={sessions}
        activeSessionId={activeSessionId}
        onSelectSession={setActiveSessionId}
        onCreateSession={handleCreateSession}
        onDeleteSession={handleDeleteSession}
        onlineCount={onlineCount}
      />

      <main className="flex-1 flex flex-col min-w-0">
        {activeTab === 'chat' && (
          <ChatView
            session={activeSession}
            keys={keys}
            onSessionUpdated={(updated) =>
              setSessions((prev) => prev.map((s) => (s.id === updated.id ? updated : s)))
            }
            onCreateSession={handleCreateSession}
          />
        )}
        {activeTab === 'keys' && (
          <KeyManager keys={keys} onRefresh={() => api.listKeys().then(setKeys)} />
        )}
        {activeTab === 'extensions' && (
          <ExtensionsPanel
            extensions={extensions}
            onRefresh={() => api.listExtensions().then(setExtensions)}
          />
        )}
        {activeTab === 'settings' && (
          <SettingsPanel config={config} keys={keys} onSaved={(cfg) => setConfig(cfg)} />
        )}
      </main>
    </div>
  );
}
