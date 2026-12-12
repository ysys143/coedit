# coedit

긴 마크다운 문서(논문, 보고서, 기술 블로그, 기획서 등)를 3단 브라우저 워크벤치에서 AI 에이전트와 문장·문단 단위로 협업 편집하는 범용 Agent Skill입니다.

![coedit 3단 협업 편집 워크벤치 화면](assets/workbench-screenshot.jpg)

## 왜 coedit인가

긴 원고를 터미널 대화창에서만 다듬으면 전체 문맥, 여러 모델의 상충하는 지적, 원문 대비 수정 diff를 한눈에 보기 어렵습니다. `coedit`은 외부 패키지 설치 없이 Python 3만으로 로컬 브라우저 워크벤치를 띄우고, 지금 사용 중인 AI CLI와 실시간으로 연결해 다음 흐름을 한 화면에 통합합니다.

`1. 모델 지적 확인` → `2. 에이전트 논의 · 제안 받기` → `3. 내 수정안 다듬기 · 인라인 diff 확정` → `안전 감사 후 원고 반영`

## 핵심 개념

`coedit`은 **호스트 CLI**와 **사전 리뷰어**를 분리해 원하는 조합으로 자유롭게 교체할 수 있습니다.

- **`host` (호스트 CLI):** 사용자와 대화하며 설정을 관리하고, 워크벤치를 띄우며, 웹 UI에서 보낸 질문에 실시간으로 답변과 수정 제안을 돌려주는 기본 CLI입니다(`agy`, `claude`, `codex`, `gemini`, `custom` 지원).
- **`reviewers` (사전 리뷰어):** 워크벤치를 열기 전 원고 전체를 훑어 1차 지적과 제안 표현을 뽑아 주는 모델 목록입니다(`0`개~`N`개).
  - `0`개: 1차 감사 없이 바로 직접 협업 편집 워크벤치를 엽니다.
  - `2`개 이상: 동일 문장·표현에 대한 중복 지적을 자동으로 **복수 모델 합의(consensus)**로 묶어 우선 표시합니다.
  - 지원 러너: 호스트 내장 서브에이전트(`host-subagent`), `claude`, `codex`, 임의 CLI(`command`).

## 설치 및 시작하기

**요구 사항:** Python 3(표준 라이브러리만 사용, `pip install` 불필요), 호스트 AI CLI 1종.

```bash
git clone https://github.com/ysys143/coedit.git
mkdir -p ~/.agents/skills
ln -s "$PWD/coedit" ~/.agents/skills/coedit
```

설치 후 호스트 CLI에서 JSON 파일을 직접 건드리지 않고 자연어로 설정하고 워크벤치를 엽니다.

| 하고 싶은 일 | 호스트 CLI 대화 예시 |
| --- | --- |
| 현재 설정 확인 | `"coedit 설정 보여줘"` |
| 호스트·리뷰어 구성 | `"coedit 호스트는 agy, 리뷰어는 agy 서브에이전트 2개로 설정해줘"` |
| 다중 모델 리뷰어 조합 | `"coedit 리뷰어를 claude와 codex로 바꿔줘"` |
| 사전 감사 없이 바로 열기 | `"리뷰어 없이 이 문서 coedit으로 열어줘: docs/draft.md"` |
| 교열 워크벤치 열기 | `"coedit으로 posts/article.md 교열 워크벤치 띄워줘"` |
| 확정 수정안 원고 반영 | `"coedit에서 확정한 수정안을 원본에 반영해줘"` |

워크벤치가 뜨면 호스트 CLI가 접속 주소(기본 `http://127.0.0.1:8765/`)를 알려줍니다. 브라우저에서 그 주소를 열어 아래 5단계 순서로 편집합니다.

## 어떻게 쓰나요? (실제 작업 흐름 5단계)

### 1단계. 모델 지적 확인하고 제안 비교하기

중앙 원고에서 밑줄 표시된 문장을 클릭하거나 상단 `이전 / 다음` 버튼으로 이동하면, 우측 **`1. 모델 지적`** 영역에 해당 위치의 지적과 제안 표현이 표시됩니다. 리뷰어가 2개 이상이면 같은 지점을 짚은 의견이 하나의 **복합 지적(합의)** 카드로 묶여 나란히 비교됩니다.

- **`바로 적용`:** 제안 표현을 즉시 반영하고 해당 지적을 `해소됨`으로 체크합니다.
- **`수정안에 넣기`:** 제안 표현을 아래 편집창으로 불러와 직접 다듬은 뒤 확정합니다.
- **`이 문장 / 문단 전체` 전환:** 한 문장만 고칠지 문단 전체를 재구성할지 상단 토글로 전환할 수 있습니다(여러 문장을 포괄하는 제안은 문단 편집 모드로 자동 승격됩니다).

![1단계: 복수 모델 합의 지적 확인 및 제안 비교](assets/step1-consensus.png)

### 2단계. 애매한 문장은 에이전트와 실시간 논의하기

리뷰어 제안을 그대로 넣기 애매하거나 다른 표현 방향을 상의하고 싶을 때는 우측 **`2. 에이전트 논의 · 제안 받기`**에서 바로 질문합니다.

- 빠른 고민 칩(`논리·근거 재검토`, `용어·표현 고민`, `주어·호응 애매`, `삭제·축약 고민` 등)을 고르거나 직접 질문을 적어 `Cmd+Enter`로 전송합니다.
- 호스트 CLI가 현재 문장·전체 문단·리뷰어 지적·이전 대화 이력을 함께 읽고 검토 의견과 **`에이전트 제안 문장`**을 워크벤치로 회신합니다.
- 도착한 제안 문장은 **`수정안에 넣기`** 또는 **`바로 확정`** 버튼으로 한 번에 반영할 수 있습니다.

![2단계: 에이전트 논의 및 실시간 제안 받기](assets/step2-agent-chat.png)

### 3단계. 내 수정안 다듬고 인라인 diff로 확정하기

우측 **`3. 내 수정안 · 확인`**에서 문장이나 문단, 마크다운 표 셀을 직접 편집하면 위쪽 **`원문 대비 변경 미리보기`**에 삭제(빨강)와 추가(초록)가 단어 단위로 실시간 표시됩니다.

- **`수정 확정 (Cmd+S)`** 또는 **`확정 + 완료`**를 누르면 세션의 `state.json`과 `notes.md`에 즉시 저장됩니다.
- 수정된 문단은 중앙 원고에 초록 테두리로 표시되며, 클릭하면 언제든 다시 고치거나 **`원문 복원`**으로 되돌릴 수 있습니다.

![3단계: 문단 단위 편집과 단어별 인라인 diff 미리보기](assets/step3-inline-diff.png)

### 4단계. 필터와 지적 목록으로 우선순위 훑기

원고가 길 때는 좌측 레일의 **리뷰어 출처**(`최우선`, `복수 모델 합의`, 개별 리뷰어)와 **유형**(`어색한 표현`, `논리·근거`, `사실·근거 확인` 등) 필터를 조합해 우측 **`지적 목록`** 탭에서 중요한 지적부터 순서대로 처리합니다. 상단 검색창(`Cmd+K` / `Ctrl+K`)으로 키워드나 줄번호(`L82`)로 바로 이동할 수도 있습니다.

![4단계: 복수 모델 합의 필터와 지적 목록 탭](assets/step4-critique-list.png)

### 5단계. 내 작업 탭에서 최종 점검 후 원고에 반영하기

편집을 마치면 우측 **`내 작업`** 탭에서 `고민`, `수정`, `지적 해소`, `완료` 건수와 전체 수정 목록을 한 번에 점검합니다.

![5단계: 내 작업 탭에서 전체 수정 내역 최종 점검](assets/step5-my-work.png)

이후 호스트 CLI에 `"coedit에서 확정한 수정안을 원본에 반영해줘"`라고 요청하면, CLI가 먼저 `--dry-run --strict`로 unified diff와 안전 감사(문단 내 중복 문장, 표 깨짐, 괄호 편집 메모 잔존 여부)를 확인한 뒤 새 파일 저장 또는 `.coedit.bak` 백업 생성 후 원본 마크다운에 반영합니다.

## 기술 상세

<details>
<summary><strong>브릿지 작동 방식 (브라우저 ↔ 호스트 CLI 파일 큐 아키텍처)</strong></summary>

`coedit`은 별도 웹소켓 서버, 외부 API 키, CLI 전용 SDK에 의존하지 않습니다. 브라우저 워크벤치와 호스트 CLI(`agy`, `claude`, `codex`, `gemini` 등)를 **세션 디렉터리 안의 파일 기반 큐(`inbox_queue.json`)와 `fcntl` 파일 락(`state.lock`)**으로 연결하는 경량 브릿지 구조를 사용합니다. 덕분에 어떤 AI CLI든 현재 세션의 맥락과 구독 런타임을 그대로 유지한 채 브라우저와 실시간으로 대화할 수 있습니다.

```mermaid
sequenceDiagram
    participant U as 브라우저 워크벤치
    participant S as serve_workbench.py
    participant F as 세션 파일 큐
    participant W as watch_inbox.py
    participant H as 호스트 CLI
    participant P as post_reply.py

    U->>S: POST /api/ask (문맥 + 사용자 질문)
    S->>F: state.lock 획득 후 state.json(pending) + inbox_queue.json 적재
    S-->>U: 200 OK (req_id, pending: true)
    loop pending 스레드가 있을 때만 1.2s 간격
        U->>S: GET /api/state
    end
    W->>F: inbox_queue.json 감지 (0.35s 간격)
    W-->>H: 대기 요청 JSON 출력 후 즉시 종료 (exit 0)
    Note over H: 문맥·지적·대화 이력을 읽고 답변 + proposed_text 작성
    H->>P: post_reply.py --req-id ... --reply ... --proposed ...
    P->>F: state.lock 획득 후 응답 기록(pending: false) + 큐 제거 + notes.md 갱신
    H->>W: watch_inbox.py 재등록 (다음 질문 대기)
    S-->>U: GET /api/state 응답에 에이전트 답변 + 제안 문장 반영 후 폴링 중단
```

**단계별 동작**

1. **질문 전송 (`POST /api/ask`):** 사용자가 워크벤치에서 의견을 보내면 브라우저는 현재 선택 단위(`key`, `kind`), 원문(`original`), 수정 중인 텍스트(`current_text`), 전체 문단(`paragraph_text`), 해당 위치의 리뷰어 지적(`critiques`), 최근 대화 이력(`history`, 최대 6건)을 함께 전송합니다.
2. **원자적 상태·큐 기록 (`serve_workbench.py`):** 서버는 `state.lock` 배타적 락 안에서 `state.json`(해당 스레드 `pending: true`), `notes.md`, `inbox_queue.json`을 임시 파일 작성 후 `os.replace`로 원자적 갱신합니다.
3. **리액티브 기상 (`watch_inbox.py`):** 호스트 CLI가 백그라운드로 걸어 둔 `watch_inbox.py`가 `0.35초` 간격으로 `inbox_queue.json`을 확인하다가 요청이 들어오면 JSON을 stdout으로 출력하고 즉시 종료합니다. 호스트 CLI는 프로세스 종료 알림을 받아 깨어나므로, 에이전트가 유휴 폴링 루프로 토큰을 소비하지 않습니다(백그라운드 감시가 어려운 CLI에서는 `watch_inbox.py --once`로 수동 조회 가능).
4. **호스트 응답 게시 (`post_reply.py`):** 깨어난 호스트 CLI가 문맥을 검토해 답변과 바로 적용 가능한 `proposed_text`를 작성하고 `post_reply.py`로 게시합니다. 같은 `state.lock` 안에서 `state.json`에 `role: "agent"` 메시지를 기록하고 `pending: false`로 전환한 뒤 `inbox_queue.json`에서 해당 `req_id`를 비웁니다.
5. **브라우저 동기화 & 폴링 자동 종료:** 브라우저는 `pending` 상태인 스레드가 있을 때만 `1.2초` 간격으로 `GET /api/state`를 호출해 응답과 "수정안에 넣기 / 바로 확정" 버튼을 표시하고, 대기 스레드가 0건이 되면 폴링을 자동으로 멈춥니다.

**로컬 HTTP API 및 세션 브릿지 파일**

| 구분 | 이름 | 역할 |
| --- | --- | --- |
| HTTP | `GET /` | 빌드된 자급형 워크벤치 HTML(`web/index.html`) 제공 |
| HTTP | `GET /api/state` · `GET /api/notes` · `GET /api/health` | 현재 `state.json` 동기화, `notes.md` 조회, 워처 하트비트 생존 상태 확인 |
| HTTP | `POST /api/update` · `POST /api/batch` | 문장·문단 수정, 고민 표시, 지적 해소 체크 저장 |
| HTTP | `POST /api/ask` · `POST /api/thread/clear` | 호스트 CLI 질문 큐 적재 및 스레드 초기화 |
| 파일 | `state.json` · `notes.md` | 편집·논의 정본 상태 및 자동 생성 마크다운 기록 |
| 파일 | `inbox_queue.json` · `state.lock` · `watcher.heartbeat` · `server.pid` | 질문 전달 큐, 동시성 파일 락, 워처 생존·만료 하트비트, 서버·호스트 세션 수명 연동 PID |

**브릿지·워처 생명주기:** `serve_workbench.py`와 `watch_inbox.py`는 조상 프로세스에서 호스트 CLI(`agy`, `claude`, `codex`, `gemini`) PID를 자동 감지(`--owner-pid`)해 세션이 종료되면 함께 정리됩니다. 또한 서버는 기본 `3600초`(`--idle-timeout`, `/api/health` 폴링 제외) 유휴 시 자동 종료하며 `server.pid`를 삭제하고, `watch_inbox.py`도 `server.pid` 종료를 감지하면 하트비트를 `stopped`로 마감하고 자동 종료합니다.

</details>

<details>
<summary><strong>설정 계층 및 config_cli.py 명령어</strong></summary>

설정은 세 계층을 깊은 병합(deep merge)으로 결합하며 뒤쪽이 앞쪽을 덮어씁니다.

1. 전역 기본 설정: `~/.config/coedit/config.json`
2. 프로젝트 설정: `<workspace>/.coedit/config.json`
3. 세션 오버라이드: `<session_dir>/config.json`

`--scope project --project-dir <WORKSPACE>` 옵션은 서브커맨드 앞·뒤 어느 위치에 두어도 동작합니다.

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

</details>

<details>
<summary><strong>수동 실행 파이프라인 (스크립트 단계별 호출)</strong></summary>

호스트 CLI는 내부적으로 아래 순서의 스크립트를 호출합니다. 직접 실행해 테스트하거나 커스텀 워크플로에 통합할 수 있습니다.

```bash
# 1. 원고 청크 분할 (참고문헌 등 제외 가능)
python3 scripts/chunk_doc.py --doc docs/draft.md --session-dir .coedit/sessions/draft --skip-heading '^참고문헌$'

# 2. (선택) 설정된 리뷰어 실행 (host-subagent는 host_subagent_tasks.json 생성)
python3 scripts/run_reviewers.py --session-dir .coedit/sessions/draft --project-dir .

# 3. (선택) 원문 위치 검증 및 복수 모델 합의 병합
python3 scripts/merge_reviews.py --doc docs/draft.md --session-dir .coedit/sessions/draft --project-dir .

# 4. 자급형 HTML 워크벤치 빌드 (단일 패스 치환으로 원고 내 리터럴 보호)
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

</details>

<details>
<summary><strong>안전 감사 규칙 및 회귀 테스트 (verify_coedit.py)</strong></summary>

- **원본 보호:** 사용자가 명시적으로 반영을 요청하기 전에는 원본 문서를 수정하지 않으며, `--in-place` 실행 시 항상 `.coedit.bak` 백업을 남깁니다.
- **적용 전 안전 감사 (`apply_edits.py --strict`):**
  - 문단 내 중복·유사 문장(단일 문장 슬롯에 다중 문장 제안이 잘못 들어간 경우) 탐지
  - 마크다운 표 셀 앞뒤 `|` 자동 정리 및 열 개수 불일치 검사
  - `(또는 ...)`, `(이 문단은 합치세요)` 같은 편집 메모·대안 문구 잔존 검사
- **구독 런타임 우선:** 외부 유료 API 키를 임의로 호출하지 않고 `host-subagent`, `claude -p`, `codex exec` 또는 사용자가 명시한 `command` 러너만 실행합니다.
- **회귀 테스트 (`node` 필요):** 아래 명령으로 템플릿 자리표시자 무결성, 단일 패스 치환, JS 구문·가드레일 런타임, HTTP 서버·인박스 루프, `apply_edits.py --strict`를 한 번에 검증합니다.

```bash
python3 scripts/verify_coedit.py
```

</details>

<details>
<summary><strong>저장소 구조 및 참고 문서</strong></summary>

```text
coedit/
├── SKILL.md                        # 에이전트 스킬 진입점
├── README.md                       # 프로젝트 안내 문서
├── assets/
│   ├── workbench_template.html     # 3단 협업 편집 웹 UI 템플릿
│   ├── workbench-screenshot.jpg    # 워크벤치 전체 화면 스크린샷
│   ├── step1-consensus.png         # 1단계: 복수 모델 합의 지적 확인
│   ├── step2-agent-chat.png        # 2단계: 에이전트 논의 · 제안 받기
│   ├── step3-inline-diff.png       # 3단계: 문단 편집 · 인라인 diff
│   ├── step4-critique-list.png     # 4단계: 필터 · 지적 목록 탭
│   └── step5-my-work.png           # 5단계: 내 작업 탭 최종 점검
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

- 설정 필드 전체 스키마: [references/config-schema.md](references/config-schema.md)
- 리뷰어 출력 JSON 규약 및 커스텀 러너 연결: [references/reviewer-contract.md](references/reviewer-contract.md)
- 호스트 CLI(`agy`, `claude`, `codex`, `gemini`)별 실행 매핑: [references/host-adapters.md](references/host-adapters.md)

</details>
