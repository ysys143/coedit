# coedit 설정 스키마 (`config.json`)

## 설정 계층과 우선순위

`coedit`은 세 층위의 설정을 깊은 병합(deep merge)으로 결합합니다. 뒤쪽이 앞쪽을 덮어씁니다.

1. **전역 기본 설정:** `~/.config/coedit/config.json`
2. **프로젝트 설정:** `<workspace>/.coedit/config.json`
3. **세션 오버라이드:** `<session_dir>/config.json`

사용자는 JSON을 직접 편집하지 않고 **호스트 CLI와의 대화**로 설정을 조회·변경합니다. 호스트 CLI는 `scripts/config_cli.py`를 호출해 변경 내용을 저장합니다.

## 전체 필드 구조

```json
{
  "version": 1,
  "host": {
    "cli": "agy",
    "label": "Antigravity CLI",
    "reply_mode": "session_queue"
  },
  "reviewers": [
    {
      "id": "fable",
      "label": "Claude Fable",
      "runner": "claude",
      "model": "",
      "color": "#4E8A5E",
      "focus": ["awkward_korean", "missing_subject"],
      "enabled": true
    },
    {
      "id": "astra",
      "label": "GPT Astra",
      "runner": "codex",
      "model": "",
      "color": "#3D6FB5",
      "focus": ["awkward_korean", "missing_subject"],
      "enabled": true
    }
  ],
  "server": {
    "host": "127.0.0.1",
    "port": 8765
  },
  "ui": {
    "default_font": "gothic",
    "default_size": "sm",
    "reason_chips": [
      "논리·근거 재검토",
      "용어·표현 고민",
      "주어·호응 애매",
      "삭제·축약 고민",
      "독자 질문 대비",
      "원래 의도 유지 필요"
    ]
  },
  "categories": {
    "missing_subject": "주어 누락·호응",
    "awkward_korean": "어색한 표현",
    "clarity": "명료성·가독성",
    "logic": "논리·근거",
    "structure": "구성·흐름",
    "tone": "어조·문체",
    "fact": "사실·근거 확인",
    "cross_cat": "복합 지적",
    "general": "일반 검토"
  }
}
```

## 필드 설명

- **`host`**: 사용자가 지금 대화하며 설정을 조정하고, 웹 워크벤치의 의견·질문에 실시간으로 답하는 기본 CLI.
  - `cli`: `agy` | `claude` | `codex` | `gemini` | `custom`
  - `label`: 화면과 로그에 표시되는 호스트 이름
  - `reply_mode`: 기본값 `session_queue` (`inbox_queue.json` 감시 + `post_reply.py` 게시)
- **`reviewers`**: 원고 전체를 훑어 1차 지적과 제안을 생성하는 모델 목록 (`0`개~`N`개).
  - 빈 배열(`[]`)이면 1차 감사 없이 바로 협업 편집 워크벤치를 엽니다.
  - 2개 이상이면 `merge_reviews.py`가 중복 지적을 자동으로 **복수 모델 합의(consensus)**로 묶어 우선 표시합니다.
  - `runner`: `host-subagent` | `claude` | `codex` | `command`
  - `model`: 해당 러너에 전달할 모델 식별자(비우면 러너 기본 모델 사용)
  - `cmd_template`: `runner: "command"`일 때 실행할 셸 명령 템플릿(`{prompt_file}`, `{output_file}` 플레이스홀더 지원)
  - `prompt_file`: 리뷰어 전용 커스텀 프롬프트 파일 경로(선택)
- **`server`**: 워크벤치 HTTP 서버 바인딩 주소. 로컬 전용은 `127.0.0.1`, Tailscale 등 원격 기기 접속이 필요하면 해당 인터페이스 IP로 설정합니다.
- **`ui`**: 워크벤치 기본 서체(`gothic` | `serif`), 기본 크기(`sm` | `md` | `lg`), 대화창 빠른 질문 칩 목록.

## 대화형 설정 CLI 매핑 (`scripts/config_cli.py`)

| 사용자 발화 예시 | 실행할 명령 |
|---|---|
| "지금 coedit 설정 보여줘" | `python3 scripts/config_cli.py show` |
| "호스트 CLI를 claude로 바꿔줘" | `python3 scripts/config_cli.py set-host claude` |
| "리뷰어에 claude(sonnet) 추가해줘" | `python3 scripts/config_cli.py add-reviewer --id claude-ed --label "Claude" --runner claude --model sonnet` |
| "리뷰어에 호스트 서브에이전트 2개 써줘" | `python3 scripts/config_cli.py add-reviewer --id style --label "문체 검토" --runner host-subagent --focus awkward_korean,clarity` |
| "리뷰어 없이 바로 협업 편집할래" | `python3 scripts/config_cli.py clear-reviewers` |
| "이 프로젝트에서만 포트를 8787로 써줘" | `python3 scripts/config_cli.py --scope project set-server --port 8787` |
| "기본 글꼴을 명조, 크기 보통으로" | `python3 scripts/config_cli.py set-ui --font serif --size md` |
