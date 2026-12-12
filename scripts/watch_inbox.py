#!/usr/bin/env python3
"""Reactive inbox watcher: exits immediately with pending workbench asks and maintains a heartbeat."""

import argparse
import json
import os
import pathlib
import signal
import sys
import time

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from coedit_lib import atomic_write, now_iso


def write_heartbeat(
    hb_path: pathlib.Path,
    status: str,
    interval: float,
    heartbeat_interval: float,
) -> None:
    payload = {
        "pid": os.getpid(),
        "status": status,
        "ts_epoch": round(time.time(), 3),
        "ts": now_iso(),
        "interval": interval,
        "heartbeat_interval": heartbeat_interval,
    }
    atomic_write(hb_path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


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
    ap.add_argument("--once", action="store_true", help="Check once and print current pending asks")
    args = ap.parse_args()

    sess_dir = pathlib.Path(args.session_dir).resolve()
    queue_path = sess_dir / "inbox_queue.json"
    hb_path = sess_dir / "watcher.heartbeat"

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
    dispatched = False
    stopped = False

    def mark_stopped(*_args):
        nonlocal stopped
        if not stopped and not dispatched:
            stopped = True
            try:
                write_heartbeat(hb_path, "stopped", args.interval, hb_interval)
            except OSError:
                pass
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, mark_stopped)
    signal.signal(signal.SIGINT, mark_stopped)

    last_hb = 0.0
    try:
        while True:
            now_mono = time.monotonic()
            if now_mono - last_hb >= hb_interval:
                write_heartbeat(hb_path, "watching", args.interval, hb_interval)
                last_hb = now_mono

            if queue_path.exists():
                try:
                    q = json.loads(queue_path.read_text(encoding="utf-8"))
                    if isinstance(q, list) and len(q) > 0:
                        dispatched = True
                        write_heartbeat(hb_path, "processing", args.interval, hb_interval)
                        print(json.dumps({"pending_asks": q}, ensure_ascii=False, indent=2), flush=True)
                        raise SystemExit(0)
                except json.JSONDecodeError:
                    pass
            time.sleep(args.interval)
    finally:
        if not dispatched and not stopped:
            try:
                write_heartbeat(hb_path, "stopped", args.interval, hb_interval)
            except OSError:
                pass


if __name__ == "__main__":
    main()
