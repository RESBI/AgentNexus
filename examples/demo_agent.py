"""
AgentNexus Demo Agent
---------------------
A zero-external-API-key demonstration agent that connects to AgentNexus Central Server
using an Agent Key, streams text tokens in real time, and generates real PNG images
and ZIP archives on demand.

Usage:
    python examples/demo_agent.py --server http://localhost:8000 --key an_live_xxx
"""

import argparse
import asyncio
import io
import json
import logging
import struct
import sys
import zipfile
import zlib
from pathlib import Path

# Allow running directly from repo root without pip install -e agent_sdk
REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "agent_sdk"))

from agent_nexus_sdk import AgentClient, TaskContext  # noqa: E402

logging.basicConfig(level=logging.INFO, format="[%(asctime)s] %(levelname)s %(message)s")


def make_demo_png(width: int = 320, height: int = 180) -> bytes:
    """Generate a valid gradient PNG image using Python stdlib only (no Pillow required)."""
    raw_rows = bytearray()
    for y in range(height):
        raw_rows.append(0)  # PNG filter type 0
        for x in range(width):
            r = int(24 + (x / width) * 30)
            g = int(54 + (y / height) * 110)
            b = int(97 + ((x + y) / (width + height)) * 110)
            # Draw simple white bar chart bars
            if 40 <= x <= 80 and y >= 70:
                r, g, b = 240, 248, 255
            elif 110 <= x <= 150 and y >= 45:
                r, g, b = 45, 212, 191
            elif 180 <= x <= 220 and y >= 95:
                r, g, b = 251, 191, 36
            elif 250 <= x <= 290 and y >= 30:
                r, g, b = 96, 165, 250
            raw_rows.extend((r, g, b))

    def png_chunk(chunk_type: bytes, data: bytes) -> bytes:
        chunk = chunk_type + data
        return struct.pack("!I", len(data)) + chunk + struct.pack("!I", zlib.crc32(chunk) & 0xFFFFFFFF)

    ihdr = struct.pack("!IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(raw_rows), level=6)
    return b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", ihdr) + png_chunk(b"IDAT", idat) + png_chunk(b"IEND", b"")


def make_demo_zip(prompt: str, extensions: dict) -> bytes:
    """Create a real in-memory ZIP archive containing a report and metadata JSON."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "report.md",
            f"# AgentNexus 任务产物报告\n\n- 原始指令：{prompt}\n- 状态：已完成\n",
        )
        zf.writestr(
            "extensions_context.json",
            json.dumps(extensions, ensure_ascii=False, indent=2),
        )
    return buf.getvalue()


def build_agent(server_url: str, api_key: str, name: str) -> AgentClient:
    agent = AgentClient(
        server_url=server_url,
        api_key=api_key,
        name=name,
        capabilities={
            "agent_type": "demo-multimodal",
            "supports_streaming": True,
            "supports_files": True,
            "commands": ["/chart", "/zip", "/all"],
        },
    )

    @agent.on_task
    async def handle_task(ctx: TaskContext) -> None:
        prompt = ctx.prompt.strip()
        lower = prompt.lower()
        want_img = any(k in lower for k in ("/chart", "/all", "图", "chart", "image", "png"))
        want_zip = any(k in lower for k in ("/zip", "/all", "压缩", "打包", "zip", "archive"))

        await ctx.emit_status("Agent 已接收任务，正在流式生成响应...")
        intro = (
            f"已收到任务：`{prompt}`\n\n"
            f"- 输入附件数量：{len(ctx.input_attachments)}\n"
            f"- 注入扩展上下文：MCP={len(ctx.extensions.get('mcp', []))}, "
            f"Sandbox={len(ctx.extensions.get('sandbox', []))}, "
            f"Compute={len(ctx.extensions.get('compute', []))}\n\n"
        )
        for chunk in [intro[i : i + 12] for i in range(0, len(intro), 12)]:
            await ctx.emit_token(chunk)
            await asyncio.sleep(0.03)

        if want_img:
            await ctx.emit_status("正在渲染 PNG 柱状图...")
            png_bytes = make_demo_png()
            meta = await ctx.upload_bytes(png_bytes, "metrics_chart.png", "image/png")
            await ctx.emit_token(f"已生成可视化图表：`{meta['original_name']}` ({meta['size_bytes']} bytes)。\n")

        if want_zip:
            await ctx.emit_status("正在打包 ZIP 产物归档...")
            zip_bytes = make_demo_zip(prompt, ctx.extensions)
            meta = await ctx.upload_bytes(zip_bytes, "task_artifacts.zip", "application/zip")
            await ctx.emit_token(f"已打包结果归档：`{meta['original_name']}` ({meta['size_bytes']} bytes)。\n")

        if not want_img and not want_zip:
            tip = "提示：在消息中包含 `/chart`、`图` 或 `/zip`、`压缩包`（或 `/all`），即可演示图片内联预览与 ZIP 压缩包回传。"
            for chunk in [tip[i : i + 14] for i in range(0, len(tip), 14)]:
                await ctx.emit_token(chunk)
                await asyncio.sleep(0.025)

    return agent


def main() -> None:
    parser = argparse.ArgumentParser(description="Run AgentNexus Demo Agent")
    parser.add_argument("--server", default="http://localhost:8000", help="AgentNexus server URL")
    parser.add_argument("--key", required=True, help="Agent API Key (an_live_...)")
    parser.add_argument("--name", default="demo-multimodal-agent", help="Display name of this agent")
    args = parser.parse_args()

    agent = build_agent(args.server, args.key, args.name)
    try:
        asyncio.run(agent.run_forever())
    except KeyboardInterrupt:
        logging.info("Demo agent stopped.")


if __name__ == "__main__":
    main()
