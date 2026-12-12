#!/usr/bin/env python3
"""Run configured CLI reviewers (claude, codex, command) on session chunks.

Reviewers with runner='host-subagent' are emitted as a task plan JSON so the active
host CLI can dispatch its native subagents without nested external CLI calls.
"""

import argparse
import concurrent.futures
import json
import pathlib
import shlex
import subprocess
import sys

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from coedit_lib import atomic_write, load_effective_config, load_json_file, load_json_tolerant


def render_prompt(template: str, focus: list[str], chunk_text: str) -> str:
    return template.format(
        focus_list=", ".join(focus) if focus else "awkward_korean, missing_subject, clarity, logic",
        chunk_body=chunk_text,
    )


def run_one_job(reviewer: dict, chunk: dict, prompt_text: str, prompt_file: pathlib.Path, out_file: pathlib.Path) -> dict:
    runner = reviewer.get("runner", "host-subagent")
    model = reviewer.get("model", "").strip()
    atomic_write(prompt_file, prompt_text)
    out_file.parent.mkdir(parents=True, exist_ok=True)

    if runner == "claude":
        cmd = ["claude", "-p"]
        if model:
            cmd.extend(["--model", model])
        proc = subprocess.run(cmd, input=prompt_text, text=True, capture_output=True)
        if proc.returncode != 0:
            return {"ok": False, "reviewer": reviewer["id"], "chunk": chunk["id"], "error": proc.stderr.strip() or proc.stdout.strip()}
        raw = proc.stdout
        atomic_write(out_file, raw)
    elif runner == "codex":
        cmd = ["codex", "exec", "-o", str(out_file)]
        if model:
            cmd.extend(["-m", model])
        cmd.append("-")
        proc = subprocess.run(cmd, input=prompt_text, text=True, capture_output=True)
        if proc.returncode != 0:
            return {"ok": False, "reviewer": reviewer["id"], "chunk": chunk["id"], "error": proc.stderr.strip() or proc.stdout.strip()}
        raw = out_file.read_text(encoding="utf-8") if out_file.exists() else proc.stdout
        if not out_file.exists():
            atomic_write(out_file, raw)
    elif runner == "command":
        tmpl = reviewer.get("cmd_template", "").strip()
        if not tmpl:
            return {"ok": False, "reviewer": reviewer["id"], "chunk": chunk["id"], "error": "runner=command requires cmd_template"}
        cmd_str = tmpl.format(
            prompt_file=shlex.quote(str(prompt_file)),
            output_file=shlex.quote(str(out_file)),
        )
        proc = subprocess.run(cmd_str, shell=True, text=True, capture_output=True)
        if proc.returncode != 0:
            return {"ok": False, "reviewer": reviewer["id"], "chunk": chunk["id"], "error": proc.stderr.strip() or proc.stdout.strip()}
        if not out_file.exists() and proc.stdout.strip():
            atomic_write(out_file, proc.stdout)
        raw = out_file.read_text(encoding="utf-8") if out_file.exists() else ""
    else:
        return {"ok": False, "reviewer": reviewer["id"], "chunk": chunk["id"], "error": f"unsupported runner: {runner}"}

    try:
        parsed = load_json_tolerant(raw)
        atomic_write(out_file, json.dumps(parsed, ensure_ascii=False, indent=2) + "\n")
        return {"ok": True, "reviewer": reviewer["id"], "chunk": chunk["id"], "output": str(out_file)}
    except Exception as exc:
        return {"ok": False, "reviewer": reviewer["id"], "chunk": chunk["id"], "error": f"invalid JSON output: {exc}", "raw_path": str(out_file)}


def main():
    ap = argparse.ArgumentParser(description="Execute configured coedit reviewers on chunks")
    ap.add_argument("--session-dir", required=True)
    ap.add_argument("--project-dir", default="")
    ap.add_argument("--reviewer", action="append", default=[], help="Filter specific reviewer id(s)")
    ap.add_argument("--max-workers", type=int, default=4)
    args = ap.parse_args()

    sess_dir = pathlib.Path(args.session_dir).resolve()
    pdir = pathlib.Path(args.project_dir).resolve() if args.project_dir else None
    cfg = load_effective_config(project_dir=pdir, session_dir=sess_dir)
    manifest = load_json_file(sess_dir / "chunks_manifest.json", None)
    if not manifest or not manifest.get("chunks"):
        print("Error: chunks_manifest.json not found. Run chunk_doc.py first.", file=sys.stderr)
        sys.exit(1)

    default_tmpl = (sess_dir / "reviewer_prompt_template.txt").read_text(encoding="utf-8")
    reviewers = [r for r in cfg.get("reviewers", []) if r.get("enabled", True)]
    if args.reviewer:
        wanted = set(args.reviewer)
        reviewers = [r for r in reviewers if r.get("id") in wanted]

    if not reviewers:
        print(json.dumps({"ran": [], "host_subagent_tasks": [], "note": "No enabled reviewers configured"}, ensure_ascii=False, indent=2))
        return

    cli_jobs = []
    host_tasks = []
    prompts_dir = sess_dir / "review_prompts"
    out_root = sess_dir / "review_out"

    for r in reviewers:
        rid = r["id"]
        tmpl = default_tmpl
        if r.get("prompt_file"):
            pfile = pathlib.Path(r["prompt_file"]).expanduser()
            if pfile.exists():
                tmpl = pfile.read_text(encoding="utf-8")
        for ch in manifest["chunks"]:
            ch_text = pathlib.Path(ch["path"]).read_text(encoding="utf-8")
            ptxt = render_prompt(tmpl, r.get("focus", []), ch_text)
            p_path = prompts_dir / rid / f"{ch['id']}.txt"
            o_path = out_root / rid / f"{ch['id']}.json"
            if r.get("runner", "host-subagent") == "host-subagent":
                atomic_write(p_path, ptxt)
                o_path.parent.mkdir(parents=True, exist_ok=True)
                host_tasks.append(
                    {
                        "reviewer_id": rid,
                        "reviewer_label": r.get("label", rid),
                        "model": r.get("model", ""),
                        "chunk_id": ch["id"],
                        "prompt_path": str(p_path),
                        "output_path": str(o_path),
                    }
                )
            else:
                cli_jobs.append((r, ch, ptxt, p_path, o_path))

    results = []
    if cli_jobs:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.max_workers)) as pool:
            futs = [pool.submit(run_one_job, *job) for job in cli_jobs]
            for fut in concurrent.futures.as_completed(futs):
                results.append(fut.result())

    if host_tasks:
        atomic_write(sess_dir / "host_subagent_tasks.json", json.dumps(host_tasks, ensure_ascii=False, indent=2) + "\n")

    summary = {
        "ran": results,
        "failed": [x for x in results if not x.get("ok")],
        "host_subagent_tasks": host_tasks,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if summary["failed"]:
        sys.exit(2)


if __name__ == "__main__":
    main()
