import { useState } from 'react';
import { Activity, Boxes, Plus, Trash2 } from 'lucide-react';
import { api } from '../api/client';
import type { ExtensionItem, ExtensionKind } from '../types';

interface ExtensionsPanelProps {
  extensions: ExtensionItem[];
  onRefresh: () => void;
}

const DEFAULT_CONFIGS: Record<ExtensionKind, Record<string, unknown>> = {
  mcp: { transport: 'sse', allowed_tools: ['*'] },
  sandbox: { runtime: 'docker', image: 'python:3.11-slim', cpu_limit: 1.0, memory_mb: 512, network_enabled: false },
  compute: { backend: 'ray', accelerator: 'cpu', gpu_count: 0, queue_name: 'default' },
};

export function ExtensionsPanel({ extensions, onRefresh }: ExtensionsPanelProps) {
  const [activeKind, setActiveKind] = useState<ExtensionKind>('mcp');
  const [name, setName] = useState('');
  const [endpoint, setEndpoint] = useState('');
  const [description, setDescription] = useState('');
  const [probeMsg, setProbeMsg] = useState<string>('');

  const filtered = extensions.filter((e) => e.kind === activeKind);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    await api.createExtension({
      kind: activeKind,
      name: name.trim(),
      description: description.trim(),
      endpoint: endpoint.trim(),
      enabled: true,
      config: DEFAULT_CONFIGS[activeKind],
    });
    setName('');
    setEndpoint('');
    setDescription('');
    onRefresh();
  };

  const handleToggle = async (item: ExtensionItem) => {
    await api.updateExtension(item.id, { enabled: !item.enabled });
    onRefresh();
  };

  const handleProbe = async (id: string) => {
    const res = await api.testExtension(id);
    setProbeMsg(`[${res.status}] ${res.detail}`);
    onRefresh();
  };

  const handleDelete = async (id: string) => {
    await api.deleteExtension(id);
    onRefresh();
  };

  return (
    <div className="flex-1 overflow-y-auto p-8 max-w-5xl mx-auto w-full space-y-6">
      <div>
        <h2 className="text-xl font-bold text-white flex items-center gap-2">
          <Boxes className="w-5 h-5 text-teal-400" /> 扩展架构中心（MCP / 沙盒 / 算力计算）
        </h2>
        <p className="text-sm text-slate-400 mt-1">
          已启用的扩展配置将在派发任务时通过标准协议自动注入 <code className="text-teal-300">task.assign.payload.extensions</code>。
        </p>
      </div>

      {/* Domain Tabs */}
      <div className="flex gap-2">
        {(
          [
            { id: 'mcp', label: 'MCP 工具协议' },
            { id: 'sandbox', label: 'Sandbox 沙盒隔离' },
            { id: 'compute', label: 'Compute 异构算力' },
          ] as { id: ExtensionKind; label: string }[]
        ).map((tab) => (
          <button
            key={tab.id}
            onClick={() => setActiveKind(tab.id)}
            className={`px-4 py-2 rounded-lg text-sm font-medium transition ${
              activeKind === tab.id
                ? 'bg-teal-600 text-white'
                : 'bg-slate-900 border border-slate-800 text-slate-300 hover:bg-slate-800'
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* Add Extension Form */}
      <form onSubmit={handleCreate} className="bg-slate-900 border border-slate-800 rounded-xl p-5 space-y-3">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="扩展名称（如：GitHub MCP / Docker 沙盒）"
            className="rounded-lg bg-slate-800 border border-slate-700 px-3 py-2 text-sm text-white focus:outline-none focus:border-teal-500"
          />
          <input
            value={endpoint}
            onChange={(e) => setEndpoint(e.target.value)}
            placeholder="Endpoint URI（如：http://localhost:9001/sse）"
            className="rounded-lg bg-slate-800 border border-slate-700 px-3 py-2 text-sm text-white focus:outline-none focus:border-teal-500"
          />
          <input
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="简要说明"
            className="rounded-lg bg-slate-800 border border-slate-700 px-3 py-2 text-sm text-white focus:outline-none focus:border-teal-500"
          />
        </div>
        <div className="flex justify-end">
          <button
            type="submit"
            className="px-4 py-2 rounded-lg bg-teal-600 hover:bg-teal-500 text-white text-sm font-medium inline-flex items-center gap-1.5"
          >
            <Plus className="w-4 h-4" /> 注册 {activeKind.toUpperCase()} 扩展
          </button>
        </div>
      </form>

      {probeMsg && (
        <div className="px-4 py-2.5 rounded-lg bg-slate-900 border border-teal-500/40 text-xs text-teal-300">
          探测结果：{probeMsg}
        </div>
      )}

      {/* Extension Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {filtered.map((item) => (
          <div key={item.id} className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h3 className="text-sm font-semibold text-white">{item.name}</h3>
                <p className="text-xs text-slate-400 mt-0.5">{item.description || '无描述'}</p>
              </div>
              <label className="inline-flex items-center gap-1.5 text-xs text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={item.enabled}
                  onChange={() => handleToggle(item)}
                  className="accent-teal-500"
                />
                {item.enabled ? '已启用' : '已停用'}
              </label>
            </div>
            {item.endpoint && (
              <div className="text-xs font-mono text-slate-300 bg-slate-950 px-2.5 py-1.5 rounded truncate">
                {item.endpoint}
              </div>
            )}
            <div className="flex items-center justify-between pt-1">
              <span className="text-[11px] text-slate-400">状态：{item.health_status}</span>
              <div className="flex gap-2">
                <button
                  onClick={() => handleProbe(item.id)}
                  className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-teal-300 text-xs inline-flex items-center gap-1"
                >
                  <Activity className="w-3 h-3" /> 探测
                </button>
                <button
                  onClick={() => handleDelete(item.id)}
                  className="p-1.5 rounded bg-slate-800 hover:bg-slate-700 text-rose-400"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          </div>
        ))}
        {filtered.length === 0 && (
          <div className="col-span-2 py-10 text-center text-xs text-slate-500 border border-dashed border-slate-800 rounded-xl">
            当前分类下暂无已注册扩展
          </div>
        )}
      </div>
    </div>
  );
}
