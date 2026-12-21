#!/usr/bin/env python3
"""On-demand stdio MCP runner for Serena (single-call or batch, zero background processes).

Usage:
  serena_cli.py --project /abs/path list-tools
  serena_cli.py --project /abs/path call <tool_name> '<json_args>'
  serena_cli.py --project /abs/path batch '<json_array_of_{tool,args}>'

At most --slots (env SERENA_SLOTS, default 2) Serena LSPs run at once on this machine;
extra calls wait for a free slot.

Environment overrides:
  SERENA_BIN       Direct path to a pre-installed `serena` binary (skips `uvx`)
  SERENA_UVX_BIN   Path to `uvx` binary (auto-discovered from PATH and common bin dirs)
  SERENA_PACKAGE   Package source passed to `uvx --from` (default: git+https://github.com/oraios/serena)
  SERENA_SLOTS     Default machine-wide max concurrent Serena LSPs (default: 2)
  SERENA_SLOT_DIR  Directory for lock files (default: <tmpdir>/code-review/serena-slots)
  SERENA_CMD_JSON  Optional JSON array overriding the full MCP server command (useful for custom wrappers/tests)
"""

import argparse
import json
import os
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX fallback
    fcntl = None

DEFAULT_SERENA_PACKAGE = "git+https://github.com/oraios/serena"


def default_slot_dir() -> str:
    return os.environ.get(
        "SERENA_SLOT_DIR",
        os.path.join(tempfile.gettempdir(), "code-review", "serena-slots"),
    )


def find_executable(name: str, env_var: str) -> str | None:
    explicit = os.environ.get(env_var)
    if explicit:
        return explicit if os.path.isfile(explicit) and os.access(explicit, os.X_OK) else None
    found = shutil.which(name)
    if found:
        return found
    home = os.path.expanduser("~")
    candidates = [
        os.path.join(home, ".local", "bin", name),
        os.path.join(home, ".cargo", "bin", name),
        os.path.join("/opt/homebrew/bin", name),
        os.path.join("/usr/local/bin", name),
    ]
    for path in candidates:
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


def resolve_server_command(project: str) -> list[str]:
    override = os.environ.get("SERENA_CMD_JSON")
    if override:
        parsed = json.loads(override)
        if not isinstance(parsed, list) or not all(isinstance(x, str) for x in parsed) or not parsed:
            raise ValueError("SERENA_CMD_JSON must be a non-empty JSON array of strings")
        return parsed

    serena_bin = find_executable("serena", "SERENA_BIN")
    if serena_bin:
        return [
            serena_bin,
            "start-mcp-server",
            "--context",
            "agent",
            "--agent-interface",
            "tools",
            "--headless",
            "--project",
            project,
        ]

    uvx_bin = find_executable("uvx", "SERENA_UVX_BIN")
    if not uvx_bin:
        raise FileNotFoundError(
            "Neither `serena` nor `uvx` was found. Install uv (https://docs.astral.sh/uv/) "
            "or set SERENA_BIN / SERENA_UVX_BIN."
        )

    package = os.environ.get("SERENA_PACKAGE", DEFAULT_SERENA_PACKAGE)
    return [
        uvx_bin,
        "--from",
        package,
        "serena",
        "start-mcp-server",
        "--context",
        "agent",
        "--agent-interface",
        "tools",
        "--headless",
        "--project",
        project,
    ]


class _NoopSlot:
    def close(self) -> None:
        pass


def acquire_slot(slots: int, wait: float, slot_dir: str | None = None):
    """Hold one of `slots` machine-wide lock files; released automatically when the process exits."""
    if fcntl is None:  # pragma: no cover - non-POSIX fallback
        return _NoopSlot()
    lock_dir = slot_dir or default_slot_dir()
    os.makedirs(lock_dir, exist_ok=True)
    deadline = time.monotonic() + wait
    while True:
        for i in range(slots):
            fh = open(os.path.join(lock_dir, f"slot-{i}.lock"), "a")
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return fh
            except BlockingIOError:
                fh.close()
        if time.monotonic() >= deadline:
            raise TimeoutError(f"all {slots} serena slots busy for {wait:.0f}s")
        time.sleep(min(2.0, max(0.05, deadline - time.monotonic())))


def _pgid_alive(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def kill_proc_group(proc: subprocess.Popen) -> None:
    if proc.poll() is None:
        try:
            if proc.stdin and not proc.stdin.closed:
                proc.stdin.close()
        except Exception:
            pass
        deadline = time.monotonic() + 2.0
        while proc.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)

    # Even if the parent exited cleanly on stdin EOF, sweep the entire session process group
    # so no orphaned language-server child process can survive.
    if hasattr(os, "killpg"):
        if _pgid_alive(proc.pid):
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            deadline = time.monotonic() + 3.0
            while _pgid_alive(proc.pid) and time.monotonic() < deadline:
                if proc.poll() is None:
                    try:
                        proc.wait(timeout=0.05)
                    except subprocess.TimeoutExpired:
                        pass
                else:
                    time.sleep(0.05)
            if _pgid_alive(proc.pid):
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
    elif proc.poll() is None:
        try:
            proc.terminate()
            proc.wait(timeout=3.0)
        except Exception:
            try:
                proc.kill()
            except ProcessLookupError:
                pass

    try:
        proc.wait(timeout=2)
    except Exception:
        pass


def read_response(proc: subprocess.Popen, expected_id: int, timeout: float) -> dict:
    deadline = time.monotonic() + timeout
    fd = proc.stdout.fileno()
    buf = b""
    while time.monotonic() < deadline:
        remaining = max(0.05, deadline - time.monotonic())
        ready, _, _ = select.select([fd], [], [], remaining)
        if not ready:
            if proc.poll() is not None:
                raise RuntimeError(f"serena exited prematurely with code {proc.returncode}")
            continue
        chunk = os.read(fd, 65536)
        if not chunk:
            raise RuntimeError(f"serena closed stdout (rc={proc.poll()})")
        buf += chunk
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            text = line.decode("utf-8", errors="replace").strip()
            if not text:
                continue
            try:
                msg = json.loads(text)
            except json.JSONDecodeError:
                continue
            if msg.get("id") == expected_id:
                return msg
    raise TimeoutError(f"Timed out waiting for MCP response id={expected_id} after {timeout}s")


def send(proc: subprocess.Popen, payload: dict) -> None:
    proc.stdin.write((json.dumps(payload) + "\n").encode("utf-8"))
    proc.stdin.flush()


def read_stderr_tail(err_log, limit: int = 1000) -> str:
    err_log.flush()
    size = os.fstat(err_log.fileno()).st_size
    err_log.seek(max(0, size - limit * 4))
    return err_log.read().decode("utf-8", errors="replace")[-limit:]


def main() -> int:
    ap = argparse.ArgumentParser(description="On-demand CLI bridge to Serena LSP tools")
    ap.add_argument("--project", required=True, help="Absolute path to repository/worktree root")
    ap.add_argument("--timeout", type=float, default=90.0, help="Per-call timeout in seconds")
    ap.add_argument(
        "--slots",
        type=int,
        default=int(os.environ.get("SERENA_SLOTS", "2")),
        help="Max Serena LSPs running at once on this machine",
    )
    ap.add_argument("--slot-wait", type=float, default=1800.0, help="Seconds to wait for a free slot")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list-tools")

    p_call = sub.add_parser("call")
    p_call.add_argument("tool")
    p_call.add_argument("args", nargs="?", default="{}")

    p_batch = sub.add_parser("batch")
    p_batch.add_argument("spec", help="JSON array of {tool, args} objects, or '-' for stdin")

    ns = ap.parse_args()
    project = os.path.abspath(ns.project)

    try:
        cmd = resolve_server_command(project)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1

    try:
        slot = acquire_slot(max(1, ns.slots), ns.slot_wait)
    except TimeoutError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1

    # stderr goes to an unlinked temp file rather than a pipe: nobody reads stderr while waiting
    # for JSON-RPC responses, so a full 64 KB pipe buffer would block Serena mid-call.
    err_log = tempfile.TemporaryFile()
    proc = None
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=project,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=err_log,
            start_new_session=True,
        )

        send(
            proc,
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "serena_cli", "version": "1.0"},
                },
            },
        )
        init_resp = read_response(proc, 1, ns.timeout)
        if "error" in init_resp:
            print(json.dumps(init_resp, ensure_ascii=False), file=sys.stderr)
            return 1

        send(proc, {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})

        if ns.cmd == "list-tools":
            send(proc, {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
            resp = read_response(proc, 2, ns.timeout)
            tools = [
                {"name": t["name"], "description": t.get("description", "").splitlines()[0]}
                for t in resp.get("result", {}).get("tools", [])
            ]
            print(json.dumps(tools, ensure_ascii=False, indent=2))
            return 0

        if ns.cmd == "call":
            args = json.loads(ns.args)
            send(
                proc,
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": ns.tool, "arguments": args},
                },
            )
            resp = read_response(proc, 2, ns.timeout)
            print(json.dumps(resp.get("result", resp), ensure_ascii=False, indent=2))
            return 0 if "error" not in resp else 1

        raw = sys.stdin.read() if ns.spec == "-" else ns.spec
        items = json.loads(raw)
        results = []
        req_id = 2
        for item in items:
            send(
                proc,
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "method": "tools/call",
                    "params": {"name": item["tool"], "arguments": item.get("args", {})},
                },
            )
            resp = read_response(proc, req_id, ns.timeout)
            results.append({"tool": item["tool"], "result": resp.get("result", resp)})
            req_id += 1
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        err_tail = ""
        try:
            if proc is not None:
                kill_proc_group(proc)
            err_tail = read_stderr_tail(err_log, limit=1000)
        except Exception:
            pass
        print(json.dumps({"error": str(exc), "stderr_tail": err_tail}, ensure_ascii=False), file=sys.stderr)
        return 1
    finally:
        if proc is not None:
            kill_proc_group(proc)
        err_log.close()
        slot.close()


if __name__ == "__main__":
    sys.exit(main())
