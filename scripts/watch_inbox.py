#!/usr/bin/env python3
"""Reactive inbox watcher: exits immediately with pending workbench asks."""

import argparse
import json
import pathlib
import time


def main():
    ap = argparse.ArgumentParser(description="Watch coedit inbox_queue.json for user asks")
    ap.add_argument("--session-dir", required=True)
    ap.add_argument("--interval", type=float, default=0.35)
    ap.add_argument("--once", action="store_true", help="Check once and print current pending asks")
    args = ap.parse_args()

    queue_path = pathlib.Path(args.session_dir).resolve() / "inbox_queue.json"

    while True:
        if queue_path.exists():
            try:
                q = json.loads(queue_path.read_text(encoding="utf-8"))
                if isinstance(q, list) and len(q) > 0:
                    print(json.dumps({"pending_asks": q}, ensure_ascii=False, indent=2), flush=True)
                    raise SystemExit(0)
            except json.JSONDecodeError:
                pass
        if args.once:
            print(json.dumps({"pending_asks": []}, ensure_ascii=False), flush=True)
            raise SystemExit(0)
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
