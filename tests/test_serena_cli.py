#!/usr/bin/env python3
"""Unit tests for skills/code-review/scripts/serena_cli.py using mock MCP stdio servers."""

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SERENA_CLI = REPO_ROOT / "skills" / "code-review" / "scripts" / "serena_cli.py"

MOCK_MCP_SERVER = textwrap.dedent(
    """\
    import json, os, subprocess, sys, time

    mode = os.environ.get("MOCK_MODE", "ok")
    hold = float(os.environ.get("MOCK_HOLD", "0"))
    pid_file = os.environ.get("MOCK_CHILD_PID_FILE", "")
    marker_file = os.environ.get("MOCK_START_MARKER", "")

    if marker_file:
        with open(marker_file, "a") as f:
            f.write(f"{time.monotonic():.6f}\\n")

    child = None
    if mode == "spawn_child":
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        if pid_file:
            with open(pid_file, "w") as f:
                f.write(str(child.pid))

    if mode == "noisy_ok":
        sys.stderr.write("NOISE_HEAD_" + ("x" * (1024 * 1024)) + "_NOISE_TAIL\\n")
        sys.stderr.flush()

    if mode == "noisy_crash":
        sys.stderr.write("START_MARKER_" + ("y" * (1024 * 1024)) + "_FINAL_ERROR_TAIL_987654321\\n")
        sys.stderr.flush()
        sys.exit(2)

    if mode == "simple_crash":
        sys.stderr.write("fatal: mock lsp failed to initialize\\n")
        sys.stderr.flush()
        sys.exit(3)

    if hold > 0:
        time.sleep(hold)

    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        msg = json.loads(raw)
        method = msg.get("method")
        req_id = msg.get("id")
        if method == "initialize":
            out = {"jsonrpc": "2.0", "id": req_id, "result": {"serverInfo": {"name": "mock"}}}
        elif method == "tools/list":
            out = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "tools": [
                        {"name": "get_symbols_overview", "description": "List symbols\\nMore details"},
                        {"name": "find_referencing_symbols", "description": "Find callers"},
                    ]
                },
            }
        elif method == "tools/call":
            params = msg.get("params", {})
            out = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"echo_tool": params.get("name"), "echo_args": params.get("arguments")},
            }
        else:
            continue
        sys.stdout.write(json.dumps(out) + "\\n")
        sys.stdout.flush()
    """
)


class SerenaCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmpdir.name)
        self.mock_script = self.root / "mock_mcp.py"
        self.mock_script.write_text(MOCK_MCP_SERVER, encoding="utf-8")
        self.slot_dir = self.root / "slots"

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def base_env(self, **extra: str) -> dict[str, str]:
        env = os.environ.copy()
        env["SERENA_CMD_JSON"] = json.dumps([sys.executable, str(self.mock_script)])
        env["SERENA_SLOT_DIR"] = str(self.slot_dir)
        env.update(extra)
        return env

    def run_cli(self, args: list[str], env: dict[str, str], stdin: str | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SERENA_CLI), "--project", str(self.root), *args],
            env=env,
            input=stdin,
            capture_output=True,
            text=True,
            timeout=20,
        )

    def test_list_tools_call_and_batch(self) -> None:
        env = self.base_env(MOCK_MODE="ok")

        res_list = self.run_cli(["list-tools"], env)
        self.assertEqual(res_list.returncode, 0, res_list.stderr)
        tools = json.loads(res_list.stdout)
        self.assertEqual([t["name"] for t in tools], ["get_symbols_overview", "find_referencing_symbols"])
        self.assertEqual(tools[0]["description"], "List symbols")

        res_call = self.run_cli(["call", "get_symbols_overview", '{"relative_path":"src/lib.rs"}'], env)
        self.assertEqual(res_call.returncode, 0, res_call.stderr)
        body = json.loads(res_call.stdout)
        self.assertEqual(body["echo_tool"], "get_symbols_overview")
        self.assertEqual(body["echo_args"], {"relative_path": "src/lib.rs"})

        batch_spec = json.dumps(
            [
                {"tool": "get_symbols_overview", "args": {"relative_path": "a.rs"}},
                {"tool": "find_referencing_symbols", "args": {"name_path": "foo"}},
            ]
        )
        res_batch = self.run_cli(["batch", "-"], env, stdin=batch_spec)
        self.assertEqual(res_batch.returncode, 0, res_batch.stderr)
        results = json.loads(res_batch.stdout)
        self.assertEqual(len(results), 2)
        self.assertEqual(results[1]["result"]["echo_tool"], "find_referencing_symbols")

    def test_large_stderr_does_not_deadlock(self) -> None:
        env = self.base_env(MOCK_MODE="noisy_ok")
        t0 = time.monotonic()
        res = self.run_cli(["--timeout", "10", "list-tools"], env)
        elapsed = time.monotonic() - t0
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertLess(elapsed, 5.0, f"unexpectedly slow ({elapsed:.2f}s), stderr pipe may be blocking")

    def test_noisy_crash_preserves_stderr_tail_and_bounds_size(self) -> None:
        env = self.base_env(MOCK_MODE="noisy_crash")
        res = self.run_cli(["--timeout", "10", "list-tools"], env)
        self.assertNotEqual(res.returncode, 0)
        err = json.loads(res.stderr)
        self.assertIn("_FINAL_ERROR_TAIL_987654321", err["stderr_tail"])
        self.assertNotIn("START_MARKER_", err["stderr_tail"])
        self.assertLessEqual(len(err["stderr_tail"]), 1000)

    def test_simple_crash_preserves_stderr(self) -> None:
        env = self.base_env(MOCK_MODE="simple_crash")
        res = self.run_cli(["--timeout", "10", "list-tools"], env)
        self.assertNotEqual(res.returncode, 0)
        err = json.loads(res.stderr)
        self.assertIn("mock lsp failed to initialize", err["stderr_tail"])

    def test_slot_limit_queues_third_worker_and_times_out_when_full(self) -> None:
        if os.name != "posix":
            self.skipTest("fcntl slot locks require POSIX")
        env_hold = self.base_env(MOCK_MODE="ok", MOCK_HOLD="1.2")
        p1 = subprocess.Popen(
            [sys.executable, str(SERENA_CLI), "--project", str(self.root), "--slots", "2", "list-tools"],
            env=env_hold,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        p2 = subprocess.Popen(
            [sys.executable, str(SERENA_CLI), "--project", str(self.root), "--slots", "2", "list-tools"],
            env=env_hold,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            time.sleep(0.25)
            # With both slots held, a caller with tiny --slot-wait must fail with timeout.
            res_busy = self.run_cli(["--slots", "2", "--slot-wait", "0.2", "list-tools"], self.base_env(MOCK_MODE="ok"))
            self.assertNotEqual(res_busy.returncode, 0)
            self.assertIn("slots busy", res_busy.stderr)

            # A caller willing to wait must succeed as soon as a slot frees up.
            t0 = time.monotonic()
            res_wait = self.run_cli(["--slots", "2", "--slot-wait", "10", "list-tools"], self.base_env(MOCK_MODE="ok"))
            elapsed = time.monotonic() - t0
            self.assertEqual(res_wait.returncode, 0, res_wait.stderr)
            self.assertGreaterEqual(elapsed, 0.4)
        finally:
            p1.communicate(timeout=10)
            p2.communicate(timeout=10)
        self.assertEqual(p1.returncode, 0)
        self.assertEqual(p2.returncode, 0)

    def test_process_group_cleanup_kills_child_processes(self) -> None:
        if os.name != "posix":
            self.skipTest("process group checks require POSIX")
        pid_file = self.root / "child.pid"
        env = self.base_env(MOCK_MODE="spawn_child", MOCK_CHILD_PID_FILE=str(pid_file))
        res = self.run_cli(["--timeout", "10", "list-tools"], env)
        self.assertEqual(res.returncode, 0, res.stderr)
        child_pid = int(pid_file.read_text(encoding="utf-8").strip())
        # Give the OS a moment to reap the terminated process group.
        alive = True
        for _ in range(30):
            try:
                os.kill(child_pid, 0)
            except ProcessLookupError:
                alive = False
                break
            time.sleep(0.05)
        self.assertFalse(alive, f"child process {child_pid} leaked after serena_cli exited")

    def test_missing_executable_reports_clean_json_error(self) -> None:
        env = os.environ.copy()
        env.pop("SERENA_CMD_JSON", None)
        env["SERENA_BIN"] = "/nonexistent/serena"
        env["SERENA_UVX_BIN"] = "/nonexistent/uvx"
        env["PATH"] = ""
        res = self.run_cli(["list-tools"], env)
        self.assertNotEqual(res.returncode, 0)
        err = json.loads(res.stderr)
        self.assertIn("Neither `serena` nor `uvx` was found", err["error"])


if __name__ == "__main__":
    unittest.main()
