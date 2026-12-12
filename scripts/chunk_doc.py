#!/usr/bin/env python3
"""Split a Markdown document into line-numbered chunks for reviewer models."""

import argparse
import json
import pathlib
import re
import sys

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from coedit_lib import atomic_write, load_effective_config


DEFAULT_PROMPT_TEMPLATE = """당신은 정밀한 문서 교열·검토 리뷰어입니다.
아래 원고 구간(줄 번호 `[doc:L...]` 표기 포함)을 처음부터 끝까지 읽고, 지정된 검토 초점에 해당하는 개선 지점만 엄선해 JSON으로 출력하십시오.

검토 초점 카테고리: {focus_list}

출력 규칙:
- 반드시 아래 JSON 스키마만 출력하십시오(마크다운 설명문 금지).
- 원문에 실제로 존재하는 문장·어구만 지적하고, `loc`는 입력의 `[doc:L<번호>]`와 정확히 일치시키십시오.
- 사소한 취향 차이가 아니라 실제로 독해·논리·호응·표현을 해치는 지점만 고르십시오.
- `suggestion`은 사용자가 바로 적용할 수 있는 **순수 본문 텍스트**만 작성하십시오.
  - **범위 일치:** `quote`가 한 문장이면 `suggestion`도 그 한 문장(또는 `expr` 대체 어구)만 작성하십시오. 주변 문장이나 문단 전체를 합쳐 다시 쓰려면 반드시 `quote`에도 해당 여러 문장(또는 문단 전체)을 그대로 넣으십시오.
  - **편집 메모 금지:** `suggestion` 안에 `(또는 ...)`, `(이 문단은 L84에 합치는 편이 좋습니다)` 같은 괄호 대안이나 편집 지시문을 넣지 마십시오. 그런 설명은 `issue`에만 적습니다.
  - **표 셀 구분자 금지:** 마크다운 표(`| ... |`)의 셀을 지적할 때 `suggestion` 앞뒤에 `|` 구분자를 넣지 마십시오.

```json
{{
  "items": [
    {{
      "loc": "doc:L12",
      "category": "awkward_korean",
      "severity": "medium",
      "expr": "지적 대상 어구",
      "quote": "해당 문장 원문",
      "issue": "무엇이 왜 어색하거나 불분명한지 1-2문장 설명",
      "suggestion": "대체 표현 또는 수정 문장"
    }}
  ]
}}
```

--- 원고 시작 ---
{chunk_body}
--- 원고 끝 ---
"""


def build_chunks(
    lines: list[str],
    max_chars: int = 12000,
    doc_id: str = "doc",
    skip_headings: list[str] | None = None,
) -> list[dict]:
    skip_pats = [re.compile(p) for p in (skip_headings or [])]
    chunks: list[dict] = []
    cur_lines: list[str] = []
    cur_chars = 0
    cur_start = 1
    in_skip = False
    skip_level = 0
    in_fence = False

    def flush(end_line: int):
        nonlocal cur_lines, cur_chars
        if cur_lines:
            chunks.append(
                {
                    "id": f"chunk_{len(chunks) + 1:02d}",
                    "start_line": cur_start,
                    "end_line": end_line,
                    "chars": cur_chars,
                    "text": "\n".join(cur_lines),
                }
            )
            cur_lines = []
            cur_chars = 0

    for idx, raw in enumerate(lines, start=1):
        stripped = raw.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence

        if not in_fence:
            m_hd = re.match(r"^(#{1,6})\s+(.*)$", raw)
            if m_hd:
                lvl = len(m_hd.group(1))
                title = m_hd.group(2).strip()
                if in_skip and lvl <= skip_level:
                    in_skip = False
                if not in_skip and any(p.search(title) for p in skip_pats):
                    flush(idx - 1)
                    in_skip = True
                    skip_level = lvl
                    continue
                if not in_skip and cur_lines and cur_chars >= max_chars * 0.65 and lvl <= 2:
                    flush(idx - 1)
                    cur_start = idx

        if in_skip:
            continue

        if not cur_lines:
            cur_start = idx
        tagged = f"[{doc_id}:L{idx}] {raw}" if raw.strip() else ""
        if tagged:
            cur_lines.append(tagged)
            cur_chars += len(tagged) + 1
            if cur_chars >= max_chars:
                flush(idx)

    flush(len(lines))
    return chunks


def main():
    ap = argparse.ArgumentParser(description="Chunk a Markdown document for coedit reviewers")
    ap.add_argument("--doc", required=True, help="Path to source Markdown file")
    ap.add_argument("--session-dir", required=True, help="Session working directory")
    ap.add_argument("--max-chars", type=int, default=12000, help="Target max characters per chunk")
    ap.add_argument("--doc-id", default="doc", help="Document prefix id (default: doc)")
    ap.add_argument(
        "--skip-heading",
        action="append",
        default=[],
        help="Regex of heading titles to skip (repeatable, e.g. '^참고문헌$')",
    )
    args = ap.parse_args()

    doc_path = pathlib.Path(args.doc).resolve()
    sess_dir = pathlib.Path(args.session_dir).resolve()
    lines = doc_path.read_text(encoding="utf-8").splitlines()
    chunks = build_chunks(lines, max_chars=args.max_chars, doc_id=args.doc_id, skip_headings=args.skip_heading)

    chunks_dir = sess_dir / "chunks"
    chunks_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "doc_path": str(doc_path),
        "doc_id": args.doc_id,
        "total_lines": len(lines),
        "chunks": [],
    }
    for ch in chunks:
        cpath = chunks_dir / f"{ch['id']}.txt"
        atomic_write(cpath, ch["text"] + "\n")
        manifest["chunks"].append(
            {
                "id": ch["id"],
                "path": str(cpath),
                "start_line": ch["start_line"],
                "end_line": ch["end_line"],
                "chars": ch["chars"],
            }
        )

    prompt_path = sess_dir / "reviewer_prompt_template.txt"
    if not prompt_path.exists():
        atomic_write(prompt_path, DEFAULT_PROMPT_TEMPLATE)

    manifest_path = sess_dir / "chunks_manifest.json"
    atomic_write(manifest_path, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    print(f"Created {len(chunks)} chunks in {chunks_dir} (manifest: {manifest_path})")


if __name__ == "__main__":
    main()
