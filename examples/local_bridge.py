"""
AgentNexus Local Bridge CLI
---------------------------
Hand this script directly to any local AI Agent (Claude Code, Cursor, Gemini CLI,
or custom local scripts) so it can listen to AgentNexus Central Server and handle
tasks locally via CLI commands or Stdio JSONL pipe.

Mode 1 — Daemon + Local CLI:
  # Terminal 1 (background listener):
  python3 examples/local_bridge.py daemon --server http://127.0.0.1:8000 --key an_live_xxx

  # Local Agent workflow:
  python3 examples/local_bridge.py wait --timeout 60
  python3 examples/local_bridge.py token <task_id> --delta "正在处理..."
  python3 examples/local_bridge.py reply <task_id> --text "处理完成！" --file chart.png --file out.zip

Mode 2 — Stdio JSONL Pipe:
  python3 examples/local_bridge.py stdio --server http://127.0.0.1:8000 --key an_live_xxx
"""

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "agent_sdk"))

from agent_nexus_sdk.bridge import (  # noqa: E402
    LocalBridgeDaemon,
    local_send_error,
    local_send_reply,
    local_send_status,
    local_send_token,
    local_wait_task,
    run_stdio_bridge,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="AgentNexus Local Bridge CLI (Daemon + Stdio)")
    sub = parser.add_subparsers(dest="command", required=True)

    # daemon
    p_daemon = sub.add_parser("daemon", help="Start background bridge listening to central server")
    p_daemon.add_argument("--server", default="http://127.0.0.1:8000", help="Central server URL")
    p_daemon.add_argument("--key", required=True, help="Agent API Key (an_live_...)")
    p_daemon.add_argument("--local-port", type=int, default=18765, help="Local IPC port (127.0.0.1)")
    p_daemon.add_argument("--workdir", default="./bridge_work", help="Directory for downloaded inbox files")
    p_daemon.add_argument("--name", default="local-bridge-agent", help="Display name of agent")

    # stdio
    p_stdio = sub.add_parser("stdio", help="Start Stdio JSONL pipe bridge")
    p_stdio.add_argument("--server", default="http://127.0.0.1:8000", help="Central server URL")
    p_stdio.add_argument("--key", required=True, help="Agent API Key (an_live_...)")
    p_stdio.add_argument("--workdir", default="./bridge_work", help="Directory for downloaded inbox files")

    # wait
    p_wait = sub.add_parser("wait", help="Block until the next task arrives from local bridge daemon")
    p_wait.add_argument("--local-port", type=int, default=18765)
    p_wait.add_argument("--timeout", type=float, default=60.0)

    # token
    p_tok = sub.add_parser("token", help="Stream a text token delta for an active task")
    p_tok.add_argument("task_id")
    p_tok.add_argument("--delta", required=True)
    p_tok.add_argument("--local-port", type=int, default=18765)

    # status
    p_st = sub.add_parser("status", help="Emit a progress status hint for an active task")
    p_st.add_argument("task_id")
    p_st.add_argument("--detail", required=True)
    p_st.add_argument("--local-port", type=int, default=18765)

    # reply
    p_rep = sub.add_parser("reply", help="Complete a task with final text and optional local files")
    p_rep.add_argument("task_id")
    p_rep.add_argument("--text", default="")
    p_rep.add_argument("--file", dest="files", action="append", default=[], help="Local file path (repeatable)")
    p_rep.add_argument("--local-port", type=int, default=18765)

    # error
    p_err = sub.add_parser("error", help="Fail an active task with an error message")
    p_err.add_argument("task_id")
    p_err.add_argument("--message", required=True)
    p_err.add_argument("--local-port", type=int, default=18765)

    args = parser.parse_args()

    if args.command == "daemon":
        logging.basicConfig(level=logging.INFO, format="[%(asctime)s] %(levelname)s %(message)s")
        daemon = LocalBridgeDaemon(
            server_url=args.server,
            api_key=args.key,
            local_port=args.local_port,
            workdir=args.workdir,
            name=args.name,
        )
        try:
            asyncio.run(daemon.run_forever())
        except KeyboardInterrupt:
            logging.info("Local Bridge daemon stopped.")
    elif args.command == "stdio":
        try:
            asyncio.run(run_stdio_bridge(args.server, args.key, workdir=args.workdir))
        except KeyboardInterrupt:
            pass
    elif args.command == "wait":
        task = local_wait_task(local_port=args.local_port, timeout=args.timeout)
        print(json.dumps({"task": task}, ensure_ascii=False, indent=2))
    elif args.command == "token":
        print(json.dumps(local_send_token(args.task_id, args.delta, local_port=args.local_port), ensure_ascii=False))
    elif args.command == "status":
        print(json.dumps(local_send_status(args.task_id, args.detail, local_port=args.local_port), ensure_ascii=False))
    elif args.command == "reply":
        print(
            json.dumps(
                local_send_reply(args.task_id, content=args.text, files=args.files, local_port=args.local_port),
                ensure_ascii=False,
            )
        )
    elif args.command == "error":
        print(json.dumps(local_send_error(args.task_id, args.message, local_port=args.local_port), ensure_ascii=False))


if __name__ == "__main__":
    main()
