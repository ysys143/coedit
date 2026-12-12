#!/usr/bin/env python3
"""Verify and merge 0..N reviewer JSON outputs into a unified reviews_merged.json."""

import argparse
import json
import pathlib
import re
import sys
from collections import defaultdict

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from coedit_lib import (
    DEFAULT_CATEGORY_LABELS,
    atomic_write,
    load_effective_config,
    load_json_tolerant,
    norm_text,
    pick_reviewer_color,
)

SEV_RANK = {"high": 0, "medium": 1, "low": 2}


def tokens(s: str) -> set[str]:
    return set(re.findall(r"[가-힣A-Za-z0-9]{2,}", s))


def overlap_score(a: dict, b: dict) -> float:
    ea, eb = a.get("expr", ""), b.get("expr", "")
    qa, qb = a.get("quote", ""), b.get("quote", "")
    if ea and eb and (ea in eb or eb in ea or norm_text(ea) in norm_text(eb) or norm_text(eb) in norm_text(ea)):
        return 1.0
    if qa and qb:
        nqa, nqb = norm_text(qa), norm_text(qb)
        if nqa in nqb or nqb in nqa:
            return 0.95
        ta, tb = tokens(nqa), tokens(nqb)
        if ta and tb:
            j = len(ta & tb) / len(ta | tb)
            if j >= 0.35:
                return j
            cont = len(ta & tb) / min(len(ta), len(tb))
            if cont >= 0.65:
                return cont * 0.8
    if ea and qb and norm_text(ea) in norm_text(qb):
        return 0.7
    if eb and qa and norm_text(eb) in norm_text(qa):
        return 0.7
    return 0.0


def extract_items(parsed) -> list[dict]:
    items = []
    if isinstance(parsed, list):
        for it in parsed:
            if isinstance(it, dict):
                items.append(it)
        return items
    if isinstance(parsed, dict):
        if isinstance(parsed.get("items"), list):
            for it in parsed["items"]:
                if isinstance(it, dict):
                    items.append(it)
            return items
        for k, v in parsed.items():
            if isinstance(v, list):
                for it in v:
                    if isinstance(it, dict):
                        rec = dict(it)
                        rec.setdefault("category", k)
                        items.append(rec)
    return items


def verify_item(item: dict, lines: list[str], doc_id: str) -> tuple[str, str]:
    raw_loc = str(item.get("loc", "")).strip()
    m = re.match(r"^(?:([A-Za-z0-9_-]+):)?L?(\d+)$", raw_loc)
    idx = int(m.group(2)) if m else None
    loc = f"{doc_id}:L{idx}" if idx else raw_loc
    ln = lines[idx - 1] if (idx and 1 <= idx <= len(lines)) else None

    q = str(item.get("quote", "") or "").strip()
    expr = str(item.get("expr", "") or "").strip()

    if ln and q and q in ln:
        return "exact", loc
    if ln and q and norm_text(q) in norm_text(ln):
        return "norm", loc
    if ln and expr and (expr in ln or norm_text(expr) in norm_text(ln)):
        return "expr_only", loc

    if q:
        nq = norm_text(q)
        for i, line in enumerate(lines, 1):
            if q in line or nq in norm_text(line):
                return "relocated", f"{doc_id}:L{i}"
    if expr:
        ne = norm_text(expr)
        for i, line in enumerate(lines, 1):
            if expr in line or ne in norm_text(line):
                return "relocated_expr", f"{doc_id}:L{i}"
    return "miss", loc


def loc_sort_key(loc: str) -> int:
    m = re.search(r"L(\d+)$", loc)
    return int(m.group(1)) if m else 999999


def pick_span(reviews: dict[str, dict]) -> str:
    cands = []
    for r in reviews.values():
        if r.get("expr"):
            cands.append((0, len(r["expr"]), r["expr"]))
        elif r.get("quote"):
            cands.append((1, len(r["quote"]), r["quote"]))
    cands.sort()
    return cands[0][2] if cands else ""


def main():
    ap = argparse.ArgumentParser(description="Merge verified findings from 0..N reviewers")
    ap.add_argument("--doc", required=True)
    ap.add_argument("--session-dir", required=True)
    ap.add_argument("--project-dir", default="")
    ap.add_argument("--doc-id", default="doc")
    ap.add_argument("--include-miss", action="store_true", help="Keep findings not matched in source text")
    args = ap.parse_args()

    doc_path = pathlib.Path(args.doc).resolve()
    sess_dir = pathlib.Path(args.session_dir).resolve()
    pdir = pathlib.Path(args.project_dir).resolve() if args.project_dir else None
    cfg = load_effective_config(project_dir=pdir, session_dir=sess_dir)
    lines = doc_path.read_text(encoding="utf-8").splitlines()

    out_root = sess_dir / "review_out"
    cfg_reviewers = {r["id"]: r for r in cfg.get("reviewers", [])}

    reviewer_ids = []
    if out_root.exists():
        for sub in sorted(out_root.iterdir()):
            if sub.is_dir() and list(sub.glob("*.json")):
                reviewer_ids.append(sub.name)

    reviewer_meta = []
    for idx, rid in enumerate(reviewer_ids):
        rcfg = cfg_reviewers.get(rid, {})
        reviewer_meta.append(
            {
                "id": rid,
                "label": rcfg.get("label", rid),
                "color": rcfg.get("color") or pick_reviewer_color(idx),
                "runner": rcfg.get("runner", "custom"),
                "model": rcfg.get("model", ""),
            }
        )

    by_loc: dict[str, list[dict]] = defaultdict(list)
    stats = defaultdict(int)

    for rid in reviewer_ids:
        rdir = out_root / rid
        for jf in sorted(rdir.glob("*.json")):
            try:
                parsed = load_json_tolerant(jf.read_text(encoding="utf-8"))
            except Exception as exc:
                print(f"Warning: skipping invalid JSON {jf}: {exc}", file=sys.stderr)
                continue
            for it in extract_items(parsed):
                status, resolved_loc = verify_item(it, lines, args.doc_id)
                stats[f"{rid}_{status}"] += 1
                if status == "miss" and not args.include_miss:
                    continue
                sev = str(it.get("severity", "medium")).lower()
                if sev not in SEV_RANK:
                    sev = "medium"
                rec = {
                    "reviewer": rid,
                    "chunk": jf.stem,
                    "category": str(it.get("category", "general")).strip() or "general",
                    "loc": resolved_loc,
                    "severity": sev,
                    "expr": str(it.get("expr", "") or "").strip(),
                    "quote": str(it.get("quote", "") or "").strip(),
                    "issue": str(it.get("issue", "") or "").strip(),
                    "suggestion": str(it.get("suggestion", "") or "").strip(),
                    "verify": status,
                }
                if not rec["issue"] and not rec["suggestion"]:
                    continue
                by_loc[resolved_loc].append(rec)

    # Cluster overlapping items at the same line across distinct reviewers
    annotations = []
    counters = defaultdict(int)

    def make_id(prefix: str) -> str:
        counters[prefix] += 1
        return f"{prefix}{counters[prefix]:03d}"

    for loc in sorted(by_loc.keys(), key=loc_sort_key):
        items = by_loc[loc]
        clusters: list[list[dict]] = []
        for it in items:
            best_ci = None
            best_sc = 0.0
            for ci, cl in enumerate(clusters):
                if any(x["reviewer"] == it["reviewer"] for x in cl):
                    continue
                sc = max(overlap_score(it, x) for x in cl)
                if sc >= 0.45 and sc > best_sc:
                    best_sc = sc
                    best_ci = ci
            if best_ci is not None:
                clusters[best_ci].append(it)
            else:
                clusters.append([it])

        for cl in clusters:
            reviews_map = {}
            for x in cl:
                reviews_map[x["reviewer"]] = {
                    "category": x["category"],
                    "severity": x["severity"],
                    "expr": x["expr"],
                    "quote": x["quote"],
                    "issue": x["issue"],
                    "suggestion": x["suggestion"],
                }
            sources = list(reviews_map.keys())
            consensus = len(sources) >= 2
            cats = sorted({x["category"] for x in cl})
            cat = cats[0] if len(cats) == 1 else "cross_cat"
            sevs = [x["severity"] for x in cl]
            max_sev = min(sevs, key=lambda s: SEV_RANK.get(s, 1))
            all_high = all(s == "high" for s in sevs)
            is_priority = (consensus and (all_high or max_sev == "high" or cat == "cross_cat")) or (
                not consensus and max_sev == "high" and len(reviewer_ids) <= 1
            )

            if consensus:
                aid = make_id("C")
            else:
                pref = re.sub(r"[^A-Za-z0-9]", "", sources[0])[:2].upper() or "R"
                aid = make_id(pref)

            span = pick_span(reviews_map)
            quotes = [r["quote"] for r in reviews_map.values() if r["quote"]]
            longest_q = max(quotes, key=len) if quotes else span
            title = span or (longest_q[:46] + ("..." if len(longest_q) > 46 else ""))

            annotations.append(
                {
                    "id": aid,
                    "loc": loc,
                    "sources": sources,
                    "consensus": consensus,
                    "category": cat,
                    "categories": cats,
                    "severity": max_sev,
                    "is_priority": bool(is_priority),
                    "span_text": span,
                    "quote": longest_q,
                    "title": title,
                    "reviews": reviews_map,
                }
            )

    out_obj = {
        "doc_path": str(doc_path),
        "doc_id": args.doc_id,
        "reviewers": reviewer_meta,
        "categories": dict(cfg.get("categories", DEFAULT_CATEGORY_LABELS)),
        "stats": dict(stats),
        "annotations": annotations,
    }
    out_path = sess_dir / "reviews_merged.json"
    atomic_write(out_path, json.dumps(out_obj, ensure_ascii=False, indent=2) + "\n")
    cons_n = sum(1 for a in annotations if a["consensus"])
    pri_n = sum(1 for a in annotations if a["is_priority"])
    print(f"Merged {len(annotations)} annotations (consensus={cons_n}, priority={pri_n}, reviewers={len(reviewer_meta)}) -> {out_path}")


if __name__ == "__main__":
    main()
