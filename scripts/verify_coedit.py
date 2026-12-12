#!/usr/bin/env python3
"""Self-contained regression and E2E verification suite for coedit."""

import json
import pathlib
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_ROOT / "scripts"
TEMPLATE_PATH = SKILL_ROOT / "assets" / "workbench_template.html"

REQUIRED_TOKENS = [
    "__PAGE_TITLE__",
    "__BRAND_TITLE__",
    "__HOST_LABEL__",
    "__DOC_NAME__",
    "__NAV_HTML__",
    "__DOC_BLOCKS__",
    "__CONFIG_JSON__",
    "__ANNS_JSON__",
    "__SENTS_JSON__",
    "__PARAS_JSON__",
]


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def run_py(script: str, *args: str) -> str:
    cmd = [sys.executable, str(SCRIPTS_DIR / script), *args]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"{script} failed (rc={r.returncode}):\n{r.stderr}\n{r.stdout}")
    return r.stdout


def check_js_syntax(html_text: str, tmp_dir: pathlib.Path, name: str) -> None:
    m = re.search(r"<script>(.*)</script>", html_text, re.S)
    assert m, f"Missing <script> tag in {name}"
    js_path = tmp_dir / f"{name}.js"
    js_path.write_text(m.group(1), encoding="utf-8")
    r = subprocess.run(["node", "--check", str(js_path)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"node --check failed for {name}:\n{r.stderr}")


def main() -> None:
    # 1. Verify SKILL.md and template placeholder integrity
    skill_bytes = len((SKILL_ROOT / "SKILL.md").read_bytes())
    assert skill_bytes < 24000, f"SKILL.md exceeds 24KB budget: {skill_bytes}"
    tpl = TEMPLATE_PATH.read_text(encoding="utf-8")
    for tok in REQUIRED_TOKENS:
        cnt = tpl.count(tok)
        assert cnt == 1, f"Template token {tok} expected 1 occurrence, found {cnt}"
    print(f"[PASS] Template integrity (10/10 placeholders once each) & SKILL.md ({skill_bytes}B)")

    tmp = pathlib.Path(tempfile.mkdtemp(prefix="coedit_verify_"))
    try:
        proj = tmp / "proj"
        proj.mkdir()
        doc = proj / "draft.md"
        # Include literal __CONFIG_JSON__ inside document text to verify single-pass substitution safety
        doc.write_text(
            "# 협업 편집 회귀 테스트\n\n"
            "## 1. 서론\n\n"
            "이 문장은 거버넌스된 개방과 `__CONFIG_JSON__` 리터럴을 함께 다룬다. 두 번째 문장이다.[^1]\n\n"
            "- 목록 항목 문장도 편집된다.\n\n"
            "> 인용 문단도 정상 표시된다.\n\n"
            "| 구분 | 설명 |\n"
            "| --- | --- |\n"
            "| 항목 A | 표 셀 문장도 수정 가능하다. |\n\n"
            "```python\nprint('__ANNS_JSON__')\n```\n\n"
            "[^1]: 각주 문장이다.\n\n"
            "## 참고문헌\n\n"
            "Doe, J. (2026). Example.\n",
            encoding="utf-8",
        )

        port = free_port()

        # 2. Config CLI
        run_py("config_cli.py", "--scope", "project", "--project-dir", str(proj), "init", "--host", "claude", "--port", str(port))
        run_py("config_cli.py", "--scope", "project", "--project-dir", str(proj), "set-host", "agy")
        run_py("config_cli.py", "--scope", "project", "--project-dir", str(proj), "add-reviewer", "--id", "rev_a", "--label", "Reviewer A", "--runner", "host-subagent", "--focus", "awkward_korean,clarity")
        run_py("config_cli.py", "--scope", "project", "--project-dir", str(proj), "add-reviewer", "--id", "rev_b", "--label", "Reviewer B", "--runner", "command", "--cmd-template", "echo '{}' > {output_file}")
        run_py("config_cli.py", "--scope", "project", "--project-dir", str(proj), "set-ui", "--font", "gothic", "--size", "sm")
        cfg_out = json.loads(run_py("config_cli.py", "--project-dir", str(proj), "show"))
        cfg_out_after = json.loads(run_py("config_cli.py", "show", "--project-dir", str(proj)))
        assert cfg_out["effective_config"]["host"]["cli"] == "agy"
        assert cfg_out_after["effective_config"]["host"]["cli"] == "agy"
        assert len(cfg_out["effective_config"]["reviewers"]) == 2
        print("[PASS] config_cli.py (pre & post subcommand --project-dir)")

        # 3. Chunking
        sess = proj / ".coedit" / "sessions" / "draft"
        run_py("chunk_doc.py", "--doc", str(doc), "--session-dir", str(sess), "--skip-heading", "^참고문헌$")
        manifest = json.loads((sess / "chunks_manifest.json").read_text(encoding="utf-8"))
        assert len(manifest["chunks"]) == 1
        assert "Doe, J." not in pathlib.Path(manifest["chunks"][0]["path"]).read_text(encoding="utf-8")
        print("[PASS] chunk_doc.py")

        # 4. Merge reviews (consensus + auto-relocation)
        (sess / "review_out" / "rev_a").mkdir(parents=True)
        (sess / "review_out" / "rev_b").mkdir(parents=True)
        (sess / "review_out" / "rev_a" / "chunk_01.json").write_text(json.dumps({
            "items": [{
                "loc": "doc:L5",
                "category": "awkward_korean",
                "severity": "high",
                "expr": "거버넌스된 개방",
                "quote": "이 문장은 거버넌스된 개방과 `__CONFIG_JSON__` 리터럴을 함께 다룬다.",
                "issue": "직역 조어다.",
                "suggestion": "관리된 개방",
            }]
        }, ensure_ascii=False), encoding="utf-8")
        (sess / "review_out" / "rev_b" / "chunk_01.json").write_text(json.dumps({
            "items": [
                {
                    "loc": "doc:L99",
                    "category": "clarity",
                    "severity": "medium",
                    "expr": "거버넌스된 개방",
                    "quote": "이 문장은 거버넌스된 개방과 `__CONFIG_JSON__` 리터럴을 함께 다룬다.",
                    "issue": "정의 없는 표현이다.",
                    "suggestion": "규범적으로 관리된 개방",
                },
                {
                    "loc": "doc:L13",
                    "category": "clarity",
                    "severity": "low",
                    "expr": "표 셀 문장도 수정 가능하다.",
                    "quote": "표 셀 문장도 수정 가능하다.",
                    "issue": "더 간결히 쓸 수 있다.",
                    "suggestion": "표 셀도 바로 고칠 수 있다.",
                },
            ]
        }, ensure_ascii=False), encoding="utf-8")
        run_py("merge_reviews.py", "--doc", str(doc), "--session-dir", str(sess), "--project-dir", str(proj))
        merged = json.loads((sess / "reviews_merged.json").read_text(encoding="utf-8"))
        assert len(merged["annotations"]) == 2
        assert any(a["consensus"] and a["loc"] == "doc:L5" for a in merged["annotations"])
        print("[PASS] merge_reviews.py")

        # 5. Build workbench (2-reviewer & 0-reviewer) + literal token preservation + JS check
        run_py("build_workbench.py", "--doc", str(doc), "--session-dir", str(sess), "--project-dir", str(proj))
        html_full = (sess / "web" / "index.html").read_text(encoding="utf-8")
        assert "<code>__CONFIG_JSON__</code>" in html_full, "Document literal __CONFIG_JSON__ was corrupted!"
        assert "print(&#x27;__ANNS_JSON__&#x27;)" in html_full, "Code fence literal __ANNS_JSON__ was corrupted!"
        check_js_syntax(html_full, tmp, "two_reviewers")

        sess0 = proj / ".coedit" / "sessions" / "draft_norev"
        run_py("build_workbench.py", "--doc", str(doc), "--session-dir", str(sess0), "--project-dir", str(proj))
        html0 = (sess0 / "web" / "index.html").read_text(encoding="utf-8")
        check_js_syntax(html0, tmp, "zero_reviewers")
        print("[PASS] build_workbench.py (2-rev & 0-rev + single-pass token safety + node --check)")

        # 6. Server + watcher heartbeat lifecycle + /api/health + /api/ask + watch_inbox + post_reply + /api/batch + /api/notes
        srv = subprocess.Popen(
            [
                sys.executable,
                str(SCRIPTS_DIR / "serve_workbench.py"),
                "--session-dir",
                str(sess),
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--heartbeat-ttl",
                "0.8",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            time.sleep(0.5)
            base_url = f"http://127.0.0.1:{port}"
            with urllib.request.urlopen(f"{base_url}/") as resp:
                assert resp.status == 200

            # 6a. Before watch_inbox starts -> disconnected
            with urllib.request.urlopen(f"{base_url}/api/health") as resp:
                h0 = json.loads(resp.read().decode("utf-8"))
                assert h0["ok"] and h0["watcher"]["state"] == "disconnected" and not h0["watcher"]["alive"]

            # 6b. Start live watch_inbox.py -> watching
            watcher_proc = subprocess.Popen(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "watch_inbox.py"),
                    "--session-dir",
                    str(sess),
                    "--interval",
                    "0.1",
                    "--heartbeat-interval",
                    "0.2",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            try:
                time.sleep(0.35)
                with urllib.request.urlopen(f"{base_url}/api/health") as resp:
                    h1 = json.loads(resp.read().decode("utf-8"))
                    assert h1["watcher"]["state"] == "watching" and h1["watcher"]["alive"], f"Unexpected health: {h1}"
                with urllib.request.urlopen(f"{base_url}/api/state") as resp:
                    st_live = json.loads(resp.read().decode("utf-8"))
                    assert st_live["watcher"]["state"] == "watching" and st_live["watcher"]["alive"]

                # 6c. Submit /api/ask -> live watcher wakes, exits 0 with JSON, heartbeat transitions to processing
                ask_body = json.dumps({
                    "kind": "sentence",
                    "key": "doc:L5:S1",
                    "loc": "doc:L5",
                    "section": "1. 서론",
                    "original": "이 문장은 거버넌스된 개방과 `__CONFIG_JSON__` 리터럴을 함께 다룬다.",
                    "current_text": "이 문장은 거버넌스된 개방과 `__CONFIG_JSON__` 리터럴을 함께 다룬다.",
                    "opinion": "표현을 다듬어줘",
                }).encode("utf-8")
                req = urllib.request.Request(f"{base_url}/api/ask", data=ask_body, headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req) as resp:
                    assert json.loads(resp.read().decode("utf-8"))["ok"]

                w_out, w_err = watcher_proc.communicate(timeout=5)
                assert watcher_proc.returncode == 0, f"watch_inbox failed: {w_err}"
                watched = json.loads(w_out)
                assert len(watched["pending_asks"]) == 1
                req_id = watched["pending_asks"][0]["req_id"]

                with urllib.request.urlopen(f"{base_url}/api/health") as resp:
                    h2 = json.loads(resp.read().decode("utf-8"))
                    assert h2["watcher"]["state"] == "processing" and h2["watcher"]["alive"], f"Unexpected processing health: {h2}"
            finally:
                if watcher_proc.poll() is None:
                    watcher_proc.terminate()
                    watcher_proc.wait(timeout=3)

            # 6d. Negative staleness test (simulated crash / missed re-arm) -> stale
            hb_path = sess / "watcher.heartbeat"
            hb_stale = json.loads(hb_path.read_text(encoding="utf-8"))
            hb_stale["status"] = "watching"
            hb_stale["ts_epoch"] = time.time() - 10.0
            hb_path.write_text(json.dumps(hb_stale), encoding="utf-8")
            with urllib.request.urlopen(f"{base_url}/api/health") as resp:
                h3 = json.loads(resp.read().decode("utf-8"))
                assert h3["watcher"]["state"] == "stale" and not h3["watcher"]["alive"], f"Expected stale: {h3}"

            run_py(
                "post_reply.py", "--session-dir", str(sess), "--req-id", req_id, "--key", "doc:L5:S1",
                "--reply", "직역 조어를 풀어 쓰면 자연스럽습니다.",
                "--proposed", "이 문장은 관리된 개방과 `__CONFIG_JSON__` 리터럴을 함께 다룬다.",
            )
            watched_after = json.loads(run_py("watch_inbox.py", "--session-dir", str(sess), "--once"))
            assert len(watched_after["pending_asks"]) == 0

            # 6e. Clean SIGTERM on idle watcher -> immediately disconnected
            watcher_proc2 = subprocess.Popen(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "watch_inbox.py"),
                    "--session-dir",
                    str(sess),
                    "--interval",
                    "0.1",
                    "--heartbeat-interval",
                    "0.2",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            try:
                time.sleep(0.35)
                with urllib.request.urlopen(f"{base_url}/api/health") as resp:
                    h_rearm = json.loads(resp.read().decode("utf-8"))
                    assert h_rearm["watcher"]["state"] == "watching" and h_rearm["watcher"]["alive"]
                watcher_proc2.terminate()
                watcher_proc2.wait(timeout=3)
            finally:
                if watcher_proc2.poll() is None:
                    watcher_proc2.kill()
            with urllib.request.urlopen(f"{base_url}/api/health") as resp:
                h4 = json.loads(resp.read().decode("utf-8"))
                assert h4["watcher"]["state"] == "disconnected" and not h4["watcher"]["alive"], f"Expected disconnected after SIGTERM: {h4}"

            batch_body = json.dumps({
                "ops": [
                    {"kind": "sentence", "key": "doc:L5:S1", "data": {
                        "original": "이 문장은 거버넌스된 개방과 `__CONFIG_JSON__` 리터럴을 함께 다룬다.",
                        "edited_text": "이 문장은 관리된 개방과 `__CONFIG_JSON__` 리터럴을 함께 다룬다.",
                        "checked": True, "loc": "doc:L5", "section": "1. 서론",
                    }},
                    {"kind": "sentence", "key": "doc:L13:C2", "data": {
                        "original": "표 셀 문장도 수정 가능하다.",
                        "edited_text": "표 셀도 바로 고칠 수 있다. |",
                        "loc": "doc:L13", "section": "1. 서론",
                    }},
                    {"kind": "annotation", "key": "C001", "data": {"resolved": True, "loc": "doc:L5", "title": "거버넌스된 개방"}},
                ]
            }).encode("utf-8")
            req2 = urllib.request.Request(f"{base_url}/api/batch", data=batch_body, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req2) as resp:
                assert json.loads(resp.read().decode("utf-8"))["ok"]

            with urllib.request.urlopen(f"{base_url}/api/notes") as resp:
                assert "관리된 개방과" in resp.read().decode("utf-8")
            print("[PASS] serve_workbench + watcher heartbeat (disconnected/watching/processing/stale/SIGTERM) + /api/health + /api/ask + post_reply + /api/batch")
        finally:
            srv.terminate()
            srv.wait(timeout=3)

        # 7. apply_edits.py (clean apply + table pipe sanitization + strict warning guardrails)
        dry = run_py("apply_edits.py", "--session-dir", str(sess), "--dry-run", "--strict")
        assert "doc:L5 (sentence)" in dry and "doc:L13 (table)" in dry
        out_doc = proj / "draft_coedited.md"
        run_py("apply_edits.py", "--session-dir", str(sess), "--output", str(out_doc), "--strict")
        patched = out_doc.read_text(encoding="utf-8")
        assert "이 문장은 관리된 개방과 `__CONFIG_JSON__` 리터럴을 함께 다룬다. 두 번째 문장이다.[^1]" in patched
        assert "| 항목 A | 표 셀도 바로 고칠 수 있다. |" in patched
        assert "| |" not in patched

        # 8. Negative regression: duplicate sentence & parenthetical editorial memo must fail --strict
        bad_sess = proj / ".coedit" / "sessions" / "draft_bad"
        shutil.copytree(sess, bad_sess)
        bad_state_path = bad_sess / "state.json"
        bad_st = json.loads(bad_state_path.read_text(encoding="utf-8"))
        bad_st["sentences"]["doc:L5:S1"]["edited_text"] = (
            "이 문장은 관리된 개방과 `__CONFIG_JSON__` 리터럴을 함께 다룬다. "
            "두 번째 문장이다(또는 다른 표현). 두 번째 문장이다."
        )
        bad_state_path.write_text(json.dumps(bad_st, ensure_ascii=False, indent=2), encoding="utf-8")
        bad_proc = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "apply_edits.py"), "--session-dir", str(bad_sess), "--dry-run", "--strict"],
            capture_output=True,
            text=True,
        )
        assert bad_proc.returncode == 2, f"Expected --strict failure (rc=2), got {bad_proc.returncode}:\n{bad_proc.stdout}"
        assert "duplicate sentence" in bad_proc.stdout
        assert "editorial memo" in bad_proc.stdout

        # 9. Workbench JS helper runtime verification (table pipe strip, paragraph promotion, edit preservation, phrase-vs-sentence)
        js_m = re.search(r"(function preserveFootnotes\(.*?function computeAppliedText\(.*?\n\})", html_full, re.S)
        assert js_m, "Missing guardrail helpers in built workbench HTML"
        node_test = (
            "const PARAS = {\n"
            "  'doc:L10': {\n"
            "    original: 'First, original opening sentence. Second, middle context sentence. Third, paragraph-level evidence cross-check records, along with the verification and typesetting scripts, are archived separately and available upon request. Fourth, closing sentence.',\n"
            "    sent_ids: ['doc:L10:S1', 'doc:L10:S2', 'doc:L10:S3', 'doc:L10:S4']\n"
            "  }\n"
            "};\n"
            "const SENTS = {\n"
            "  'doc:L10:S1': { original: 'First, original opening sentence.' },\n"
            "  'doc:L10:S2': { original: 'Second, middle context sentence.' },\n"
            "  'doc:L10:S3': { original: 'Third, paragraph-level evidence cross-check records, along with the verification and typesetting scripts, are archived separately and available upon request.' },\n"
            "  'doc:L10:S4': { original: 'Fourth, closing sentence.' }\n"
            "};\n"
            "const userState = {\n"
            "  sentences: { 'doc:L10:S1': { edited_text: 'First, user already polished this opening sentence.', updated_at: '2026-12-13 01:00:00' } },\n"
            "  paragraphs: {}\n"
            "};\n"
            + js_m.group(1)
            + "\n"
            # 9a. Table pipe strip
            + "if (sanitizeTableCellText('셀 값 |') !== '셀 값') process.exit(11);\n"
            # 9b. Multi-sentence sibling overlap detection + no false positive on length-only rewrite
            + "const para = '첫 문장입니다. 둘째 문장은 핵심 조건을 자세히 설명합니다. 셋째 문장은 최종 결론입니다. 넷째 문장은 보충 설명입니다.';\n"
            + "const sugOverlap = '둘째 문장은 핵심 조건을 자세히 설명합니다. 셋째 문장을 더 구체화한 최종 결론입니다.';\n"
            + "if (!suggestionNeedsParagraphScope(sugOverlap, para, '셋째 문장은 최종 결론입니다.')) process.exit(12);\n"
            + "if (suggestionNeedsParagraphScope('짧은 문장 하나를 두 문장으로 늘렸습니다. 형제 문장과는 전혀 겹치지 않습니다.', para, '첫 문장입니다.')) process.exit(13);\n"
            # 9c. Abbreviations must not falsely split into multiple sentences
            + "if (splitRoughSentences('Use e.g. Fig. 1 and Sec. 2 to verify the result.').length !== 1) process.exit(14);\n"
            # 9d. Screenshot regression: phrase expr + full-sentence suggestion must stay in sentence scope and preserve prior S1 edit in paragraph mode
            + "const composed = composeCurrentParagraphText('doc:L10');\n"
            + "if (!composed.startsWith('First, user already polished this opening sentence.')) process.exit(15);\n"
            + "const annShot = { span_text: 'paragraph-level evidence cross-check records', quote: SENTS['doc:L10:S3'].original, reviews: { r1: { expr: 'paragraph-level evidence cross-check records', quote: SENTS['doc:L10:S3'].original, suggestion: 'Third, logs of paragraph-level evidence cross-checking, along with the verification and typesetting scripts, are archived separately and available upon request.' } } };\n"
            + "if (suggestionNeedsParagraphScope(annShot.reviews.r1.suggestion, composed, SENTS['doc:L10:S3'].original)) process.exit(16);\n"
            + "const paraApplied = computeAppliedText(composed, annShot, 'r1', true, false);\n"
            + "if (!paraApplied.includes('First, user already polished this opening sentence.')) process.exit(17);\n"
            + "if (!paraApplied.includes('Fourth, closing sentence.')) process.exit(18);\n"
            + "if (!paraApplied.includes('Third, logs of paragraph-level evidence cross-checking')) process.exit(19);\n"
            + "if (paraApplied.includes('Third, Third,')) process.exit(20);\n"
            # 9e. Partial multi-sentence rewrite inside 4-sentence paragraph preserves untouched S1 & S4
            + "const annPartial = { span_text: '셋째 문장은 최종 결론입니다.', quote: '셋째 문장은 최종 결론입니다.', reviews: { r1: { expr: '셋째 문장은 최종 결론입니다.', suggestion: sugOverlap } } };\n"
            + "const partialRes = computeAppliedText(para, annPartial, 'r1', true, false);\n"
            + "if (!partialRes.startsWith('첫 문장입니다.') || !partialRes.endsWith('넷째 문장은 보충 설명입니다.')) process.exit(21);\n"
            # 9f. Full sentence containing ' / ' must not be truncated
            + "const annSlash = { span_text: '검색창', quote: '상단 검색창에서 이동한다.', reviews: { r1: { expr: '검색창', suggestion: '상단 검색창(`Cmd+K` / `Ctrl+K`)에서 바로 이동한다.' } } };\n"
            + "const slashRes = computeAppliedText('상단 검색창에서 이동한다.', annSlash, 'r1', false, false);\n"
            + "if (!slashRes.includes('`Cmd+K` / `Ctrl+K`')) process.exit(22);\n"
            # 9g. Paragraph mode with empty quote & phrase-only span must replace containing sentence, never splice full sentence into phrase
            + "const annNoQuote = { span_text: 'paragraph-level evidence cross-check records', quote: '', reviews: { r1: { expr: 'paragraph-level evidence cross-check records', quote: '', suggestion: 'Third, logs of paragraph-level evidence cross-checking, along with the verification and typesetting scripts, are archived separately and available upon request.' } } };\n"
            + "const noQuoteRes = computeAppliedText(composed, annNoQuote, 'r1', true, false);\n"
            + "if (!noQuoteRes.includes('First, user already polished this opening sentence.') || !noQuoteRes.includes('Fourth, closing sentence.') || noQuoteRes.includes('Third, Third,')) process.exit(23);\n"
            + "console.log('JS_GUARDRAIL_OK');\n"
        )
        js_run = subprocess.run(["node", "-e", node_test], capture_output=True, text=True)
        if js_run.returncode != 0 or "JS_GUARDRAIL_OK" not in js_run.stdout:
            raise RuntimeError(f"JS guardrail runtime test failed (rc={js_run.returncode}): {js_run.stderr} {js_run.stdout}")
        print("[PASS] apply_edits.py (pipe sanitization + --strict duplicate/memo audit + JS guardrail runtime)")

        # 10. Lifecycle E2E: --owner-pid cascade shutdown + --idle-timeout & server.pid cascade shutdown
        life_sess = proj / ".coedit" / "sessions" / "draft_lifecycle"
        shutil.copytree(sess, life_sess)
        (life_sess / "watcher.heartbeat").unlink(missing_ok=True)
        (life_sess / "server.pid").unlink(missing_ok=True)
        (life_sess / "inbox_queue.json").write_text("[]", encoding="utf-8")

        # 10a. Owner PID exit shuts down BOTH server and watcher and removes server.pid
        port_owner = free_port()
        dummy_owner = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        srv_owner = subprocess.Popen(
            [
                sys.executable,
                str(SCRIPTS_DIR / "serve_workbench.py"),
                "--session-dir",
                str(life_sess),
                "--host",
                "127.0.0.1",
                "--port",
                str(port_owner),
                "--owner-pid",
                str(dummy_owner.pid),
                "--idle-timeout",
                "60",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        w_owner = subprocess.Popen(
            [
                sys.executable,
                str(SCRIPTS_DIR / "watch_inbox.py"),
                "--session-dir",
                str(life_sess),
                "--interval",
                "0.1",
                "--heartbeat-interval",
                "0.2",
                "--owner-pid",
                str(dummy_owner.pid),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            time.sleep(0.5)
            assert (life_sess / "server.pid").exists(), "server.pid should be written on startup"
            with urllib.request.urlopen(f"http://127.0.0.1:{port_owner}/api/health") as resp:
                hl = json.loads(resp.read().decode("utf-8"))
                assert hl["server"]["owner_pid"] == dummy_owner.pid
                assert hl["watcher"]["state"] == "watching" and hl["watcher"]["alive"]

            dummy_owner.terminate()
            dummy_owner.wait(timeout=3)

            srv_owner.wait(timeout=4)
            w_owner_out, _ = w_owner.communicate(timeout=4)
            assert srv_owner.returncode == 0, f"server owner-exit rc={srv_owner.returncode}"
            assert w_owner.returncode == 0, f"watcher owner-exit rc={w_owner.returncode}"
            assert not (life_sess / "server.pid").exists(), "server.pid should be removed on shutdown"
            hb_after_owner = json.loads((life_sess / "watcher.heartbeat").read_text(encoding="utf-8"))
            assert hb_after_owner["status"] == "stopped", f"Expected stopped heartbeat, got {hb_after_owner}"
            w_owner_payload = json.loads(w_owner_out)
            assert w_owner_payload["pending_asks"] == []
            assert w_owner_payload["shutdown_reason"] in ("owner_exited", "server_stopped")
        finally:
            for p in (dummy_owner, srv_owner, w_owner):
                if p.poll() is None:
                    p.kill()

        # 10b. Idle timeout (ignoring passive /api/health polls) cascades to server-bound watcher
        port_idle = free_port()
        (life_sess / "watcher.heartbeat").unlink(missing_ok=True)
        (life_sess / "server.pid").unlink(missing_ok=True)
        srv_idle = subprocess.Popen(
            [
                sys.executable,
                str(SCRIPTS_DIR / "serve_workbench.py"),
                "--session-dir",
                str(life_sess),
                "--host",
                "127.0.0.1",
                "--port",
                str(port_idle),
                "--owner-pid",
                "0",
                "--idle-timeout",
                "0.9",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        w_idle = subprocess.Popen(
            [
                sys.executable,
                str(SCRIPTS_DIR / "watch_inbox.py"),
                "--session-dir",
                str(life_sess),
                "--interval",
                "0.1",
                "--heartbeat-interval",
                "0.2",
                "--owner-pid",
                "0",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            time.sleep(0.4)
            with urllib.request.urlopen(f"http://127.0.0.1:{port_idle}/api/health") as resp:
                hi = json.loads(resp.read().decode("utf-8"))
                assert hi["watcher"]["state"] == "watching" and hi["watcher"]["alive"]
            # Wait past idle-timeout without sending any non-health requests
            srv_idle.wait(timeout=4)
            w_idle_out, _ = w_idle.communicate(timeout=4)
            assert srv_idle.returncode == 0
            assert w_idle.returncode == 0
            assert not (life_sess / "server.pid").exists()
            w_idle_payload = json.loads(w_idle_out)
            assert w_idle_payload["pending_asks"] == []
            assert w_idle_payload["shutdown_reason"] == "server_stopped"
            hb_after_idle = json.loads((life_sess / "watcher.heartbeat").read_text(encoding="utf-8"))
            assert hb_after_idle["status"] == "stopped"
        finally:
            for p in (srv_idle, w_idle):
                if p.poll() is None:
                    p.kill()
        print("[PASS] Lifecycle E2E (--owner-pid cascade shutdown + --idle-timeout & server.pid cascade shutdown)")

        print("\nALL COEDIT VERIFICATION CHECKS PASSED.")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
