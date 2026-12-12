#!/usr/bin/env python3
"""Session-scoped interactive HTTP server for coedit workbench."""

import argparse
import datetime
import json
import os
import pathlib
import signal
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from coedit_lib import (
    atomic_write,
    file_lock,
    load_effective_config,
    load_json_file,
    now_iso,
    pid_alive,
    resolve_owner_pid,
)


def load_state(state_path: pathlib.Path) -> dict:
    d = load_json_file(state_path, {})
    if not isinstance(d, dict):
        d = {}
    d.setdefault("sentences", {})
    d.setdefault("paragraphs", {})
    d.setdefault("annotations", {})
    d.setdefault("threads", {})
    return d


def apply_one_update(st: dict, kind: str, key: str, patch: dict, ts: str):
    bucket_map = {"sentence": "sentences", "paragraph": "paragraphs", "annotation": "annotations"}
    if kind not in bucket_map:
        raise ValueError(f"invalid kind: {kind}")
    bucket_name = bucket_map[kind]
    st.setdefault(bucket_name, {})
    cur = st[bucket_name].get(key, {})
    cur.update(patch)
    cur["updated_at"] = ts

    if bucket_name == "annotations":
        if not cur.get("resolved"):
            st[bucket_name].pop(key, None)
        else:
            st[bucket_name][key] = cur
    else:
        orig = cur.get("original", "")
        ed = cur.get("edited_text")
        has_edit = isinstance(ed, str) and ed != orig
        if not has_edit and not cur.get("checked") and not cur.get("concern") and not cur.get("concern_reason"):
            st[bucket_name].pop(key, None)
        else:
            st[bucket_name][key] = cur


def export_notes_md(state: dict, notes_path: pathlib.Path, title: str = "coedit"):
    lines = [
        f"# {title} 협업 편집·논의 기록",
        "",
        f"- **마지막 저장 시각:** {state.get('updated_at', '')}",
    ]
    concerns, edits, checks = [], [], []
    resolved = sorted([(k, v) for k, v in state.get("annotations", {}).items() if v.get("resolved")])
    threads = sorted([(k, v) for k, v in state.get("threads", {}).items() if v.get("messages")])

    for kind_label, bucket in [("문장", state.get("sentences", {})), ("문단", state.get("paragraphs", {}))]:
        for key, rec in sorted(bucket.items()):
            orig = rec.get("original", "")
            ed = rec.get("edited_text")
            has_edit = isinstance(ed, str) and ed != orig
            if rec.get("concern"):
                concerns.append((kind_label, key, rec, has_edit))
            if has_edit:
                edits.append((kind_label, key, rec))
            if rec.get("checked"):
                checks.append((kind_label, key, rec))

    lines.append(
        f"- **요약:** 논의 스레드 {len(threads)}건 · 고민 {len(concerns)}건 · "
        f"수정 {len(edits)}건 · 지적 해소 {len(resolved)}건 · 완료 체크 {len(checks)}건"
    )
    lines.append("")

    lines.append("## 1. 에이전트 논의 스레드")
    lines.append("")
    if not threads:
        lines.append("_아직 논의 스레드가 없습니다._")
        lines.append("")
    else:
        for idx, (key, th) in enumerate(threads, 1):
            lines.append(f"### {idx}. `{key}` ({th.get('section', '')})")
            lines.append(f"- **원문:** {th.get('original', '')}")
            for msg in th.get("messages", []):
                role = "사용자" if msg.get("role") == "user" else "에이전트"
                lines.append(f"- **{role} ({msg.get('ts', '')}):** {msg.get('text', '')}")
                if msg.get("proposed_text"):
                    lines.append(f"  - **제안 문장:** {msg['proposed_text']}")
            lines.append("")

    lines.append("## 2. 확정된 수정 내역")
    lines.append("")
    if not edits:
        lines.append("_아직 수정된 항목이 없습니다._")
        lines.append("")
    else:
        for idx, (kind_label, key, rec) in enumerate(edits, 1):
            chk = "완료" if rec.get("checked") else "진행 중"
            src = f" · 출처:{rec['applied_from']}" if rec.get("applied_from") else ""
            lines.append(f"### {idx}. `{key}` ({kind_label} · {rec.get('section', '')} · {chk}{src}) — {rec.get('updated_at', '')}")
            lines.append(f"- **원문:** {rec.get('original', '')}")
            lines.append(f"- **수정:** {rec.get('edited_text', '')}")
            lines.append("")

    lines.append("## 3. 해소된 모델 지적")
    lines.append("")
    if not resolved:
        lines.append("_해소 체크된 지적이 없습니다._")
    else:
        for aid, rec in resolved:
            src = f" (적용: {rec['applied_from']})" if rec.get("applied_from") else ""
            lines.append(f"- `{aid}` ({rec.get('loc', '')}){src} — {rec.get('title', '')}")
    lines.append("")

    atomic_write(notes_path, "\n".join(lines))


def read_watcher_status(
    sess_dir: pathlib.Path,
    stale_seconds: float = 6.0,
    processing_grace_seconds: float = 120.0,
) -> dict:
    hb_path = sess_dir / "watcher.heartbeat"
    if not hb_path.exists():
        return {
            "state": "disconnected",
            "alive": False,
            "age_seconds": None,
            "pid": None,
            "ts": "",
        }
    data = load_json_file(hb_path, {})
    if not isinstance(data, dict) or "ts_epoch" not in data:
        return {
            "state": "disconnected",
            "alive": False,
            "age_seconds": None,
            "pid": None,
            "ts": "",
        }
    raw_status = str(data.get("status", "")).strip()
    ts_epoch = float(data.get("ts_epoch", 0.0))
    age = max(0.0, time.time() - ts_epoch)
    hb_interval = float(data.get("heartbeat_interval", 2.0) or 2.0)
    pid = data.get("pid")
    ts = str(data.get("ts", ""))

    if raw_status == "stopped":
        return {
            "state": "disconnected",
            "alive": False,
            "age_seconds": round(age, 2),
            "pid": pid,
            "ts": ts,
        }
    if raw_status == "processing":
        alive = age <= processing_grace_seconds
        return {
            "state": "processing" if alive else "stale",
            "alive": alive,
            "age_seconds": round(age, 2),
            "pid": pid,
            "ts": ts,
        }
    effective_ttl = max(float(stale_seconds), hb_interval * 3.0)
    alive = raw_status == "watching" and age <= effective_ttl
    return {
        "state": "watching" if alive else "stale",
        "alive": alive,
        "age_seconds": round(age, 2),
        "pid": pid,
        "ts": ts,
    }


def make_handler(
    sess_dir: pathlib.Path,
    title: str,
    heartbeat_ttl: float = 6.0,
    processing_grace: float = 120.0,
    last_activity: list[float] | None = None,
    server_meta: dict | None = None,
):
    index_path = sess_dir / "web" / "index.html"
    state_path = sess_dir / "state.json"
    notes_path = sess_dir / "notes.md"
    queue_path = sess_dir / "inbox_queue.json"
    lock_path = sess_dir / "state.lock"
    srv_info = server_meta or {"pid": os.getpid(), "owner_pid": None, "idle_timeout": 0.0}

    def touch_activity() -> None:
        if last_activity is not None:
            last_activity[0] = time.monotonic()

    class CoeditHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            print(f"[{now_iso()}] {self.address_string()} {fmt % args}", flush=True)

        def send_json(self, code: int, obj: dict):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path == "/api/health":
                q = load_json_file(queue_path, [])
                pending_count = len(q) if isinstance(q, list) else 0
                self.send_json(
                    200,
                    {
                        "ok": True,
                        "watcher": read_watcher_status(sess_dir, heartbeat_ttl, processing_grace),
                        "pending_asks": pending_count,
                        "server": srv_info,
                    },
                )
                return

            touch_activity()
            if path in ("/", "/index.html"):
                if not index_path.exists():
                    self.send_error(404, "workbench index.html not found")
                    return
                body = index_path.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            if path == "/api/state":
                with file_lock(lock_path):
                    st = load_state(state_path)
                payload = dict(st)
                payload["watcher"] = read_watcher_status(sess_dir, heartbeat_ttl, processing_grace)
                self.send_json(200, payload)
                return

            if path == "/api/notes":
                with file_lock(lock_path):
                    if not notes_path.exists():
                        export_notes_md(load_state(state_path), notes_path, title)
                    body = notes_path.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/markdown; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            self.send_error(404, "Not found")

        def do_POST(self):
            touch_activity()
            path = self.path.split("?", 1)[0]
            try:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except Exception as exc:
                self.send_json(400, {"ok": False, "error": str(exc)})
                return

            if path in ("/api/update", "/api/batch"):
                try:
                    ts = now_iso()
                    ops = payload.get("ops") if path == "/api/batch" else [payload]
                    if not isinstance(ops, list) or not ops:
                        self.send_json(400, {"ok": False, "error": "empty ops"})
                        return
                    with file_lock(lock_path):
                        st = load_state(state_path)
                        for op in ops:
                            key = str(op.get("key", "")).strip()
                            if not key:
                                continue
                            apply_one_update(st, op.get("kind"), key, op.get("data") or {}, ts)
                        st["updated_at"] = ts
                        atomic_write(state_path, json.dumps(st, ensure_ascii=False, indent=2))
                        export_notes_md(st, notes_path, title)
                    self.send_json(200, {"ok": True, "saved_at": ts})
                except Exception as exc:
                    self.send_json(500, {"ok": False, "error": str(exc)})
                return

            if path == "/api/ask":
                key = str(payload.get("key", "")).strip()
                opinion = str(payload.get("opinion", "")).strip()
                if not key or not opinion:
                    self.send_json(400, {"ok": False, "error": "key and opinion required"})
                    return
                ts = now_iso()
                req_id = f"req_{int(datetime.datetime.now().timestamp() * 1000)}"
                with file_lock(lock_path):
                    st = load_state(state_path)
                    th = st.setdefault("threads", {}).setdefault(
                        key,
                        {
                            "kind": payload.get("kind", "sentence"),
                            "loc": payload.get("loc", ""),
                            "section": payload.get("section", ""),
                            "original": payload.get("original", ""),
                            "messages": [],
                        },
                    )
                    th["kind"] = payload.get("kind", th.get("kind", "sentence"))
                    th["loc"] = payload.get("loc", th.get("loc", ""))
                    th["section"] = payload.get("section", th.get("section", ""))
                    th["original"] = payload.get("original", th.get("original", ""))
                    th.setdefault("messages", []).append({"role": "user", "text": opinion, "ts": ts})
                    th["pending"] = True
                    th["pending_req_id"] = req_id
                    th["updated_at"] = ts

                    bucket_name = "sentences" if th["kind"] == "sentence" else "paragraphs"
                    u = st.setdefault(bucket_name, {}).get(key, {})
                    u.update(
                        {
                            "concern": True,
                            "concern_reason": opinion,
                            "loc": th["loc"],
                            "section": th["section"],
                            "original": th["original"],
                            "updated_at": ts,
                        }
                    )
                    st[bucket_name][key] = u
                    st["updated_at"] = ts
                    atomic_write(state_path, json.dumps(st, ensure_ascii=False, indent=2))
                    export_notes_md(st, notes_path, title)

                    queue = load_json_file(queue_path, [])
                    if not isinstance(queue, list):
                        queue = []
                    queue.append(
                        {
                            "req_id": req_id,
                            "ts": ts,
                            "key": key,
                            "kind": th["kind"],
                            "loc": th["loc"],
                            "section": th["section"],
                            "original": th["original"],
                            "current_text": payload.get("current_text", th["original"]),
                            "paragraph_text": payload.get("paragraph_text", th["original"]),
                            "critiques": payload.get("critiques", []),
                            "opinion": opinion,
                            "history": th["messages"][-6:],
                        }
                    )
                    atomic_write(queue_path, json.dumps(queue, ensure_ascii=False, indent=2))
                self.send_json(200, {"ok": True, "pending": True, "req_id": req_id, "saved_at": ts})
                return

            if path == "/api/thread/clear":
                key = str(payload.get("key", "")).strip()
                ts = now_iso()
                with file_lock(lock_path):
                    st = load_state(state_path)
                    st.setdefault("threads", {}).pop(key, None)
                    st["updated_at"] = ts
                    atomic_write(state_path, json.dumps(st, ensure_ascii=False, indent=2))
                    export_notes_md(st, notes_path, title)
                self.send_json(200, {"ok": True, "saved_at": ts})
                return

            self.send_error(404, "Not found")

    return CoeditHandler


def main():
    ap = argparse.ArgumentParser(description="Run coedit interactive workbench server")
    ap.add_argument("--session-dir", required=True)
    ap.add_argument("--project-dir", default="")
    ap.add_argument("--host", default="")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument(
        "--heartbeat-ttl",
        type=float,
        default=6.0,
        help="Seconds before a quiet watcher.heartbeat is treated as stale",
    )
    ap.add_argument(
        "--processing-grace",
        type=float,
        default=120.0,
        help="Seconds a processing watcher stays alive before becoming stale",
    )
    ap.add_argument(
        "--owner-pid",
        type=int,
        default=-1,
        help="Host CLI PID to bind lifecycle to (-1=auto-detect host CLI, 0=disabled)",
    )
    ap.add_argument(
        "--idle-timeout",
        type=float,
        default=3600.0,
        help="Auto-shutdown after N idle seconds with no non-health HTTP activity (0=disabled)",
    )
    args = ap.parse_args()

    sess_dir = pathlib.Path(args.session_dir).resolve()
    pdir = pathlib.Path(args.project_dir).resolve() if args.project_dir else None
    cfg = load_effective_config(project_dir=pdir, session_dir=sess_dir)
    meta = load_json_file(sess_dir / "session_meta.json", {})
    title = meta.get("title", "coedit")

    bind_host = args.host or cfg.get("server", {}).get("host", "127.0.0.1")
    bind_port = args.port or int(cfg.get("server", {}).get("port", 8765))
    owner_pid = resolve_owner_pid(args.owner_pid)
    idle_timeout = max(0.0, float(args.idle_timeout))

    state_path = sess_dir / "state.json"
    notes_path = sess_dir / "notes.md"
    queue_path = sess_dir / "inbox_queue.json"
    lock_path = sess_dir / "state.lock"
    server_pid_path = sess_dir / "server.pid"

    with file_lock(lock_path):
        st = load_state(state_path)
        if not state_path.exists():
            atomic_write(state_path, json.dumps(st, ensure_ascii=False, indent=2))
        if not queue_path.exists():
            atomic_write(queue_path, "[]")
        export_notes_md(st, notes_path, title)

    last_activity = [time.monotonic()]
    server_meta = {
        "pid": os.getpid(),
        "owner_pid": owner_pid,
        "host": bind_host,
        "port": bind_port,
        "idle_timeout": idle_timeout,
        "started_at": now_iso(),
    }
    atomic_write(server_pid_path, json.dumps(server_meta, ensure_ascii=False, indent=2) + "\n")

    srv = ThreadingHTTPServer(
        (bind_host, bind_port),
        make_handler(
            sess_dir,
            title,
            heartbeat_ttl=args.heartbeat_ttl,
            processing_grace=args.processing_grace,
            last_activity=last_activity,
            server_meta=server_meta,
        ),
    )

    stop_event = threading.Event()

    def handle_signal(*_args):
        stop_event.set()

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    def lifecycle_watchdog():
        poll_step = 0.25 if (idle_timeout > 0 and idle_timeout < 5.0) else 0.5
        while not stop_event.wait(poll_step):
            if owner_pid and not pid_alive(owner_pid):
                print(f"coedit workbench shutting down: owner pid {owner_pid} exited", flush=True)
                srv.shutdown()
                return
            if idle_timeout > 0 and (time.monotonic() - last_activity[0]) >= idle_timeout:
                print(f"coedit workbench shutting down: idle timeout ({idle_timeout}s) reached", flush=True)
                srv.shutdown()
                return
        srv.shutdown()

    wd = threading.Thread(target=lifecycle_watchdog, daemon=True)
    wd.start()

    print(
        f"coedit workbench listening on http://{bind_host}:{bind_port}/ "
        f"(session={sess_dir}, owner_pid={owner_pid}, idle_timeout={idle_timeout}s)",
        flush=True,
    )
    try:
        srv.serve_forever(poll_interval=0.25)
    finally:
        stop_event.set()
        srv.server_close()
        try:
            rec = load_json_file(server_pid_path, {})
            if isinstance(rec, dict) and rec.get("pid") == os.getpid():
                server_pid_path.unlink(missing_ok=True)
        except OSError:
            pass


if __name__ == "__main__":
    main()
