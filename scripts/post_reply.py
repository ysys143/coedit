#!/usr/bin/env python3
"""Post a host CLI reply (+ optional proposed_text) back into a coedit session."""

import argparse
import json
import pathlib
import sys

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from coedit_lib import atomic_write, file_lock, load_json_file, now_iso
from serve_workbench import export_notes_md, load_state


def main():
    ap = argparse.ArgumentParser(description="Post agent reply back to coedit workbench")
    ap.add_argument("--session-dir", required=True)
    ap.add_argument("--req-id", required=True)
    ap.add_argument("--key", required=True)
    ap.add_argument("--reply", default="")
    ap.add_argument("--reply-file", default="")
    ap.add_argument("--proposed", default="")
    ap.add_argument("--proposed-file", default="")
    args = ap.parse_args()

    reply_text = pathlib.Path(args.reply_file).read_text(encoding="utf-8").strip() if args.reply_file else args.reply.strip()
    proposed_text = pathlib.Path(args.proposed_file).read_text(encoding="utf-8").strip() if args.proposed_file else args.proposed.strip()
    if not reply_text:
        print("Error: --reply or --reply-file is required", file=sys.stderr)
        sys.exit(1)

    sess_dir = pathlib.Path(args.session_dir).resolve()
    state_path = sess_dir / "state.json"
    notes_path = sess_dir / "notes.md"
    queue_path = sess_dir / "inbox_queue.json"
    lock_path = sess_dir / "state.lock"
    meta = load_json_file(sess_dir / "session_meta.json", {})
    title = meta.get("title", "coedit")

    ts = now_iso()
    with file_lock(lock_path):
        st = load_state(state_path)
        th = st.setdefault("threads", {}).setdefault(args.key, {"messages": []})
        th.setdefault("messages", []).append(
            {
                "role": "agent",
                "text": reply_text,
                "proposed_text": proposed_text,
                "ts": ts,
            }
        )
        th["pending"] = False
        if th.get("pending_req_id") == args.req_id:
            th["pending_req_id"] = None
        th["updated_at"] = ts
        st["updated_at"] = ts
        atomic_write(state_path, json.dumps(st, ensure_ascii=False, indent=2))
        export_notes_md(st, notes_path, title)

        q = load_json_file(queue_path, [])
        q = [item for item in q if item.get("req_id") != args.req_id] if isinstance(q, list) else []
        atomic_write(queue_path, json.dumps(q, ensure_ascii=False, indent=2))

    print(f"Posted reply to {args.key} (req_id={args.req_id}) at {ts}")


if __name__ == "__main__":
    main()
