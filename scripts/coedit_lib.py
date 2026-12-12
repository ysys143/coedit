#!/usr/bin/env python3
"""Shared utilities for coedit: config management, sentence splitting, state locking."""

import contextlib
import datetime
import fcntl
import json
import os
import pathlib
import re
import subprocess
from typing import Any

GLOBAL_CONFIG_PATH = pathlib.Path.home() / ".config" / "coedit" / "config.json"

DEFAULT_PALETTE = [
    "#4E8A5E",  # sage green
    "#3D6FB5",  # slate blue
    "#6E5494",  # muted plum
    "#B7791F",  # ochre amber
    "#B4483C",  # terracotta
    "#2F7F7A",  # deep teal
    "#8A5A44",  # warm umber
]

DEFAULT_CATEGORY_LABELS = {
    "missing_subject": "주어 누락·호응",
    "awkward_korean": "어색한 표현",
    "clarity": "명료성·가독성",
    "logic": "논리·근거",
    "structure": "구성·흐름",
    "tone": "어조·문체",
    "fact": "사실·근거 확인",
    "cross_cat": "복합 지적",
    "general": "일반 검토",
}

DEFAULT_REASON_CHIPS = [
    "논리·근거 재검토",
    "용어·표현 고민",
    "주어·호응 애매",
    "삭제·축약 고민",
    "독자 질문 대비",
    "원래 의도 유지 필요",
]

HOST_PRESETS = {
    "agy": {"cli": "agy", "label": "Antigravity CLI", "reply_mode": "session_queue"},
    "claude": {"cli": "claude", "label": "Claude Code", "reply_mode": "session_queue"},
    "codex": {"cli": "codex", "label": "Codex CLI", "reply_mode": "session_queue"},
    "gemini": {"cli": "gemini", "label": "Gemini CLI", "reply_mode": "session_queue"},
    "custom": {"cli": "custom", "label": "Custom CLI", "reply_mode": "session_queue"},
}


def default_config() -> dict[str, Any]:
    return {
        "version": 1,
        "host": dict(HOST_PRESETS["agy"]),
        "reviewers": [],
        "server": {
            "host": "127.0.0.1",
            "port": 8765,
        },
        "ui": {
            "default_font": "gothic",
            "default_size": "sm",
            "reason_chips": list(DEFAULT_REASON_CHIPS),
        },
        "categories": dict(DEFAULT_CATEGORY_LABELS),
    }


def now_iso() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


HOST_CLI_NAMES = {"agy", "claude", "codex", "gemini"}


def pid_alive(pid: int | None) -> bool:
    if pid is None or pid <= 1:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def find_owner_host_pid(start_pid: int | None = None, max_depth: int = 16) -> int | None:
    """Walk POSIX ancestor processes to locate the owning coding CLI host process."""
    pid = os.getppid() if start_pid is None else start_pid
    seen: set[int] = set()
    for _ in range(max_depth):
        if pid <= 1 or pid in seen:
            return None
        seen.add(pid)
        try:
            proc = subprocess.run(
                ["ps", "-o", "ppid=,comm=", "-p", str(pid)],
                capture_output=True,
                text=True,
                timeout=2,
            )
        except Exception:
            return None
        line = proc.stdout.strip()
        if not line:
            return None
        parts = line.split(None, 1)
        if len(parts) < 2:
            return None
        try:
            ppid = int(parts[0])
        except ValueError:
            return None
        comm_base = pathlib.Path(parts[1].strip()).name.lower()
        if comm_base in HOST_CLI_NAMES:
            return pid
        pid = ppid
    return None


def resolve_owner_pid(owner_pid_arg: int) -> int | None:
    """Resolve CLI --owner-pid flag: -1=auto-detect host CLI, 0=disabled, >0=explicit PID."""
    if owner_pid_arg == 0:
        return None
    if owner_pid_arg > 0:
        return owner_pid_arg
    return find_owner_host_pid()


def atomic_write(path: pathlib.Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)


def load_json_file(path: pathlib.Path, default: Any) -> Any:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return default


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def resolve_config_path(scope: str = "global", project_dir: pathlib.Path | None = None) -> pathlib.Path:
    if scope == "project":
        root = project_dir or pathlib.Path.cwd()
        return root / ".coedit" / "config.json"
    return GLOBAL_CONFIG_PATH


def load_effective_config(
    project_dir: pathlib.Path | None = None,
    session_dir: pathlib.Path | None = None,
) -> dict[str, Any]:
    cfg = default_config()
    if GLOBAL_CONFIG_PATH.exists():
        cfg = deep_merge(cfg, load_json_file(GLOBAL_CONFIG_PATH, {}))
    proj_cfg = resolve_config_path("project", project_dir)
    if proj_cfg.exists():
        cfg = deep_merge(cfg, load_json_file(proj_cfg, {}))
    if session_dir:
        sess_cfg = session_dir / "config.json"
        if sess_cfg.exists():
            cfg = deep_merge(cfg, load_json_file(sess_cfg, {}))
    return cfg


def save_config(cfg: dict[str, Any], path: pathlib.Path) -> None:
    atomic_write(path, json.dumps(cfg, ensure_ascii=False, indent=2) + "\n")


@contextlib.contextmanager
def file_lock(lock_path: pathlib.Path):
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "a+", encoding="utf-8") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


def norm_text(s: str) -> str:
    s = (
        s.replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2013", "-")
        .replace("\u2014", "-")
    )
    return re.sub(r"\s+", " ", s).strip()


def split_sentences(text: str) -> list[tuple[int, int, str, str]]:
    """Split Korean/English prose paragraph into exact non-overlapping (start, end, text, trailing_ws) tuples."""
    sents: list[tuple[int, int, str, str]] = []
    buf_start = 0
    n = len(text)
    paren = 0
    i = 0
    while i < n:
        ch = text[i]
        if ch in "([":
            paren += 1
        elif ch in ")]" and paren > 0:
            paren -= 1
        elif paren == 0 and ch in ".?!":
            prev = text[max(0, i - 14) : i]
            nxt = text[i + 1 : min(n, i + 15)]
            is_decimal = (
                ch == "."
                and i > 0
                and text[i - 1].isdigit()
                and i + 1 < n
                and text[i + 1].isdigit()
            )
            is_roman_sec = ch == "." and bool(re.search(r"(?:^|[\s(])[\u2160-\u2169IVX]+\s*$", prev))
            is_num_list = ch == "." and bool(re.search(r"(?:^|\s)\d+$", prev)) and bool(re.match(r"\s", nxt))
            is_abbrev = ch == "." and bool(
                re.search(
                    r"(?:et al|e\.g|i\.e|vs|cf|No|Vol|pp|p|Fig|Dr|Prof|Mr|Ms|[A-Z]|v\d+)$",
                    prev,
                )
            )
            is_url = "http" in text[max(0, i - 30) : i + 1] and not bool(re.match(r"^\s", nxt))
            if not (is_decimal or is_roman_sec or is_num_list or is_abbrev or is_url):
                j = i + 1
                while j < n and text[j] in "\u2019\u201d\"')]\u3015\u3011":
                    j += 1
                m_fn = re.match(r"(?:\[\^\d+\])+", text[j:])
                if m_fn:
                    j += len(m_fn.group(0))
                if j == n or text[j].isspace():
                    ws_end = j
                    while ws_end < n and text[ws_end].isspace():
                        ws_end += 1
                    sents.append((buf_start, j, text[buf_start:j], text[j:ws_end]))
                    buf_start = ws_end
                    i = ws_end
                    continue
        i += 1
    if buf_start < n:
        sents.append((buf_start, n, text[buf_start:n], ""))
    return sents


def pick_reviewer_color(index: int) -> str:
    return DEFAULT_PALETTE[index % len(DEFAULT_PALETTE)]


def load_json_tolerant(raw_text: str) -> Any:
    raw = raw_text.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    # Support object or array
    obj_s, obj_e = raw.find("{"), raw.rfind("}")
    arr_s, arr_e = raw.find("["), raw.rfind("]")
    if arr_s != -1 and (obj_s == -1 or arr_s < obj_s) and arr_e > arr_s:
        return json.loads(raw[arr_s : arr_e + 1])
    if obj_s != -1 and obj_e > obj_s:
        return json.loads(raw[obj_s : obj_e + 1])
    return json.loads(raw)
