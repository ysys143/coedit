#!/usr/bin/env python3
"""Conversational configuration CLI for coedit (host CLI, reviewers, server, UI)."""

import argparse
import json
import pathlib
import sys

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from coedit_lib import (
    GLOBAL_CONFIG_PATH,
    HOST_PRESETS,
    default_config,
    load_effective_config,
    load_json_file,
    pick_reviewer_color,
    resolve_config_path,
    save_config,
)


def load_target_config(scope: str, project_dir: pathlib.Path | None) -> tuple[pathlib.Path, dict]:
    path = resolve_config_path(scope, project_dir)
    if path.exists():
        return path, load_json_file(path, default_config())
    if scope == "project":
        return path, load_effective_config(project_dir=project_dir)
    return path, default_config()


def cmd_show(args):
    pdir = pathlib.Path(args.project_dir) if args.project_dir else None
    sdir = pathlib.Path(args.session_dir) if args.session_dir else None
    cfg = load_effective_config(project_dir=pdir, session_dir=sdir)
    proj_path = resolve_config_path("project", pdir)
    out = {
        "global_config_path": str(GLOBAL_CONFIG_PATH),
        "global_exists": GLOBAL_CONFIG_PATH.exists(),
        "project_config_path": str(proj_path),
        "project_exists": proj_path.exists(),
        "effective_config": cfg,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))


def cmd_init(args):
    pdir = pathlib.Path(args.project_dir) if args.project_dir else None
    path = resolve_config_path(args.scope, pdir)
    if path.exists() and not args.force:
        print(f"Config already exists: {path} (use --force to overwrite)")
        return
    cfg = default_config()
    if args.host:
        preset = HOST_PRESETS.get(args.host, {"cli": args.host, "label": args.host, "reply_mode": "session_queue"})
        cfg["host"] = dict(preset)
    if args.server_host:
        cfg["server"]["host"] = args.server_host
    if args.port:
        cfg["server"]["port"] = args.port
    save_config(cfg, path)
    print(f"Initialized coedit config at {path}")


def cmd_set_host(args):
    pdir = pathlib.Path(args.project_dir) if args.project_dir else None
    path, cfg = load_target_config(args.scope, pdir)
    preset = HOST_PRESETS.get(args.cli, {"cli": args.cli, "label": args.cli, "reply_mode": "session_queue"})
    host_obj = dict(preset)
    if args.label:
        host_obj["label"] = args.label
    if args.reply_mode:
        host_obj["reply_mode"] = args.reply_mode
    cfg["host"] = host_obj
    save_config(cfg, path)
    print(f"Updated host in {path}: {json.dumps(host_obj, ensure_ascii=False)}")


def cmd_add_reviewer(args):
    pdir = pathlib.Path(args.project_dir) if args.project_dir else None
    path, cfg = load_target_config(args.scope, pdir)
    reviewers = cfg.setdefault("reviewers", [])
    existing_idx = next((i for i, r in enumerate(reviewers) if r.get("id") == args.id), None)
    color = args.color or (
        reviewers[existing_idx].get("color")
        if existing_idx is not None
        else pick_reviewer_color(len(reviewers))
    )
    focus = [x.strip() for x in args.focus.split(",") if x.strip()] if args.focus else ["awkward_korean", "missing_subject", "clarity"]
    entry = {
        "id": args.id,
        "label": args.label or args.id,
        "runner": args.runner,
        "model": args.model or "",
        "color": color,
        "focus": focus,
        "enabled": not args.disabled,
    }
    if args.cmd_template:
        entry["cmd_template"] = args.cmd_template
    if args.prompt_file:
        entry["prompt_file"] = args.prompt_file
    if existing_idx is not None:
        reviewers[existing_idx] = entry
        action = "Updated"
    else:
        reviewers.append(entry)
        action = "Added"
    save_config(cfg, path)
    print(f"{action} reviewer '{args.id}' in {path}")


def cmd_remove_reviewer(args):
    pdir = pathlib.Path(args.project_dir) if args.project_dir else None
    path, cfg = load_target_config(args.scope, pdir)
    before = len(cfg.get("reviewers", []))
    cfg["reviewers"] = [r for r in cfg.get("reviewers", []) if r.get("id") != args.id]
    after = len(cfg["reviewers"])
    save_config(cfg, path)
    if before == after:
        print(f"Reviewer '{args.id}' not found in {path}")
    else:
        print(f"Removed reviewer '{args.id}' from {path}")


def cmd_clear_reviewers(args):
    pdir = pathlib.Path(args.project_dir) if args.project_dir else None
    path, cfg = load_target_config(args.scope, pdir)
    cfg["reviewers"] = []
    save_config(cfg, path)
    print(f"Cleared all reviewers in {path} (direct coedit mode)")


def cmd_set_server(args):
    pdir = pathlib.Path(args.project_dir) if args.project_dir else None
    path, cfg = load_target_config(args.scope, pdir)
    srv = cfg.setdefault("server", {"host": "127.0.0.1", "port": 8765})
    if args.host:
        srv["host"] = args.host
    if args.port:
        srv["port"] = args.port
    save_config(cfg, path)
    print(f"Updated server in {path}: {srv['host']}:{srv['port']}")


def cmd_set_ui(args):
    pdir = pathlib.Path(args.project_dir) if args.project_dir else None
    path, cfg = load_target_config(args.scope, pdir)
    ui = cfg.setdefault("ui", {"default_font": "gothic", "default_size": "sm"})
    if args.font:
        ui["default_font"] = args.font
    if args.size:
        ui["default_size"] = args.size
    if args.chips:
        ui["reason_chips"] = [c.strip() for c in args.chips.split(",") if c.strip()]
    save_config(cfg, path)
    print(f"Updated UI defaults in {path}: {json.dumps(ui, ensure_ascii=False)}")


def main():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--scope", choices=["global", "project"], default=argparse.SUPPRESS)
    common.add_argument("--project-dir", default=argparse.SUPPRESS)

    ap = argparse.ArgumentParser(description="Manage coedit configuration")
    ap.add_argument("--scope", choices=["global", "project"], default="global")
    ap.add_argument("--project-dir", default="")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_show = sub.add_parser("show", parents=[common], help="Show effective configuration")
    p_show.add_argument("--session-dir", default="")
    p_show.set_defaults(func=cmd_show)

    p_init = sub.add_parser("init", parents=[common], help="Initialize configuration file")
    p_init.add_argument("--host", default="agy")
    p_init.add_argument("--server-host", default="")
    p_init.add_argument("--port", type=int, default=0)
    p_init.add_argument("--force", action="store_true")
    p_init.set_defaults(func=cmd_init)

    p_host = sub.add_parser("set-host", parents=[common], help="Set default host CLI")
    p_host.add_argument("cli", help="Host CLI id (agy, claude, codex, gemini, custom)")
    p_host.add_argument("--label", default="")
    p_host.add_argument("--reply-mode", default="")
    p_host.set_defaults(func=cmd_set_host)

    p_add = sub.add_parser("add-reviewer", parents=[common], help="Add or update a reviewer model")
    p_add.add_argument("--id", required=True, help="Short unique id (e.g. fable, astra, gemini)")
    p_add.add_argument("--label", default="", help="Display label in workbench UI")
    p_add.add_argument(
        "--runner",
        choices=["host-subagent", "claude", "codex", "command"],
        default="host-subagent",
        help="Execution backend for this reviewer",
    )
    p_add.add_argument("--model", default="", help="Optional model name passed to runner")
    p_add.add_argument("--color", default="", help="Hex color for UI dot/badge")
    p_add.add_argument("--focus", default="", help="Comma-separated focus categories")
    p_add.add_argument("--cmd-template", default="", help="Shell template for runner=command using {prompt_file} {output_file}")
    p_add.add_argument("--prompt-file", default="", help="Optional custom reviewer prompt file")
    p_add.add_argument("--disabled", action="store_true")
    p_add.set_defaults(func=cmd_add_reviewer)

    p_rm = sub.add_parser("remove-reviewer", parents=[common], help="Remove a reviewer by id")
    p_rm.add_argument("id")
    p_rm.set_defaults(func=cmd_remove_reviewer)

    p_clr = sub.add_parser("clear-reviewers", parents=[common], help="Remove all reviewers")
    p_clr.set_defaults(func=cmd_clear_reviewers)

    p_srv = sub.add_parser("set-server", parents=[common], help="Configure workbench bind host/port")
    p_srv.add_argument("--host", default="")
    p_srv.add_argument("--port", type=int, default=0)
    p_srv.set_defaults(func=cmd_set_server)

    p_ui = sub.add_parser("set-ui", parents=[common], help="Configure default font/size/chips")
    p_ui.add_argument("--font", choices=["gothic", "serif"], default="")
    p_ui.add_argument("--size", choices=["sm", "md", "lg"], default="")
    p_ui.add_argument("--chips", default="", help="Comma-separated quick discussion chips")
    p_ui.set_defaults(func=cmd_set_ui)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
