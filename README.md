# coedit

긴 마크다운 문서(논문, 보고서, 기술 블로그, 기획서 등)를 브라우저 워크벤치에서 AI 에이전트와 문장·문단 단위로 협업 편집하는 범용 Agent Skill입니다.

![coedit 3단 협업 편집 워크벤치 화면](assets/workbench-screenshot.jpg)

## 핵심 개념

- **`host` (호스트 CLI):** 사용자와 대화하며 설정을 관리하고, 워크벤치를 띄우며, 웹 UI에서 보낸 질문에 실시간으로 답하고 수정 제안을 남기는 기본 CLI (`agy`, `claude`, `codex`, `gemini`, `custom` 교체 가능).
- **`reviewers` (리뷰어):** 워크벤치를 열기 전 원고를 미리 검토해 1차 지적과 제안 표현을 생성하는 모델 목록 (`0`개~`N`개 교체 가능).
- **협업 편집 흐름:** `1. 모델 지적 확인` → `2. 에이전트 논의 · 제안 받기` → `3. 내 수정안 다듬기 · 인라인 diff 확정` → `원고 반영`.

## 설치 (공용 스킬 경로 연결)

```bash
git clone https://github.com/ysys143/coedit.git
mkdir -p ~/.agents/skills
ln -s "$PWD/coedit" ~/.agents/skills/coedit
```

## 빠른 시작 (CLI 대화 예시)

호스트 CLI에서 자연어로 설정하고 실행합니다:

- `"coedit 설정 보여줘"`
- `"coedit 호스트는 agy, 리뷰어는 claude와 codex로 설정해줘"`
- `"리뷰어 없이 이 문서 coedit으로 열어줘: docs/draft.md"`
- `"coedit에서 확정한 수정안을 원본에 반영해줘"`

## 구조

```text
coedit/
├── SKILL.md                    # 에이전트 스킬 진입점
├── assets/
│   ├── workbench_template.html  # 3단 협업 편집 웹 UI 템플릿
│   └── workbench-screenshot.jpg # 워크벤치 화면 스크린샷
├── references/
│   ├── config-schema.md        # 설정 스키마 (host / reviewers / server / ui)
│   ├── reviewer-contract.md    # 리뷰어 JSON 규약 및 어댑터 가이드
│   └── host-adapters.md        # 호스트 CLI별 운용 가이드
└── scripts/
    ├── coedit_lib.py           # 공용 유틸리티
    ├── config_cli.py           # 대화형 설정 CLI
    ├── chunk_doc.py            # 원고 청크 분할
    ├── run_reviewers.py        # 리뷰어 실행기 (claude/codex/command/host-subagent)
    ├── merge_reviews.py        # 다중 리뷰어 원문 검증·합의 병합
    ├── build_workbench.py      # 자급형 HTML 워크벤치 빌드
    ├── serve_workbench.py      # 실시간 저장·질문 큐 HTTP 서버
    ├── watch_inbox.py          # 리액티브 질문 감시 스크립트
    ├── post_reply.py           # 호스트 CLI 답변·제안 게시
    └── apply_edits.py          # 확정 수정안 마크다운 반영
```
