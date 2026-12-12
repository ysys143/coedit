#!/usr/bin/env python3
"""Apply confirmed edits from a coedit session back to a Markdown document safely."""

import argparse
import difflib
import json
import pathlib
import re
import shutil
import sys

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from coedit_lib import atomic_write, load_json_file, split_sentences


def sanitize_table_cell(text: str) -> str:
    cleaned = text.strip()
    cleaned = re.sub(r"^\s*\|+\s*", "", cleaned)
    cleaned = re.sub(r"\s*\|+\s*$", "", cleaned)
    cleaned = re.sub(r"(?<!\\)\|", r"\\|", cleaned)
    return cleaned.strip()


def _word_tokens(text: str) -> set[str]:
    return set(re.findall(r"[가-힣A-Za-z0-9]{2,}", text.lower()))


def _strip_line_prefix(line: str) -> str:
    for pat in (r"^#{1,6}\s+(.*)$", r"^\s*(?:[-*+]|\d+\.)\s+(.*)$", r"^>\s+(.*)$"):
        m = re.match(pat, line)
        if m:
            return m.group(1)
    return line


def audit_modified_lines(
    orig_lines: list[str],
    new_lines: list[str],
    modified: list[tuple[str, str]],
) -> list[str]:
    warnings: list[str] = []
    memo_re = re.compile(
        r"\((?:또는\s+[^)]{2,60}|[^)]*(?:합치|통합하|삭제하|옮기|이동하|편이\s*좋)[^)]*)\)"
    )

    for loc, kind in modified:
        m = re.search(r":L(\d+)$", loc)
        if not m:
            continue
        idx = int(m.group(1))
        if idx < 1 or idx > len(orig_lines) or idx > len(new_lines):
            continue
        orig = orig_lines[idx - 1]
        updated = new_lines[idx - 1]

        # 1. Markdown table column count check
        if orig.strip().startswith("|") and orig.strip().endswith("|"):
            orig_cols = len(re.split(r"(?<!\\)\|", orig.strip().strip("|")))
            new_cols = len(re.split(r"(?<!\\)\|", updated.strip().strip("|")))
            if orig_cols != new_cols:
                warnings.append(
                    f"[WARN] {loc}: markdown table column count changed ({orig_cols} -> {new_cols})"
                )

        # 2. Duplicate / near-duplicate sentences within the same modified paragraph
        if kind != "table":
            body = _strip_line_prefix(updated)
            sents = [stext.strip() for _, _, stext, _ in split_sentences(body) if len(stext.strip()) >= 8]
            flagged_dup = False
            for i in range(len(sents)):
                if flagged_dup:
                    break
                clean_i = re.sub(r"(?:\[\^\d+\])+$", "", sents[i]).strip()
                norm_i = re.sub(r"\s+", " ", clean_i)
                tok_i = _word_tokens(clean_i)
                for j in range(i + 1, len(sents)):
                    clean_j = re.sub(r"(?:\[\^\d+\])+$", "", sents[j]).strip()
                    norm_j = re.sub(r"\s+", " ", clean_j)
                    if len(norm_i) >= 8 and norm_i == norm_j:
                        warnings.append(
                            f"[WARN] {loc}: duplicate sentence detected in modified paragraph"
                        )
                        flagged_dup = True
                        break
                    tok_j = _word_tokens(clean_j)
                    if len(tok_i) >= 4 and len(tok_j) >= 4:
                        inter = len(tok_i & tok_j)
                        union = len(tok_i | tok_j)
                        if union and (inter / union) >= 0.72:
                            warnings.append(
                                f"[WARN] {loc}: near-duplicate sentences detected (possible multi-sentence suggestion in single-sentence slot)"
                            )
                            flagged_dup = True
                            break

        # 3. Editorial parenthetical memo / alternative leak
        orig_memos = set(memo_re.findall(orig))
        for hit in memo_re.findall(updated):
            if hit not in orig_memos:
                warnings.append(
                    f"[WARN] {loc}: possible editorial memo/alternative left in text: {hit}"
                )

    return warnings


def preserve_prefix(orig_line: str, new_body: str) -> str:
    for pat in (r"^(#{1,6}\s+)", r"^(\s*(?:[-*+]|\d+\.)\s+)", r"^(>\s+)"):
        m = re.match(pat, orig_line)
        if m:
            pref = m.group(1)
            if not new_body.startswith(pref.strip()):
                return pref + new_body
            return new_body
    return new_body


def apply_edits_to_lines(lines: list[str], st: dict, doc_id: str) -> tuple[list[str], list[tuple[str, str]]]:
    sent_edits: dict[str, dict] = {}
    for k, v in st.get("sentences", {}).items():
        if v.get("edited_text") is not None and v.get("edited_text") != v.get("original"):
            sent_edits[k] = {
                "text": v["edited_text"].strip(),
                "original": v.get("original", ""),
                "updated_at": v.get("updated_at", ""),
            }

    para_edits: dict[str, dict] = {}
    for k, v in st.get("paragraphs", {}).items():
        if v.get("edited_text") is not None and v.get("edited_text") != v.get("original"):
            para_edits[k] = {
                "text": v["edited_text"].strip(),
                "original": v.get("original", ""),
                "updated_at": v.get("updated_at", ""),
            }

    sent_by_loc: dict[str, dict[str, dict]] = {}
    for k, info in sent_edits.items():
        if ":" not in k:
            continue
        loc, sub = k.rsplit(":", 1)
        sent_by_loc.setdefault(loc, {})[sub] = info

    new_lines: list[str] = []
    modified: list[tuple[str, str]] = []

    for idx, line in enumerate(lines, start=1):
        loc = f"{doc_id}:L{idx}"
        s_map = sent_by_loc.get(loc, {})
        p_info = para_edits.get(loc)

        if not s_map and not p_info:
            new_lines.append(line)
            continue

        use_para = False
        if p_info:
            max_s_ts = max((x["updated_at"] for x in s_map.values()), default="")
            if not s_map or p_info["updated_at"] >= max_s_ts:
                use_para = True

        if use_para:
            updated = preserve_prefix(line, p_info["text"])
            if updated != line:
                modified.append((loc, "paragraph"))
            new_lines.append(updated)
            continue

        # Table row
        if line.strip().startswith("|") and line.strip().endswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            changed = False
            for ci in range(len(cells)):
                ck = f"C{ci + 1}"
                if ck in s_map:
                    cells[ci] = sanitize_table_cell(s_map[ck]["text"])
                    changed = True
            updated = "| " + " | ".join(cells) + " |"
            if changed and updated != line:
                modified.append((loc, "table"))
            new_lines.append(updated)
            continue

        # Prefixed line (heading, list item, blockquote)
        prefix = ""
        body = line
        for pat in (r"^(#{1,6}\s+)(.*)$", r"^(\s*(?:[-*+]|\d+\.)\s+)(.*)$", r"^(>\s+)(.*)$"):
            m = re.match(pat, line)
            if m:
                prefix, body = m.group(1), m.group(2)
                break

        sents = split_sentences(body)
        parts = []
        changed = False
        for si, (_, _, stext, ws) in enumerate(sents, start=1):
            sk = f"S{si}"
            if sk in s_map:
                rep = s_map[sk]["text"]
                if rep:
                    parts.append(rep + ws)
                changed = True
            else:
                parts.append(stext + ws)
        updated = prefix + "".join(parts).strip()
        if changed and updated != line:
            modified.append((loc, "sentence"))
        new_lines.append(updated)

    return new_lines, modified


def main():
    ap = argparse.ArgumentParser(description="Apply confirmed coedit workbench edits to Markdown")
    ap.add_argument("--session-dir", required=True)
    ap.add_argument("--doc", default="", help="Override target doc path (defaults to session_meta.json doc_path)")
    ap.add_argument("--doc-id", default="", help="Override doc id prefix (defaults to session_meta.json doc_id)")
    ap.add_argument("--output", default="", help="Write patched result to a new file path")
    ap.add_argument("--in-place", action="store_true", help="Overwrite target doc (creates .coedit.bak backup)")
    ap.add_argument("--dry-run", action="store_true", help="Preview unified diff without writing files")
    ap.add_argument("--strict", action="store_true", help="Exit non-zero if post-edit safety warnings are found")
    args = ap.parse_args()

    sess_dir = pathlib.Path(args.session_dir).resolve()
    meta = load_json_file(sess_dir / "session_meta.json", {})
    doc_path = pathlib.Path(args.doc).resolve() if args.doc else pathlib.Path(meta.get("doc_path", "")).resolve()
    doc_id = args.doc_id or meta.get("doc_id", "doc")

    if not doc_path.exists():
        print(f"Error: document not found: {doc_path}", file=sys.stderr)
        sys.exit(1)

    st = load_json_file(sess_dir / "state.json", {})
    orig_text = doc_path.read_text(encoding="utf-8")
    orig_lines = orig_text.splitlines()
    new_lines, modified = apply_edits_to_lines(orig_lines, st, doc_id)
    new_text = "\n".join(new_lines) + ("\n" if orig_text.endswith("\n") or new_lines else "")

    print(f"Matched edits: {len(modified)} line(s) changed")
    for loc, kind in modified:
        print(f"  - {loc} ({kind})")

    warnings = audit_modified_lines(orig_lines, new_lines, modified)
    if warnings:
        print(f"\nSafety warnings ({len(warnings)}):")
        for w in warnings:
            print(f"  {w}")

    if args.dry_run or (not args.output and not args.in_place):
        diff = difflib.unified_diff(
            orig_lines,
            new_lines,
            fromfile=f"{doc_path.name} (original)",
            tofile=f"{doc_path.name} (coedited)",
            lineterm="",
            n=1,
        )
        diff_lines = list(diff)
        if diff_lines:
            print("\n" + "\n".join(diff_lines))
        if not args.dry_run:
            print("\n(Dry preview only: pass --output <path> or --in-place to write changes.)")
        if args.strict and warnings:
            sys.exit(2)
        return

    if args.strict and warnings:
        print("Aborted due to --strict safety warnings.", file=sys.stderr)
        sys.exit(2)

    if args.output:
        out_path = pathlib.Path(args.output).resolve()
        atomic_write(out_path, new_text)
        print(f"Wrote coedited document -> {out_path}")
    elif args.in_place:
        bak = doc_path.with_suffix(doc_path.suffix + ".coedit.bak")
        shutil.copy2(doc_path, bak)
        atomic_write(doc_path, new_text)
        print(f"Updated in-place -> {doc_path} (backup: {bak})")


if __name__ == "__main__":
    main()
