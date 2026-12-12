#!/usr/bin/env python3
"""Build a self-contained coedit interactive HTML workbench from any Markdown file."""

import argparse
import hashlib
import html
import json
import pathlib
import re
import sys

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))

from coedit_lib import (
    DEFAULT_CATEGORY_LABELS,
    atomic_write,
    load_effective_config,
    load_json_file,
    pick_reviewer_color,
    split_sentences,
)


def find_span(text: str, needle: str):
    if not needle:
        return None
    idx = text.find(needle)
    if idx != -1:
        return (idx, idx + len(needle))
    clean_needle = re.sub(r"[*`]", "", needle)
    if clean_needle != needle and clean_needle:
        idx = text.find(clean_needle)
        if idx != -1:
            return (idx, idx + len(clean_needle))
    return None


def main():
    ap = argparse.ArgumentParser(description="Build coedit HTML workbench for a Markdown document")
    ap.add_argument("--doc", required=True, help="Path to source Markdown file")
    ap.add_argument("--session-dir", required=True, help="Session directory")
    ap.add_argument("--project-dir", default="", help="Optional project directory for .coedit/config.json")
    ap.add_argument("--reviews", default="", help="Path to reviews_merged.json (optional)")
    ap.add_argument("--title", default="", help="Custom workbench title")
    ap.add_argument("--doc-id", default="doc", help="Document id prefix (default: doc)")
    ap.add_argument("--skip-heading", action="append", default=[], help="Regex of heading titles to omit from body")
    args = ap.parse_args()

    doc_path = pathlib.Path(args.doc).resolve()
    sess_dir = pathlib.Path(args.session_dir).resolve()
    pdir = pathlib.Path(args.project_dir).resolve() if args.project_dir else doc_path.parent
    cfg = load_effective_config(project_dir=pdir, session_dir=sess_dir)

    lines = doc_path.read_text(encoding="utf-8").splitlines()
    reviews_path = pathlib.Path(args.reviews).resolve() if args.reviews else (sess_dir / "reviews_merged.json")
    merged = load_json_file(reviews_path, {}) if reviews_path.exists() else {}

    annotations = merged.get("annotations", [])
    reviewers = merged.get("reviewers") or [
        {
            "id": r["id"],
            "label": r.get("label", r["id"]),
            "color": r.get("color") or pick_reviewer_color(i),
            "runner": r.get("runner", "host-subagent"),
            "model": r.get("model", ""),
        }
        for i, r in enumerate(cfg.get("reviewers", []))
        if r.get("enabled", True)
    ]
    categories = dict(DEFAULT_CATEGORY_LABELS)
    categories.update(cfg.get("categories", {}))
    categories.update(merged.get("categories", {}))

    ann_by_loc: dict[str, list[dict]] = {}
    ann_by_id: dict[str, dict] = {}
    for ann in annotations:
        ann_by_loc.setdefault(ann["loc"], []).append(ann)
        ann_by_id[ann["id"]] = ann

    def ann_rank(aid: str):
        a = ann_by_id[aid]
        sev_map = {"high": 0, "medium": 1, "low": 2}
        return (
            0 if (a.get("consensus") and a.get("is_priority")) else (1 if a.get("consensus") else 2),
            sev_map.get(a.get("severity", "medium"), 1),
            aid,
        )

    def collect_line_intervals(text: str, line_anns: list[dict]):
        intervals = []
        for ann in line_anns:
            sp = find_span(text, ann.get("span_text", "")) or find_span(text, ann.get("quote", ""))
            if sp is None:
                for rv in (ann.get("reviews") or {}).values():
                    sp = find_span(text, rv.get("expr", "")) or find_span(text, rv.get("quote", ""))
                    if sp:
                        break
            if sp is not None and sp[1] > sp[0]:
                intervals.append((sp[0], sp[1], ann["id"]))
        return intervals

    def render_slice_with_intervals(text: str, s_off: int, e_off: int, intervals: list):
        clipped = []
        for a_s, a_e, aid in intervals:
            cs = max(s_off, a_s)
            ce = min(e_off, a_e)
            if ce > cs:
                clipped.append((cs, ce, aid))
        if not clipped:
            return html.escape(text[s_off:e_off]), []

        bounds = {s_off, e_off}
        for cs, ce, _ in clipped:
            bounds.add(cs)
            bounds.add(ce)
        pts = sorted(bounds)
        parts = []
        touched = set()
        for idx in range(len(pts) - 1):
            ps, pe = pts[idx], pts[idx + 1]
            seg = text[ps:pe]
            if not seg:
                continue
            active = [aid for cs, ce, aid in clipped if cs <= ps and pe <= ce]
            if not active:
                parts.append(html.escape(seg))
                continue
            active.sort(key=ann_rank)
            touched.update(active)
            anns_attr = ",".join(active)
            parts.append(
                f'<mark class="hl" data-anns="{anns_attr}" data-primary="{active[0]}">{html.escape(seg)}</mark>'
            )
        return "".join(parts), sorted(touched, key=ann_rank)

    def format_inline_md(s: str) -> str:
        s = re.sub(r"\*\*([^*<>]+)\*\*", r"<strong>\1</strong>", s)
        s = re.sub(r"\*([^*<>]+)\*", r"<em>\1</em>", s)
        s = re.sub(r"`([^`<>]+)`", r"<code>\1</code>", s)
        return s

    doc_blocks: list[str] = []
    nav_anchors: list[tuple[str, str]] = []
    units_sentences: dict[str, dict] = {}
    units_paragraphs: dict[str, dict] = {}
    total_matched_anns: set[str] = set()
    anchor_idx = 0
    current_section = "본문"
    skip_pats = [re.compile(p) for p in args.skip_heading]

    def render_paragraph_sentences(loc: str, raw: str, line_anns: list[dict], prefix_strip: int = 0):
        body = raw[prefix_strip:]
        intervals = collect_line_intervals(body, line_anns)
        for _, _, aid in intervals:
            total_matched_anns.add(aid)
        sents = split_sentences(body)
        sent_ids = []
        html_parts = []
        for k, (s_off, e_off, stext, ws) in enumerate(sents, 1):
            sid = f"{loc}:S{k}"
            sent_ids.append(sid)
            inner_html, touched = render_slice_with_intervals(body, s_off, e_off, intervals)
            inner_html = format_inline_md(inner_html)
            units_sentences[sid] = {
                "sid": sid,
                "loc": loc,
                "section": current_section,
                "original": stext,
                "orig_html": inner_html,
                "ann_ids": touched,
            }
            anns_attr = ",".join(touched)
            html_parts.append(
                f'<span class="sent" id="{sid.replace(":", "_")}" data-sid="{sid}" data-loc="{loc}" data-anns="{anns_attr}">'
                f'<span class="sent-body">{inner_html}</span>'
                f'<span class="sent-badges"></span>'
                f"</span>{html.escape(ws)}"
            )
        units_paragraphs[loc] = {
            "loc": loc,
            "section": current_section,
            "original": body,
            "sent_ids": sent_ids,
            "ann_ids": [a["id"] for a in line_anns],
        }
        return "".join(html_parts)

    def para_toolbar_html(loc: str, line_anns: list[dict], is_row: bool = False) -> str:
        cls = "para-bar compact" if is_row else ("para-bar" if line_anns else "para-bar no-anns")
        edit_btn = (
            ""
            if is_row
            else f'<button type="button" class="ghost-btn p-edit-btn" data-loc="{loc}">문단 편집</button>'
        )
        chk_lbl = "행 완료" if is_row else "문단 완료"
        return (
            f'<div class="{cls}" data-loc="{loc}">'
            f'<div class="para-meta-left">'
            f'<span class="loc-tag">{loc}</span>'
            f'<span class="para-summary" data-psummary="{loc}"></span>'
            f"</div>"
            f'<div class="para-meta-right">'
            f'<span class="p-status" data-pstatus="{loc}"></span>'
            f"{edit_btn}"
            f'<label class="p-chk-wrap"><input type="checkbox" class="p-chk" data-loc="{loc}" /> <span>{chk_lbl}</span></label>'
            f"</div></div>"
        )

    def margin_badge_html(loc: str) -> str:
        return f'<button type="button" class="margin-cnt hidden" data-loc="{loc}" data-mcnt="{loc}" aria-label="미해소 지적 수"></button>'

    i = 1
    n = len(lines)
    in_skip = False
    skip_level = 0
    doc_h1_title = ""

    while i <= n:
        raw = lines[i - 1]
        loc = f"{args.doc_id}:L{i}"
        stripped = raw.strip()

        if not stripped:
            i += 1
            continue

        # Code fence block (non-sentence verbatim display)
        if stripped.startswith("```"):
            fence_lines = [raw]
            i += 1
            while i <= n:
                fence_lines.append(lines[i - 1])
                if lines[i - 1].strip().startswith("```"):
                    i += 1
                    break
                i += 1
            if not in_skip:
                code_body = "\n".join(fence_lines[1:-1] if len(fence_lines) >= 2 and fence_lines[-1].strip().startswith("```") else fence_lines[1:])
                doc_blocks.append(f'<div class="blk blk-code"><pre><code>{html.escape(code_body)}</code></pre></div>')
            continue

        m_hd = re.match(r"^(#{1,6})\s+(.*)$", raw)
        if m_hd:
            lvl = len(m_hd.group(1))
            htitle = m_hd.group(2).strip()
            if in_skip and lvl <= skip_level:
                in_skip = False
            if not in_skip and any(p.search(htitle) for p in skip_pats):
                in_skip = True
                skip_level = lvl
                i += 1
                continue
            if in_skip:
                i += 1
                continue

            if lvl == 1 and not doc_h1_title:
                doc_h1_title = htitle
            if lvl <= 2:
                anchor_idx += 1
                aid = f"sec_{anchor_idx}"
                short_lbl = htitle if len(htitle) <= 22 else (htitle[:21] + "...")
                current_section = short_lbl
                if lvl == 2 or (lvl == 1 and anchor_idx > 1):
                    nav_anchors.append((aid, short_lbl))
            else:
                aid = ""

            line_anns = ann_by_loc.get(loc, [])
            for a in line_anns:
                a["section"] = current_section
            sent_html = render_paragraph_sentences(loc, raw, line_anns, prefix_strip=lvl + 1)
            dom_id = loc.replace(":", "_")
            htag = f"h{min(lvl, 3)}"
            id_attr = f' id="{aid}"' if aid else ""
            doc_blocks.append(
                f'<div class="blk blk-{htag}" id="{dom_id}" data-loc="{loc}">'
                f"<{htag}{id_attr}>{sent_html}</{htag}>"
                f"{para_toolbar_html(loc, line_anns) if line_anns else ''}</div>"
            )
            i += 1
            continue

        if in_skip:
            i += 1
            continue

        if stripped in ("---", "***", "___"):
            doc_blocks.append('<hr class="rule" />')
            i += 1
            continue

        # Markdown table
        if raw.lstrip().startswith("|"):
            tbl_rows = []
            while i <= n and lines[i - 1].lstrip().startswith("|"):
                tbl_rows.append((f"{args.doc_id}:L{i}", lines[i - 1]))
                i += 1
            t_html = ['<div class="tbl-wrap"><table>']
            for r_idx, (rloc, rraw) in enumerate(tbl_rows):
                cells = [c.strip() for c in rraw.strip().strip("|").split("|")]
                if r_idx == 1 and all(re.fullmatch(r"[-:\s]+", c or "-") for c in cells):
                    continue
                row_anns = ann_by_loc.get(rloc, [])
                for a in row_anns:
                    a["section"] = current_section
                tag = "th" if r_idx == 0 else "td"
                row_html = [f'<tr id="{rloc.replace(":", "_")}" data-loc="{rloc}">']
                cell_sids = []
                for c_idx, cell in enumerate(cells, 1):
                    intervals = collect_line_intervals(cell, row_anns)
                    for _, _, aid in intervals:
                        total_matched_anns.add(aid)
                    chtml, touched = render_slice_with_intervals(cell, 0, len(cell), intervals)
                    chtml = format_inline_md(chtml)
                    sid = f"{rloc}:C{c_idx}"
                    cell_sids.append(sid)
                    units_sentences[sid] = {
                        "sid": sid,
                        "loc": rloc,
                        "section": current_section,
                        "original": cell,
                        "orig_html": chtml,
                        "ann_ids": touched,
                    }
                    row_html.append(
                        f'<{tag}><span class="sent" id="{sid.replace(":", "_")}" data-sid="{sid}" data-loc="{rloc}" data-anns="{",".join(touched)}">'
                        f'<span class="sent-body">{chtml}</span><span class="sent-badges"></span></span></{tag}>'
                    )
                units_paragraphs[rloc] = {
                    "loc": rloc,
                    "section": current_section,
                    "original": rraw,
                    "sent_ids": cell_sids,
                    "ann_ids": [a["id"] for a in row_anns],
                }
                row_html.append("</tr>")
                t_html.append("".join(row_html))
                if r_idx > 0:
                    t_html.append(
                        f'<tr class="row-pills-tr" data-loc="{rloc}"><td colspan="{len(cells)}">'
                        f"{para_toolbar_html(rloc, row_anns, is_row=True)}</td></tr>"
                    )
            t_html.append("</table></div>")
            doc_blocks.append("\n".join(t_html))
            continue

        line_anns = ann_by_loc.get(loc, [])
        for a in line_anns:
            a["section"] = current_section
        dom_id = loc.replace(":", "_")

        m_li = re.match(r"^(\s*(?:[-*+]|\d+\.)\s+)(.*)$", raw)
        m_qt = re.match(r"^(>\s+)(.*)$", raw)

        if raw.startswith("[^"):
            sent_html = render_paragraph_sentences(loc, raw, line_anns, prefix_strip=0)
            doc_blocks.append(
                f'<div class="blk blk-fn" id="{dom_id}" data-loc="{loc}">'
                f"{margin_badge_html(loc)}"
                f'<div class="fn-body"><div class="para-override-slot" data-poverride="{loc}"></div><div class="para-sents" data-psents="{loc}">{sent_html}</div></div>'
                f"{para_toolbar_html(loc, line_anns)}</div>"
            )
        elif m_qt:
            sent_html = render_paragraph_sentences(loc, raw, line_anns, prefix_strip=len(m_qt.group(1)))
            doc_blocks.append(
                f'<div class="blk blk-quote" id="{dom_id}" data-loc="{loc}">'
                f"{margin_badge_html(loc)}"
                f'<div class="para-override-slot" data-poverride="{loc}"></div>'
                f'<div class="quote-body para-sents" data-psents="{loc}">{sent_html}</div>'
                f"{para_toolbar_html(loc, line_anns)}</div>"
            )
        elif m_li:
            bullet = m_li.group(1).strip()
            sent_html = render_paragraph_sentences(loc, raw, line_anns, prefix_strip=len(m_li.group(1)))
            doc_blocks.append(
                f'<div class="blk blk-li" id="{dom_id}" data-loc="{loc}">'
                f"{margin_badge_html(loc)}"
                f'<span class="li-bullet">{html.escape(bullet)}</span>'
                f'<div class="para-override-slot" data-poverride="{loc}"></div>'
                f'<div class="li-body para-sents" data-psents="{loc}">{sent_html}</div>'
                f"{para_toolbar_html(loc, line_anns)}</div>"
            )
        else:
            sent_html = render_paragraph_sentences(loc, raw, line_anns, prefix_strip=0)
            doc_blocks.append(
                f'<div class="blk blk-p" id="{dom_id}" data-loc="{loc}">'
                f"{margin_badge_html(loc)}"
                f'<div class="para-override-slot" data-poverride="{loc}"></div>'
                f'<p class="para-sents" data-psents="{loc}">{sent_html}</p>'
                f"{para_toolbar_html(loc, line_anns)}</div>"
            )
        i += 1

    if not nav_anchors and anchor_idx >= 1:
        nav_anchors.append(("sec_1", doc_h1_title[:22] if doc_h1_title else doc_path.stem))

    nav_html = "".join(
        f'<a href="#{aid}" class="rail-item rail-nav-item{" active" if idx == 0 else ""}" data-sec-id="{aid}"><span class="rail-item-txt">{html.escape(lbl)}</span></a>'
        for idx, (aid, lbl) in enumerate(nav_anchors)
    )

    brand_title = args.title or f"{doc_path.stem} — coedit"
    host_cfg = cfg.get("host", {})
    host_label = host_cfg.get("label") or host_cfg.get("cli") or "host"
    session_key = hashlib.sha1(f"{doc_path}:{sess_dir}".encode("utf-8")).hexdigest()[:12]

    client_config = {
        "session_key": session_key,
        "doc_name": doc_path.name,
        "host": host_cfg,
        "reviewers": reviewers,
        "categories": categories,
        "ui": cfg.get("ui", {"default_font": "gothic", "default_size": "sm"}),
    }

    template_path = SKILL_ROOT / "assets" / "workbench_template.html"
    template_text = template_path.read_text(encoding="utf-8")
    replacements = {
        "__PAGE_TITLE__": html.escape(brand_title),
        "__BRAND_TITLE__": html.escape(brand_title),
        "__HOST_LABEL__": html.escape(host_label),
        "__DOC_NAME__": html.escape(doc_path.name),
        "__NAV_HTML__": nav_html,
        "__DOC_BLOCKS__": "".join(doc_blocks),
        "__CONFIG_JSON__": json.dumps(client_config, ensure_ascii=False).replace("</", "<\\/"),
        "__ANNS_JSON__": json.dumps(annotations, ensure_ascii=False).replace("</", "<\\/"),
        "__SENTS_JSON__": json.dumps(units_sentences, ensure_ascii=False).replace("</", "<\\/"),
        "__PARAS_JSON__": json.dumps(units_paragraphs, ensure_ascii=False).replace("</", "<\\/"),
    }
    missing_tokens = [tok for tok in replacements if tok not in template_text]
    if missing_tokens:
        raise RuntimeError(f"Template {template_path} is missing required placeholder(s): {', '.join(missing_tokens)}")
    token_re = re.compile("|".join(re.escape(k) for k in replacements))
    html_doc = token_re.sub(lambda m: replacements[m.group(0)], template_text)

    web_index = sess_dir / "web" / "index.html"
    standalone = sess_dir / "workbench.html"
    atomic_write(web_index, html_doc)
    atomic_write(standalone, html_doc)

    meta_out = {
        "doc_path": str(doc_path),
        "doc_id": args.doc_id,
        "session_dir": str(sess_dir),
        "title": brand_title,
        "host": host_cfg,
        "reviewers": reviewers,
        "counts": {
            "annotations": len(annotations),
            "inline_matched": len(total_matched_anns),
            "sentences": len(units_sentences),
            "paragraphs": len(units_paragraphs),
        },
    }
    atomic_write(sess_dir / "session_meta.json", json.dumps(meta_out, ensure_ascii=False, indent=2) + "\n")
    print(
        f"Built coedit workbench -> {web_index}\n"
        f"  doc={doc_path.name}, annotations={len(annotations)} (matched={len(total_matched_anns)}), "
        f"sentences={len(units_sentences)}, paragraphs={len(units_paragraphs)}"
    )


if __name__ == "__main__":
    main()
