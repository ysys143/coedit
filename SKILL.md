---
name: coedit
description: "문서 전반(논문·보고서·블로그·마크다운)을 웹 워크벤치에서 에이전트와 문장·문단 단위로 협업 편집한다. 호스트 CLI와 사전 리뷰어 모델을 자유롭게 교체하며 대화로 설정하고, 1차 지적 확인 → 에이전트 논의·제안 받기 → 직접 수정·인라인 diff 확정 → 원고 반영까지 수행한다. Triggers: coedit, 협업 편집, 교열 워크벤치, 문장별 교열, 원고 리뷰 도구, coedit 설정."
---

# coedit — 범용 문서 협업 편집 워크벤치

`coedit`은 임의의 마크다운 문서를 문장·문단 단위의 3단 웹 워크벤치로 띄워, 사용자가 **1차 모델 지적 확인 → 에이전트와 대화·제안 받기 → 내 수정안 다듬기·인라인 diff 확정 → 원고 반영**까지 한 흐름으로 편집하도록 돕는 범용 스킬입니다.

## 핵심 역할 분리

- **`host` (호스트 CLI):** 지금 사용자와 대화하며 설정을 바꾸고, 워크벤치를 띄우며, 웹 UI에서 들어오는 질문·고민에 실시간으로 답하고 제안 문장을 돌려주는 기본 CLI (`agy`, `claude`, `codex`, `gemini`, `custom` 교체 가능).
- **`reviewers` (리뷰어):** 워크벤치를 열기 전에 원고 전체를 훑어 1차 지적과 제안 표현을 뽑아 주는 모델 목록 (`0`개~`N`개 자유 교체 가능). `0`개면 1차 감사 없이 바로 협업 편집을 시작합니다.

모든 스크립트는 이 스킬 디렉터리 기준 `scripts/` 아래에 있으며, 표준 라이브러리 Python 3만으로 동작합니다.
세부 스키마·어댑터는 필요할 때만 참조 문서를 읽습니다:
- 설정 스키마: `references/config-schema.md`
- 리뷰어 출력 규약·커스텀 러너: `references/reviewer-contract.md`
- 호스트 CLI별 백그라운드·응답 매핑: `references/host-adapters.md`

## 1. 대화형 설정 (호스트 CLI에서 대화로 관리)

사용자는 JSON을 직접 편집하지 않습니다. 호스트 CLI가 `scripts/config_cli.py`로 전역(`~/.config/coedit/config.json`) 또는 프로젝트(`<workspace>/.coedit/config.json`) 설정을 조회·갱신합니다.

### 시작 전 설정 확인

```bash
python3 <SKILL_DIR>/scripts/config_cli.py show --project-dir <WORKSPACE>
```

- 전역·프로젝트 설정이 모두 없으면(최초 실행), 현재 실행 중인 호스트 CLI를 기본값으로 제안하며 짧은 대화로 세 가지만 확인한 뒤 저장합니다:
  1. `host` CLI (기본: 현재 실행 중인 CLI, 예: `agy` / `claude` / `codex`)
  2. `reviewers` 구성 (예: 리뷰어 없이 바로 시작 / 호스트 서브에이전트 / `claude`·`codex`·`command` 조합)
  3. 서버 바인딩 주소 (로컬 전용 `127.0.0.1:8765` vs Tailscale/LAN IP)
- 이미 설정이 있으면 묻지 않고 현재 설정을 한 줄로 요약한 뒤 진행합니다.

### 설정 변경 요청 처리

사용자가 대화 중 설정 변경을 요청하면 즉시 `config_cli.py`를 실행하고 변경 결과를 요약합니다.

- 호스트 교체: `python3 <SKILL_DIR>/scripts/config_cli.py set-host <agy|claude|codex|gemini|custom>`
- 리뷰어 추가/교체: `python3 <SKILL_DIR>/scripts/config_cli.py add-reviewer --id <id> --label "<표시명>" --runner <host-subagent|claude|codex|command> [--model <model>] [--focus <cats>] [--cmd-template "<cmd>"]`
- 리뷰어 제거 / 전체 비우기: `remove-reviewer <id>` 또는 `clear-reviewers`
- 서버 주소·포트: `set-server --host <ip> --port <port>`
- 기본 UI 서체·크기: `set-ui --font <gothic|serif> --size <sm|md|lg>`
- 이 프로젝트에만 적용할 때는 `--scope project --project-dir <WORKSPACE>`를 붙입니다.

## 2. 문서 협업 편집 실행 절차

세션 디렉터리(`<SESSION_DIR>`)는 기본적으로 `<WORKSPACE>/.coedit/sessions/<문서명>`(또는 에이전트 스크래치 디렉터리)을 사용합니다.

### 단계 A: (선택) 1차 리뷰어 감사

설정된 활성 `reviewers`가 1개 이상이고 사용자가 사전 감사를 원할 때 실행합니다(`reviewers`가 비어 있으면 단계 B로 바로 이동).

1. 원고 청크 분할:
   ```bash
   python3 <SKILL_DIR>/scripts/chunk_doc.py --doc <DOC_PATH> --session-dir <SESSION_DIR>
   ```
   (참고문헌 등 제외할 섹션이 있으면 `--skip-heading '^참고문헌$'`처럼 반복 지정)
2. 리뷰어 실행:
   ```bash
   python3 <SKILL_DIR>/scripts/run_reviewers.py --session-dir <SESSION_DIR> --project-dir <WORKSPACE>
   ```
   - `runner: claude | codex | command` 리뷰어는 이 스크립트가 병렬 실행합니다.
   - `runner: host-subagent` 리뷰어가 있으면 `<SESSION_DIR>/host_subagent_tasks.json`이 생성됩니다. 호스트 CLI의 내장 서브에이전트로 각 `prompt_path`를 읽어 JSON 결과를 `output_path`에 저장합니다(규약: `references/reviewer-contract.md`).
3. 원문 검증 및 합의 병합:
   ```bash
   python3 <SKILL_DIR>/scripts/merge_reviews.py --doc <DOC_PATH> --session-dir <SESSION_DIR> --project-dir <WORKSPACE>
   ```

### 단계 B: 워크벤치 빌드 및 서버 기동

1. 워크벤치 HTML 빌드:
   ```bash
   python3 <SKILL_DIR>/scripts/build_workbench.py \
     --doc <DOC_PATH> \
     --session-dir <SESSION_DIR> \
     --project-dir <WORKSPACE>
   ```
   (`reviews_merged.json`이 있으면 자동 편입하고, 없으면 리뷰어 없는 직접 협업 편집 모드로 빌드합니다.)
2. 서버를 백그라운드 데몬으로 실행:
   ```bash
   python3 <SKILL_DIR>/scripts/serve_workbench.py \
     --session-dir <SESSION_DIR> \
     --project-dir <WORKSPACE>
   ```
3. 사용자에게 접속 URL(`http://<host>:<port>/`)과 현재 활성 `host` / `reviewers` 구성을 한 줄로 알립니다.

### 단계 C: 실시간 질문 응답 루프

사용자가 웹 UI의 `에이전트 논의 · 제안 받기`에서 의견을 보내면 `<SESSION_DIR>/inbox_queue.json`에 쌓입니다.

1. 호스트 CLI에서 백그라운드 감시를 겁니다(세부 도구 매핑: `references/host-adapters.md`):
   ```bash
   python3 <SKILL_DIR>/scripts/watch_inbox.py --session-dir <SESSION_DIR>
   ```
2. 감시가 질문 JSON과 함께 종료되면, `pending_asks`가 비어 있고 `shutdown_reason`이 들어 있는 경우(호스트 또는 서버 종료)는 감시를 재등록하지 않고 종료합니다. 질문이 있으면 호스트 CLI가 `original`, `current_text`, `paragraph_text`, `critiques`, `opinion`, `history`를 직접 읽고 **간결한 검토 의견**과 **바로 넣을 수 있는 수정 제안 문장(`proposed_text`)**을 작성합니다.
3. 답변을 워크벤치에 게시합니다:
   ```bash
   python3 <SKILL_DIR>/scripts/post_reply.py \
     --session-dir <SESSION_DIR> \
     --req-id <REQ_ID> \
     --key "<KEY>" \
     --reply "<에이전트 의견>" \
     --proposed "<제안 문장>"
   ```
   (줄바꿈·따옴표가 많으면 `--reply-file`, `--proposed-file` 사용)
4. 게시 직후 다시 `watch_inbox.py`를 백그라운드로 걸어 다음 질문을 대기합니다.

### 단계 D: 원고 반영

사용자가 편집을 마치고 반영을 요청하면 먼저 `--dry-run`으로 변경 줄과 unified diff를 확인합니다.

```bash
python3 <SKILL_DIR>/scripts/apply_edits.py --session-dir <SESSION_DIR> --dry-run
```

변경 내역을 요약한 뒤, 사용자 요청에 따라 새 파일(`--output <OUT_PATH>`) 또는 원본 덮어쓰기(`--in-place`, 자동 `.coedit.bak` 백업 생성)로 반영합니다.

## 안전 원칙

- **템플릿 고정:** 사용자의 명시적 요청 없이 `assets/workbench_template.html`을 수정하거나 워크벤치 HTML/CSS/JS를 임의로 새로 생성하지 않습니다. 워크벤치는 항상 `scripts/build_workbench.py`로만 빌드합니다.
- **구독 런타임 우선:** 외부 유료 API 키를 임의로 호출하지 않습니다. `host-subagent`, `claude -p`, `codex exec` 등 구독 런타임이나 사용자가 명시적으로 지정한 `command` 러너만 사용합니다.
- **원본 보호:** `apply_edits.py`는 사용자가 명시적으로 반영을 요청할 때만 파일을 수정하며, `--in-place` 실행 시 항상 `.coedit.bak` 백업을 남깁니다.
- **작업 기록 보존:** 모든 편집·논의·지적 해소 이력은 `<SESSION_DIR>/state.json`과 `<SESSION_DIR>/notes.md`에 실시간으로 저장됩니다.
