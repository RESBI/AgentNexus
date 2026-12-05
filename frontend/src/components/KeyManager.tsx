import { useState } from 'react';
import { Ban, Check, Copy, KeyRound, Plus, RefreshCw, Trash2 } from 'lucide-react';
import { api } from '../api/client';
import type { AgentKey, AgentKeyCreated, ExtensionKind } from '../types';

interface KeyManagerProps {
  keys: AgentKey[];
  onRefresh: () => void;
}

export function KeyManager({ keys, onRefresh }: KeyManagerProps) {
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [allowedExt, setAllowedExt] = useState<ExtensionKind[]>(['mcp', 'sandbox', 'compute']);
  const [createdKey, setCreatedKey] = useState<AgentKeyCreated | null>(null);
  const [copied, setCopied] = useState(false);

  const toggleExt = (kind: ExtensionKind) => {
    setAllowedExt((prev) =>
      prev.includes(kind) ? prev.filter((x) => x !== kind) : [...prev, kind]
    );
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    const res = await api.createKey({
      name: name.trim(),
      description: description.trim(),
      allowed_extensions: allowedExt,
    });
    setCreatedKey(res);
    setName('');
    setDescription('');
    onRefresh();
  };

  const handleRotate = async (id: string) => {
    const res = await api.rotateKey(id);
    setCreatedKey(res);
    onRefresh();
  };

  const handleRevoke = async (id: string) => {
    await api.revokeKey(id);
    onRefresh();
  };

  const handleDelete = async (id: string) => {
    await api.deleteKey(id);
    onRefresh();
  };

  const copyText = (txt: string) => {
    navigator.clipboard.writeText(txt);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div className="flex-1 overflow-y-auto p-8 max-w-5xl mx-auto w-full space-y-6">
      <div>
        <h2 className="text-xl font-bold text-white flex items-center gap-2">
          <KeyRound className="w-5 h-5 text-teal-400" /> Agent Key 签发与接入管理
        </h2>
        <p className="text-sm text-slate-400 mt-1">
          为不同的分布式 Agent 签发独立密钥。明文仅在签发或轮换时显示一次，数据库仅保存 SHA-256 哈希。
        </p>
      </div>

      {/* Create Form */}
      <form onSubmit={handleCreate} className="bg-slate-900 border border-slate-800 rounded-xl p-5 space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs text-slate-400 mb-1">Agent Key 名称</label>
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="例如：数据分析 Agent / 代码沙盒 Worker"
              className="w-full rounded-lg bg-slate-800 border border-slate-700 px-3 py-2 text-sm text-white focus:outline-none focus:border-teal-500"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">用途描述（可选）</label>
            <input
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="运行环境、能力说明等"
              className="w-full rounded-lg bg-slate-800 border border-slate-700 px-3 py-2 text-sm text-white focus:outline-none focus:border-teal-500"
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-4 text-xs text-slate-300">
            <span className="text-slate-400">允许注入扩展：</span>
            {(['mcp', 'sandbox', 'compute'] as ExtensionKind[]).map((k) => (
              <label key={k} className="inline-flex items-center gap-1.5 cursor-pointer">
                <input
                  type="checkbox"
                  checked={allowedExt.includes(k)}
                  onChange={() => toggleExt(k)}
                  className="accent-teal-500"
                />
                <span className="uppercase">{k}</span>
              </label>
            ))}
          </div>

          <button
            type="submit"
            className="px-4 py-2 rounded-lg bg-teal-600 hover:bg-teal-500 text-white text-sm font-medium inline-flex items-center gap-1.5"
          >
            <Plus className="w-4 h-4" /> 创建 Agent Key
          </button>
        </div>
      </form>

      {/* One-time Plaintext Key Reveal */}
      {createdKey && (
        <div className="bg-emerald-950/50 border border-emerald-500/40 rounded-xl p-5 space-y-3">
          <div className="text-sm font-semibold text-emerald-300">
            新密钥已生成（请立即复制保存，关闭后无法再次查看明文）
          </div>
          <div className="flex items-center gap-2">
            <code className="flex-1 px-3 py-2 rounded-lg bg-slate-950 text-emerald-300 text-xs font-mono break-all">
              {createdKey.plaintext_key}
            </code>
            <button
              onClick={() => copyText(createdKey.plaintext_key)}
              className="px-3 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs inline-flex items-center gap-1"
            >
              {copied ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
              {copied ? '已复制' : '复制 Key'}
            </button>
          </div>
          <div className="text-xs text-slate-300">
            快速启动演示 Agent 命令：
            <code className="block mt-1 px-3 py-2 rounded bg-slate-950 text-slate-200 font-mono text-[11px] break-all">
              python3 examples/demo_agent.py --server http://127.0.0.1:8000 --key {createdKey.plaintext_key}
            </code>
          </div>
        </div>
      )}

      {/* Key Table */}
      <div className="bg-slate-900 border border-slate-800 rounded-xl overflow-hidden">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-800/70 text-xs text-slate-400">
            <tr>
              <th className="px-4 py-3">名称 / 前缀</th>
              <th className="px-4 py-3">状态</th>
              <th className="px-4 py-3">扩展权限</th>
              <th className="px-4 py-3">最近心跳</th>
              <th className="px-4 py-3 text-right">操作</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800">
            {keys.map((k) => (
              <tr key={k.id} className="hover:bg-slate-800/30">
                <td className="px-4 py-3">
                  <div className="font-medium text-white">{k.name}</div>
                  <div className="text-xs text-slate-400 font-mono">{k.key_prefix}...</div>
                </td>
                <td className="px-4 py-3">
                  <div className="flex items-center gap-2 text-xs">
                    <span
                      className={`w-2 h-2 rounded-full ${
                        k.online ? 'bg-emerald-400' : 'bg-slate-500'
                      }`}
                    />
                    <span className={k.status === 'active' ? 'text-slate-200' : 'text-rose-400'}>
                      {k.status === 'revoked' ? '已吊销' : k.online ? '在线' : '离线'}
                    </span>
                  </div>
                </td>
                <td className="px-4 py-3">
                  <div className="flex gap-1.5">
                    {k.allowed_extensions.map((ext) => (
                      <span
                        key={ext}
                        className="px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-[11px] uppercase text-teal-300"
                      >
                        {ext}
                      </span>
                    ))}
                  </div>
                </td>
                <td className="px-4 py-3 text-xs text-slate-400">
                  {k.last_seen_at ? new Date(k.last_seen_at).toLocaleString() : '从未建联'}
                </td>
                <td className="px-4 py-3 text-right space-x-2">
                  <button
                    onClick={() => handleRotate(k.id)}
                    title="轮换密钥"
                    className="p-1.5 rounded bg-slate-800 hover:bg-slate-700 text-sky-400"
                  >
                    <RefreshCw className="w-3.5 h-3.5" />
                  </button>
                  {k.status === 'active' && (
                    <button
                      onClick={() => handleRevoke(k.id)}
                      title="吊销密钥"
                      className="p-1.5 rounded bg-slate-800 hover:bg-slate-700 text-amber-400"
                    >
                      <Ban className="w-3.5 h-3.5" />
                    </button>
                  )}
                  <button
                    onClick={() => handleDelete(k.id)}
                    title="删除"
                    className="p-1.5 rounded bg-slate-800 hover:bg-slate-700 text-rose-400"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </td>
              </tr>
            ))}
            {keys.length === 0 && (
              <tr>
                <td colSpan={5} className="px-4 py-8 text-center text-slate-500 text-xs">
                  尚未创建任何 Agent Key
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
