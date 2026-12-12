# 호스트 CLI 어댑터 가이드

`coedit`의 모든 실행 엔진(`scripts/*.py`)은 순수 Python 표준 라이브러리만 사용하며 특정 AI CLI에 종속되지 않습니다. 호스트 CLI는 다음 네 가지 역할만 수행하면 어떤 CLI든 동일하게 동작합니다.

1. **대화형 설정 관리:** 사용자 요청을 받아 `scripts/config_cli.py`로 `host`, `reviewers`, `server`, `ui`를 조회·변경합니다.
2. **세션 준비 및 빌드:** `chunk_doc.py` → (선택) 리뷰어 실행 → `merge_reviews.py` → `build_workbench.py` 순서로 워크벤치 HTML을 생성합니다.
3. **서버 실행 및 인박스 응답 루프:**
   - 백그라운드로 `serve_workbench.py --session-dir <dir>`를 띄웁니다.
   - `watch_inbox.py --session-dir <dir>`를 백그라운드로 걸어 두면, 사용자가 웹 워크벤치의 `2. 에이전트 논의 · 제안 받기`에서 질문을 보낼 때마다 즉시 JSON을 출력하고 종료합니다.
   - 호스트 CLI는 그 문맥(`original`, `current_text`, `paragraph_text`, `critiques`, `opinion`, `history`)을 읽고 직접 답변과 `proposed_text`를 작성해 `post_reply.py`로 게시한 뒤 다시 `watch_inbox.py`를 겁니다.
4. **최종 반영:** 사용자가 워크벤치에서 문장 수정을 마치면 `apply_edits.py --dry-run`으로 변경 내역을 확인하고, 승인 후 원본 또는 새 파일에 반영합니다.

## 호스트 CLI별 실행 매핑

### Antigravity CLI (`agy`)
- **서브에이전트(`runner: host-subagent`):** `invoke_subagent`로 청크별 병렬 리뷰 수행 후 JSON을 `review_out/<reviewer_id>/`에 저장.
- **서버 실행:** `run_command` (`IsDaemon: true`)로 `serve_workbench.py` 실행.
- **실시간 질문 감시:** `run_command` (`WaitMsBeforeAsync: 500`, `NotificationTimeoutSeconds: 1800`)로 `watch_inbox.py` 실행 → 완료 알림 도착 시 답변 작성 후 `post_reply.py` 호출 → 다시 `watch_inbox.py` 재등록.

### Claude Code (`claude`)
- **서브에이전트(`runner: host-subagent`):** 내장 `Agent` / 서브에이전트 도구로 청크별 병렬 리뷰 수행.
- **서버 실행:** 백그라운드 `Bash` (`run_in_background: true`)로 `serve_workbench.py` 실행.
- **실시간 질문 감시:** 백그라운드 `Bash`로 `watch_inbox.py` 실행 → 완료 시 읽고 `post_reply.py` 호출 → 재등록.

### Codex CLI (`codex`)
- **서브에이전트(`runner: host-subagent`):** 내장 서브에이전트 또는 `run_reviewers.py`의 `codex` 러너 사용.
- **서버 실행 / 감시:** 백그라운드 셸 세션으로 `serve_workbench.py`와 `watch_inbox.py` 실행, 질문 도착 시 `post_reply.py`로 응답.

### 기타 CLI (`gemini`, `custom`)
- 셸 명령 실행이 가능한 모든 CLI에서 동일한 `scripts/*.py` 인터페이스로 동작합니다. 백그라운드 감시가 어려운 환경에서는 사용자가 "웹 질문 확인해줘"라고 말할 때 `watch_inbox.py --once`로 대기 중인 질문을 일괄 조회해 답변합니다.
