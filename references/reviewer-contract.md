# 리뷰어 출력 규약 및 어댑터 가이드

## 1. 리뷰어 출력 JSON 규약

모든 리뷰어(`host-subagent`, `claude`, `codex`, `command`)는 각 청크에 대해 다음 JSON 형식 중 하나를 출력합니다. `scripts/merge_reviews.py`는 두 형식을 모두 수용하며 코드 펜스(` ```json `)가 감싸져 있어도 자동 파싱합니다.

### 권장 형식 (`items` 배열)

```json
{
  "items": [
    {
      "loc": "doc:L12",
      "category": "awkward_korean",
      "severity": "medium",
      "expr": "거버넌스된 개방",
      "quote": "본 연구는 ‘거버넌스된 개방’의 조건을 검토한다.",
      "issue": "외래어 명사에 '-된'을 붙여 직역한 표현이 어색하다.",
      "suggestion": "‘관리된 개방(governed openness)’의 조건을 검토한다."
    }
  ]
}
```

### 호환 형식 (카테고리 키별 배열)

```json
{
  "missing_subject": [ ... ],
  "awkward_korean": [ ... ]
}
```

### 필드 규칙

- `loc`: 청크 입력의 `[doc:L<줄번호>]`와 일치하는 줄 위치. 어긋나더라도 `merge_reviews.py`가 `quote`·`expr`로 원문 전체를 재탐색해 자동 보정합니다.
- `category`: `missing_subject`, `awkward_korean`, `clarity`, `logic`, `structure`, `tone`, `fact`, `general` 또는 임의의 커스텀 키.
- `severity`: `high` | `medium` | `low`.
- `expr`: 문장 내 지적 대상 어구(짧고 정확할수록 본문 밑줄 매칭이 정밀함).
- `quote`: 해당 문장 또는 절의 원문 인용.
- `issue`: 지적 이유(간결하게 1~3문장). 문단 합치기·삭제·이동 등 구조적 편집 조언도 여기에 적습니다.
- `suggestion`: 바로 적용하거나 수정안에 넣을 수 있는 **순수 본문** 대체 표현 또는 수정 문장.
  - `quote`가 단일 문장이면 `suggestion`도 그 문장 범위를 넘지 않게 작성합니다(여러 문장·문단 전체를 재작성할 때는 `quote`도 동일한 범위로 적어야 워크벤치가 문단 단위로 승격합니다).
  - `(또는 ...)`, `(...합치는 편이 좋습니다)` 같은 괄호 선택지·편집 메모나 마크다운 표 셀의 앞뒤 `|` 구분자를 넣지 않습니다.

## 2. 리뷰어 실행 백엔드 (`runner`)

| `runner` | 실행 방식 | 적합한 경우 |
|---|---|---|
| `host-subagent` | 현재 호스트 CLI의 내장 서브에이전트로 각 청크를 병렬 검토 | 별도 외부 CLI 설치·인증 없이 호스트 CLI의 구독·권한으로 바로 돌릴 때 |
| `claude` | `claude -p` (구독 런타임, `--model` 선택 지정) | Claude 기반 리뷰어를 독립 실행할 때 |
| `codex` | `codex exec` (구독 런타임, `-m` 선택 지정) | Codex/GPT 기반 리뷰어를 독립 실행할 때 |
| `command` | 사용자 지정 셸 템플릿 (`{prompt_file}`, `{output_file}`) | Gemini CLI, 로컬 Ollama, 커스텀 파이프라인 등 임의 도구 연결 시 |

## 3. 커스텀 `command` 어댑터 예시

예: Gemini CLI를 리뷰어로 추가하려면 호스트 CLI에서 다음처럼 대화하거나 설정합니다.

```bash
python3 scripts/config_cli.py add-reviewer \
  --id gemini \
  --label "Gemini Reviewer" \
  --runner command \
  --cmd-template 'gemini -p "$(cat {prompt_file})" > {output_file}'
```

`run_reviewers.py`는 `{prompt_file}`과 `{output_file}`을 임시 경로로 치환해 실행하고, 출력 JSON을 `<session_dir>/review_out/<reviewer_id>/<chunk>.json`에 저장합니다.
