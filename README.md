# coedit

긴 마크다운 문서(논문, 보고서, 기술 블로그, 기획서 등)를 3단 브라우저 워크벤치에서 AI 에이전트와 문장·문단 단위로 협업 편집하는 범용 Agent Skill입니다.

![coedit 3단 협업 편집 워크벤치 화면](assets/workbench-screenshot.jpg)

## 왜 coedit인가

긴 원고를 터미널 대화창에서만 다듬으면 전체 문맥, 여러 모델의 상충하는 지적, 원문 대비 수정 diff를 한눈에 보기 어렵습니다. `coedit`은 외부 패키지 없이 Python 3 표준 라이브러리만으로 로컬 워크벤치 서버를 띄우고, 사용 중인 AI CLI와 실시간 질문 큐(`inbox_queue.json`)로 연결해 다음 흐름을 한 화면에 통합합니다.

`1. 모델 지적 확인` → `2. 에이전트 논의 · 제안 받기` → `3. 내 수정안 다듬기 · 인라인 diff 확정` → `안전 감사 후 원고 반영`

## 핵심 개념

`coedit`은 **호스트 CLI**와 **사전 리뷰어**를 분리해 원하는 조합으로 자유롭게 교체할 수 있습니다.

- **`host` (호스트 CLI):** 사용자와 대화하며 설정을 관리하고, 워크벤치를 빌드·실행하며, 웹 UI에서 들어오는 질문에 실시간으로 답변과 수정 제안(`proposed_text`)을 돌려주는 기본 CLI입니다. (`agy`, `claude`, `codex`, `gemini`, `custom` 지원)
- **`reviewers` (사전 리뷰어):** 워크벤치를 열기 전 원고 전체를 훑어 1차 지적과 제안 표현을 생성하는 모델 목록입니다(`0`개~`N`개).
  - `0`개: 1차 감사 없이 바로 직접 협업 편집 워크벤치를 엽니다.
  - `2`개 이상: `merge_reviews.py`가 동일 문장·표현의 중복 지적을 자동으로 **복수 모델 합의(consensus)**로 묶어 우선 표시합니다.
  - 지원 러너: `host-subagent`(호스트 내장 서브에이전트), `claude`(`claude -p`), `codex`(`codex exec`), `command`(임의 CLI 템플릿).

## 워크벤치 구성

- **좌측 레일:** 문서 목차, 리뷰어 출처·최우선·복수 모델 합의·지적 유형 필터, 키워드·줄번호 검색(`Cmd+K`/`Ctrl+K`), 본문 서체(고딕/명조)·글자 크기 전환.
- **중앙 원고 뷰:** 문장·표 셀·문단 단위 선택, 지적 어구 하이라이트, 문단별 편집 전환 및 완료 체크.
- **우측 협업 패널:**
  1. **모델 지적:** 리뷰어별 지적 사유와 제안 표현 비교, 바로 적용 또는 수정안 불러오기(문단 범위에 걸치는 다중 문장 제안은 문단 편집 모드로 자동 승격, 표 셀 앞뒤 `|` 자동 정리).
  2. **에이전트 논의 · 제안 받기:** 현재 문장·문단 문맥과 함께 고민·질문을 전송하면 호스트 CLI가 검토 의견과 바로 적용 가능한 제안 문장을 회신.
  3. **내 수정안 · 확인:** 원문 대비 인라인 diff 실시간 미리보기, 모든 변경·논의 이력을 세션의 `state.json`과 `notes.md`에 자동 저장.

## 요구 사항 및 설치

- **요구 사항:** Python 3(표준 라이브러리만 사용, `pip install` 불필요), 호스트 AI CLI 1종. (`scripts/verify_coedit.py` 회귀 테스트의 JS 검증에는 `node`가 필요합니다.)
- **설치 (공용 스킬 경로 연결):**

```bash
git clone https://github.com/ysys143/coedit.git
mkdir -p ~/.agents/skills
ln -s "$PWD/coedit" ~/.agents/skills/coedit
```

## 빠른 시작 (CLI 대화 예시)

호스트 CLI에서 JSON 설정 파일을 직접 건드리지 않고 자연어로 설정하고 실행합니다.

| 하고 싶은 일 | 대화 예시 |
| --- | --- |
| 현재 설정 확인 | `"coedit 설정 보여줘"` |
| 호스트·리뷰어 구성 | `"coedit 호스트는 agy, 리뷰어는 agy 서브에이전트 2개로 설정해줘"` |
| 다중 모델 리뷰어 조합 | `"coedit 리뷰어를 claude와 codex로 바꿔줘"` |
| 사전 감사 없이 바로 열기 | `"리뷰어 없이 이 문서 coedit으로 열어줘: docs/draft.md"` |
| 교열 시작 | `"coedit으로 posts/article.md 교열 워크벤치 띄워줘"` |
| 원고 반영 | `"coedit에서 확정한 수정안을 원본에 반영해줘"` |

## 설정 관리 (`config_cli.py`)

설정은 세 계층을 깊은 병합(deep merge)으로 결합하며 뒤쪽이 앞쪽을 덮어씁니다.

1. 전역 기본 설정: `~/.config/coedit/config.json`
2. 프로젝트 설정: `<workspace>/.coedit/config.json`
3. 세션 오버라이드: `<session_dir>/config.json`

주요 CLI 예시 (`--scope project --project-dir <WORKSPACE>`는 서브커맨드 앞·뒤 모두 지원):

```bash
# 현재 유효 설정 확인
python3 scripts/config_cli.py show --project-dir /path/to/workspace

# 호스트 CLI 변경 (agy | claude | codex | gemini | custom)
python3 scripts/config_cli.py set-host agy

# 리뷰어 추가 (호스트 서브에이전트 / 외부 CLI / 커스텀 명령)
python3 scripts/config_cli.py add-reviewer --id agy-style --label "AGY 문체·호응" --runner host-subagent --focus awkward_korean,missing_subject,clarity,tone
python3 scripts/config_cli.py add-reviewer --id agy-logic --label "AGY 논리·구성" --runner host-subagent --focus logic,structure,clarity,fact
python3 scripts/config_cli.py add-reviewer --id claude-rev --label "Claude" --runner claude --model sonnet
python3 scripts/config_cli.py add-reviewer --id gemini-rev --label "Gemini" --runner command --cmd-template 'gemini -p "$(cat {prompt_file})" > {output_file}'

# 리뷰어 비우기 (직접 협업 편집 모드)
python3 scripts/config_cli.py clear-reviewers

# 서버 바인딩 주소·포트 / 기본 UI 서체·크기 변경
python3 scripts/config_cli.py set-server --host 127.0.0.1 --port 8765
python3 scripts/config_cli.py set-ui --font gothic --size sm
```

## 파이프라인 직접 실행

호스트 CLI는 내부적으로 아래 순서의 스크립트를 호출합니다. 직접 실행해 테스트하거나 커스텀 워크플로에 통합할 수 있습니다.

```bash
# 1. 원고 청크 분할 (참고문헌 등 제외 가능)
python3 scripts/chunk_doc.py --doc docs/draft.md --session-dir .coedit/sessions/draft --skip-heading '^참고문헌$'

# 2. (선택) 설정된 리뷰어 실행 (host-subagent는 host_subagent_tasks.json 생성)
python3 scripts/run_reviewers.py --session-dir .coedit/sessions/draft --project-dir .

# 3. (선택) 원문 위치 검증 및 복수 모델 합의 병합
python3 scripts/merge_reviews.py --doc docs/draft.md --session-dir .coedit/sessions/draft --project-dir .

# 4. 자급형 HTML 워크벤치 빌드
python3 scripts/build_workbench.py --doc docs/draft.md --session-dir .coedit/sessions/draft --project-dir .

# 5. 실시간 저장·질문 큐 서버 기동 + 질문 감시 및 답변 게시
python3 scripts/serve_workbench.py --session-dir .coedit/sessions/draft --project-dir .
python3 scripts/watch_inbox.py --session-dir .coedit/sessions/draft
python3 scripts/post_reply.py --session-dir .coedit/sessions/draft --req-id <REQ_ID> --key "<KEY>" --reply "<의견>" --proposed "<제안 문장>"

# 6. 반영 전 안전 감사 및 diff 확인 (--strict: 경고 시 non-zero 종료)
python3 scripts/apply_edits.py --session-dir .coedit/sessions/draft --dry-run --strict

# 7. 원고 반영 (새 파일 또는 .coedit.bak 백업 후 원본 덮어쓰기)
python3 scripts/apply_edits.py --session-dir .coedit/sessions/draft --output docs/draft.coedited.md
python3 scripts/apply_edits.py --session-dir .coedit/sessions/draft --in-place
```

## 안전 장치 및 검증

- **원본 보호:** 사용자가 명시적으로 반영을 요청하기 전에는 원본 문서를 수정하지 않으며, `--in-place` 실행 시 항상 `.coedit.bak` 백업을 남깁니다.
- **적용 전 안전 감사 (`apply_edits.py --strict`):**
  - 문단 내 중복·유사 문장(단일 문장 슬롯에 다중 문장 제안이 잘못 들어간 경우) 탐지
  - 마크다운 표 셀 앞뒤 `|` 자동 정리 및 열 개수 불일치 검사
  - `(또는 ...)`, `(이 문단은 합치세요)` 같은 편집 메모·대안 문구 잔존 검사
- **구독 런타임 우선:** 외부 유료 API 키를 임의로 호출하지 않고 `host-subagent`, `claude -p`, `codex exec` 또는 사용자가 명시한 `command` 러너만 실행합니다.
- **회귀 테스트:** 아래 명령으로 템플릿 자리표시자 무결성, 단일 패스 치환, JS 구문·가드레일 런타임, HTTP 서버·인박스 루프, `apply_edits.py --strict`를 한 번에 검증합니다.

```bash
python3 scripts/verify_coedit.py
```

## 구조

```text
coedit/
├── SKILL.md                        # 에이전트 스킬 진입점
├── README.md                       # 프로젝트 안내 문서
├── assets/
│   ├── workbench_template.html     # 3단 협업 편집 웹 UI 템플릿
│   └── workbench-screenshot.jpg    # 워크벤치 화면 스크린샷
├── references/
│   ├── config-schema.md            # 설정 스키마 (host / reviewers / server / ui)
│   ├── reviewer-contract.md        # 리뷰어 JSON 규약 및 어댑터 가이드
│   └── host-adapters.md            # 호스트 CLI별 운용 가이드
└── scripts/
    ├── coedit_lib.py               # 공용 설정·문장 분할·파일 락 유틸리티
    ├── config_cli.py               # 대화형 설정 CLI
    ├── chunk_doc.py                # 원고 줄번호 청크 분할 및 리뷰어 프롬프트 생성
    ├── run_reviewers.py            # 리뷰어 실행기 (host-subagent / claude / codex / command)
    ├── merge_reviews.py            # 다중 리뷰어 원문 검증·합의 병합
    ├── build_workbench.py          # 단일 패스 치환 기반 HTML 워크벤치 빌드
    ├── serve_workbench.py          # 실시간 저장·질문 큐 HTTP 서버
    ├── watch_inbox.py              # 리액티브 질문 큐 감시 스크립트
    ├── post_reply.py               # 호스트 CLI 답변·제안 문장 게시
    ├── apply_edits.py              # 안전 감사 및 확정 수정안 마크다운 반영
    └── verify_coedit.py            # E2E 및 회귀 검증 스위트
```

## 참고 문서

- 설정 필드 전체 스키마: [references/config-schema.md](references/config-schema.md)
- 리뷰어 출력 JSON 규약 및 커스텀 러너 연결: [references/reviewer-contract.md](references/reviewer-contract.md)
- 호스트 CLI(`agy`, `claude`, `codex`, `gemini`)별 실행 매핑: [references/host-adapters.md](references/host-adapters.md)
