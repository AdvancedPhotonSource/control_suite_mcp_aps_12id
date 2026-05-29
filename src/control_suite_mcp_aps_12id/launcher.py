from __future__ import annotations

import argparse
import shutil
import signal
import subprocess
import sys
import time

from .config import load_config
from .zmq_client import WorkerClient


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Launch APS 12-ID worker and MCP frontend.")
    parser.add_argument("--config", help="Path to a YAML configuration file.")
    parser.add_argument("--worker-endpoint", help="ZMQ endpoint for worker/frontend traffic.")
    parser.add_argument("--worker-startup-timeout-s", type=float, help="Seconds to wait for worker health.")
    parser.add_argument("--request-timeout-ms", type=int, help="Worker request timeout in milliseconds.")
    parser.add_argument("--mcp-host", help="MCP HTTP bind host.")
    parser.add_argument("--mcp-port", type=int, help="MCP HTTP bind port.")
    parser.add_argument("--mcp-path", help="MCP HTTP path.")
    return parser


def wait_for_worker(endpoint: str, timeout_s: float, request_timeout_ms: int) -> None:
    client = WorkerClient(endpoint, min(request_timeout_ms, 1000))
    deadline = time.monotonic() + timeout_s
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            result = client.request("health")
            if result == {"status": "ok"}:
                return
        except Exception as exc:
            last_error = exc
        time.sleep(0.1)
    raise TimeoutError(f"Worker did not become healthy at {endpoint}: {last_error}")


def terminate_processes(processes: list[subprocess.Popen[bytes]], timeout_s: float) -> None:
    for process in processes:
        if process.poll() is None:
            process.terminate()
    deadline = time.monotonic() + timeout_s
    for process in processes:
        remaining = max(0.0, deadline - time.monotonic())
        try:
            process.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            process.kill()
    for process in processes:
        process.wait()


def main() -> int:
    args = build_parser().parse_args()
    config = load_config(args.config)

    worker_endpoint = args.worker_endpoint or config["worker"]["endpoint"]
    startup_timeout_s = (
        args.worker_startup_timeout_s or config["launcher"]["worker_startup_timeout_s"]
    )
    shutdown_timeout_s = float(config["launcher"]["shutdown_timeout_s"])
    request_timeout_ms = args.request_timeout_ms or int(config["worker"]["request_timeout_ms"])
    mcp_host = args.mcp_host or config["mcp"]["host"]
    mcp_port = args.mcp_port or int(config["mcp"]["port"])
    mcp_path = args.mcp_path or config["mcp"]["path"]

    worker_script = shutil.which("aps-12id-worker")
    mcp_script = shutil.which("aps-12id-mcp")
    if worker_script is None or mcp_script is None:
        raise RuntimeError("Could not resolve aps-12id-worker and aps-12id-mcp from PATH.")

    worker_cmd = [worker_script, "--bind", worker_endpoint]
    mcp_cmd = [
        mcp_script,
        "--worker",
        worker_endpoint,
        "--timeout-ms",
        str(request_timeout_ms),
        "--host",
        str(mcp_host),
        "--port",
        str(mcp_port),
        "--path",
        str(mcp_path),
    ]
    if args.config:
        worker_cmd.extend(["--config", args.config])
        mcp_cmd.extend(["--config", args.config])

    processes: list[subprocess.Popen[bytes]] = []
    shutting_down = False

    def handle_signal(signum: int, _frame: object) -> None:
        nonlocal shutting_down
        shutting_down = True
        terminate_processes(processes, shutdown_timeout_s)
        raise SystemExit(128 + signum)

    previous_sigint = signal.signal(signal.SIGINT, handle_signal)
    previous_sigterm = signal.signal(signal.SIGTERM, handle_signal)
    try:
        worker_process = subprocess.Popen(worker_cmd)
        processes.append(worker_process)
        wait_for_worker(worker_endpoint, float(startup_timeout_s), request_timeout_ms)

        mcp_process = subprocess.Popen(mcp_cmd)
        processes.append(mcp_process)

        while True:
            for process in processes:
                returncode = process.poll()
                if returncode is not None:
                    if not shutting_down:
                        terminate_processes(processes, shutdown_timeout_s)
                    return returncode
            time.sleep(0.5)
    finally:
        signal.signal(signal.SIGINT, previous_sigint)
        signal.signal(signal.SIGTERM, previous_sigterm)
        if processes and not shutting_down:
            terminate_processes(processes, shutdown_timeout_s)


if __name__ == "__main__":
    sys.exit(main())
