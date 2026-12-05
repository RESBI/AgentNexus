import { useEffect, useState } from 'react';
import { Save, Settings } from 'lucide-react';
import { api } from '../api/client';
import type { AgentKey, SystemConfig } from '../types';

interface SettingsPanelProps {
  config: SystemConfig | null;
  keys: AgentKey[];
  onSaved: (cfg: SystemConfig) => void;
}

export function SettingsPanel({ config, keys, onSaved }: SettingsPanelProps) {
  const [form, setForm] = useState<SystemConfig>({
    server_name: 'AgentNexus Central Hub',
    default_timeout_sec: 300,
    max_upload_mb: 50,
    default_agent_key_id: null,
    stream_flush_ms: 40,
    allow_http_pull: true,
  });
  const [savedNotice, setSavedNotice] = useState(false);

  useEffect(() => {
    if (config) setForm(config);
  }, [config]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    const updated = await api.updateConfig(form);
    onSaved(updated);
    setSavedNotice(true);
    setTimeout(() => setSavedNotice(false), 2000);
  };

  return (
    <div className="flex-1 overflow-y-auto p-8 max-w-3xl mx-auto w-full space-y-6">
      <div>
        <h2 className="text-xl font-bold text-white flex items-center gap-2">
          <Settings className="w-5 h-5 text-teal-400" /> 中心服务器运行时配置
        </h2>
        <p className="text-sm text-slate-400 mt-1">
          配置修改将实时持久化至中心服务器 SQLite 数据库，对后续任务与文件上传立即生效。
        </p>
      </div>

      <form onSubmit={handleSave} className="bg-slate-900 border border-slate-800 rounded-xl p-6 space-y-5">
        <div>
          <label className="block text-xs text-slate-400 mb-1">服务器展示名称</label>
          <input
            value={form.server_name}
            onChange={(e) => setForm({ ...form, server_name: e.target.value })}
            className="w-full rounded-lg bg-slate-800 border border-slate-700 px-3 py-2 text-sm text-white"
          />
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs text-slate-400 mb-1">默认任务超时（秒）</label>
            <input
              type="number"
              min={5}
              max={3600}
              value={form.default_timeout_sec}
              onChange={(e) => setForm({ ...form, default_timeout_sec: Number(e.target.value) })}
              className="w-full rounded-lg bg-slate-800 border border-slate-700 px-3 py-2 text-sm text-white"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">单文件上传上限（MB）</label>
            <input
              type="number"
              min={1}
              max={500}
              value={form.max_upload_mb}
              onChange={(e) => setForm({ ...form, max_upload_mb: Number(e.target.value) })}
              className="w-full rounded-lg bg-slate-800 border border-slate-700 px-3 py-2 text-sm text-white"
            />
          </div>
        </div>

        <div>
          <label className="block text-xs text-slate-400 mb-1">新建会话默认绑定的 Agent Key</label>
          <select
            value={form.default_agent_key_id || ''}
            onChange={(e) => setForm({ ...form, default_agent_key_id: e.target.value || null })}
            className="w-full rounded-lg bg-slate-800 border border-slate-700 px-3 py-2 text-sm text-white"
          >
            <option value="">不指定（创建后手动选择）</option>
            {keys
              .filter((k) => k.status === 'active')
              .map((k) => (
                <option key={k.id} value={k.id}>
                  {k.name} ({k.key_prefix}...)
                </option>
              ))}
          </select>
        </div>

        <label className="flex items-center gap-2.5 text-sm text-slate-200 cursor-pointer">
          <input
            type="checkbox"
            checked={form.allow_http_pull}
            onChange={(e) => setForm({ ...form, allow_http_pull: e.target.checked })}
            className="accent-teal-500"
          />
          允许 Agent 使用 HTTP Pull 兜底接口拉取任务
        </label>

        <div className="flex items-center gap-3 pt-2">
          <button
            type="submit"
            className="px-4 py-2 rounded-lg bg-teal-600 hover:bg-teal-500 text-white text-sm font-medium inline-flex items-center gap-1.5"
          >
            <Save className="w-4 h-4" /> 保存配置
          </button>
          {savedNotice && <span className="text-xs text-emerald-400">配置已保存！</span>}
        </div>
      </form>
    </div>
  );
}
