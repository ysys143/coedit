#!/usr/bin/env python3
"""Reactive inbox watcher with heartbeat and host/server-bound lifecycle."""

import argparse
import json
import os
import pathlib
import signal
import sys
import time

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from coedit_lib import atomic_write, load_json_file, now_iso, pid_alive, resolve_owner_pid


def write_heartbeat(
    hb_path: pathlib.Path,
    status: str,
    interval: float,
    heartbeat_interval: float,
    owner_pid: int | None = None,
    server_pid: int | None = None,
) -> None:
    payload = {
        "pid": os.getpid(),
        "status": status,
        "ts_epoch": round(time.time(), 3),
        "ts": now_iso(),
        "interval": interval,
        "heartbeat_interval": heartbeat_interval,
        "owner_pid": owner_pid,
        "server_pid": server_pid,
    }
    atomic_write(hb_path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def read_server_pid(server_pid_path: pathlib.Path) -> int | None:
    if not server_pid_path.exists():
        return None
    data = load_json_file(server_pid_path, {})
    if isinstance(data, dict):
        pid = data.get("pid")
        if isinstance(pid, int) and pid > 1:
            return pid
    return None


def main():
    ap = argparse.ArgumentParser(description="Watch coedit inbox_queue.json for user asks")
    ap.add_argument("--session-dir", required=True)
    ap.add_argument("--interval", type=float, default=0.35)
    ap.add_argument(
        "--heartbeat-interval",
        type=float,
        default=2.0,
        help="Seconds between watcher.heartbeat refreshes (ignored with --once)",
    )
    ap.add_argument(
        "--owner-pid",
        type=int,
        default=-1,
        help="Host CLI PID to bind lifecycle to (-1=auto-detect host CLI, 0=disabled)",
    )
    ap.add_argument(
        "--no-server-bind",
        action="store_true",
        help="Do not exit automatically when session server.pid stops",
    )
    ap.add_argument("--once", action="store_true", help="Check once and print current pending asks")
    args = ap.parse_args()

    sess_dir = pathlib.Path(args.session_dir).resolve()
    queue_path = sess_dir / "inbox_queue.json"
    hb_path = sess_dir / "watcher.heartbeat"
    server_pid_path = sess_dir / "server.pid"

    if args.once:
        if queue_path.exists():
            try:
                q = json.loads(queue_path.read_text(encoding="utf-8"))
                if isinstance(q, list) and len(q) > 0:
                    print(json.dumps({"pending_asks": q}, ensure_ascii=False, indent=2), flush=True)
                    raise SystemExit(0)
            except json.JSONDecodeError:
                pass
        print(json.dumps({"pending_asks": []}, ensure_ascii=False), flush=True)
        raise SystemExit(0)

    hb_interval = max(0.1, float(args.heartbeat_interval))
    owner_pid = resolve_owner_pid(args.owner_pid)
    bound_server_pid: int | None = None
    dispatched = False
    stopped = False

    def mark_stopped(*_args):
        nonlocal stopped
        if not stopped and not dispatched:
            stopped = True
            try:
                write_heartbeat(hb_path, "stopped", args.interval, hb_interval, owner_pid, bound_server_pid)
            except OSError:
                pass
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, mark_stopped)
    signal.signal(signal.SIGINT, mark_stopped)

    last_hb = 0.0
    try:
        while True:
            # 1. Check owner host CLI liveness
            if owner_pid and not pid_alive(owner_pid):
                stopped = True
                write_heartbeat(hb_path, "stopped", args.interval, hb_interval, owner_pid, bound_server_pid)
                print(
                    json.dumps(
                        {"pending_asks": [], "shutdown_reason": "owner_exited", "owner_pid": owner_pid},
                        ensure_ascii=False,
                    ),
                    flush=True,
                )
                raise SystemExit(0)

            # 2. Bind to and track session workbench server liveness
            if not args.no_server_bind:
                cur_srv_pid = read_server_pid(server_pid_path)
                if cur_srv_pid is not None and pid_alive(cur_srv_pid):
                    bound_server_pid = cur_srv_pid
                elif bound_server_pid is not None:
                    stopped = True
                    write_heartbeat(hb_path, "stopped", args.interval, hb_interval, owner_pid, bound_server_pid)
                    print(
                        json.dumps(
                            {"pending_asks": [], "shutdown_reason": "server_stopped", "server_pid": bound_server_pid},
                            ensure_ascii=False,
                        ),
                        flush=True,
                    )
                    raise SystemExit(0)

            # 3. Refresh watcher heartbeat
            now_mono = time.monotonic()
            if now_mono - last_hb >= hb_interval:
                write_heartbeat(hb_path, "watching", args.interval, hb_interval, owner_pid, bound_server_pid)
                last_hb = now_mono

            # 4. Check pending inbox queue
            if queue_path.exists():
                try:
                    q = json.loads(queue_path.read_text(encoding="utf-8"))
                    if isinstance(q, list) and len(q) > 0:
                        dispatched = True
                        write_heartbeat(hb_path, "processing", args.interval, hb_interval, owner_pid, bound_server_pid)
                        print(json.dumps({"pending_asks": q}, ensure_ascii=False, indent=2), flush=True)
                        raise SystemExit(0)
                except json.JSONDecodeError:
                    pass
            time.sleep(args.interval)
    finally:
        if not dispatched and not stopped:
            try:
                write_heartbeat(hb_path, "stopped", args.interval, hb_interval, owner_pid, bound_server_pid)
            except OSError:
                pass


if __name__ == "__main__":
    main()
