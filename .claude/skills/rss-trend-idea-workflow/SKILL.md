---
name: rss-trend-idea-workflow
description: 지정 폴더의 rss-feeds.json에 정의된 RSS 피드에서 글 목록을 모으고, 읽을 글만 골라 본문을 요약한 뒤, 그 근거로 Software / Data&AI / IT Services / Media 4개 분야 사업 아이디어 보고서(Main Summary 1개 + 아이디어마다 1개, 보통 4개)를 생성·검증한다. 단계마다 정해진 Claude 모델의 하위 에이전트가 맡는다. `all`로 실행하면 마지막에 모든 폴더 결과를 종합 파일 하나로 묶는다. "/rss-trend-idea-workflow 10_idea-google-search", "오늘 트렌드로 아이디어 뽑아줘", "RSS 수집해서 아이디어 정리", "전체 폴더 아이디어 갱신" 같은 요청에 사용한다.
argument-hint: "[폴더명 ... | all] [-n 피드별목록개수]"
allowed-tools: Bash(python .claude/skills/rss-trend-idea-workflow/scripts/*), PowerShell(python .claude/skills/rss-trend-idea-workflow/scripts/*), Agent, Read, Write, Edit, Glob, Grep
---

# RSS Trend Idea Workflow

이 세션은 **진행만 맡는다**. 순서, RUN_ID, 검사, 보고서 채우기는 `pipeline.py`가 하고, 글을 읽고 판단하는 일은 역할별 하위 에이전트가 한다. 기사, 지시 파일, 중간 파일, 보고서를 이 세션에서 읽거나 쓰지 않는다.

| 순서 | 에이전트 (`.claude/agents/`) | 모델, effort | 하는 일 |
|---|---|---|---|
| 1 수집 | `rss-collect` | Sonnet 5.6, low | 모든 폴더의 제목과 RSS 요약만 모은다 |
| 2 판단 | `rss-judge` | Opus 5.6, medium | 본문을 읽을 글을 선택, 보류, 제외로 나눈다 |
| 3 상세 수집 | `rss-collect` | Sonnet 5.6, low | 선택된 글만 본문을 읽고 요약한다 |
| 4 분석 | `rss-analyze` | Sonnet 5.6, medium | 폴더별 근거표. 한 번에 폴더 3개까지 맡는다 |
| 5 아이디어 | `rss-idea` | Opus 5.6, high | 폴더별 아이디어 4개(쓸 수 있는 글이 1건뿐이면 1~2개)의 판정과 점수. 먼저 볼 만한 것(여러 폴더는 3개, 폴더 하나는 1개)만 자세한 계획 |
| 6 보고서 | `rss-write` | Sonnet 5.6, medium | 먼저 볼 만한 아이디어의 상세 문서. 나머지 문서와 메인은 스크립트가 채운다 |
| 7 종합 | `rss-total` | Opus 5.6, medium | `all`일 때만. 원문과 대조해 틀린 사실을 수정표에 적고 추천 이유를 쓴다 |

## 1. 시작

입력 인자: `$ARGUMENTS`

워크스페이스 루트에서 실행한다(PowerShell, Bash 모두 같다).

```
python .claude/skills/rss-trend-idea-workflow/scripts/pipeline.py start {폴더 ... | all} [-n N]
```

- 인자가 비어 있으면 `10_idea-google-search`다. `-f 폴더명`(v1 형식)이면 폴더명만 넘긴다.
- `-n`은 **피드별 목록 개수**다(본문을 여는 글 수가 아니다). 사용자가 줬을 때만 넘긴다.
- 출력된 `작업 폴더`를 이후 명령에 쓴다. 처음 부를 에이전트도 함께 나온다.

## 2. 반복

`=== 끝`이 나올 때까지 아래 둘만 되풀이한다. **사이에 설명이나 안내 글을 쓰지 않는다.**

1. 출력된 `=== 부를 에이전트:`마다 Agent를 부른다.
   - `subagent_type`은 출력된 이름, `prompt`는 그 아래 한 줄 **그대로**다. `description`은 괄호 안의 역할 이름이다.
   - `run_in_background`는 `false`로 준다. `model`은 넘기지 않는다(넘기면 정의에 고정한 모델 대신 별칭이 쓰인다).
   - 여러 개가 나오면 한 메시지에서 동시에 부른다.
2. 모두 끝나면 결과를 검사하고 다음 할 일을 받는다.

   ```
   python .claude/skills/rss-trend-idea-workflow/scripts/pipeline.py next -w {작업 폴더}
   ```

통과 여부는 `next`의 검사 결과로만 판단한다. 재시도(역할마다 한 번), 실패한 폴더 빼기, 오류 바로잡기, 추천이 바뀌었을 때 문서 채우기도 `next`가 한다. 같은 에이전트를 직접 다시 부르거나 파일, 스크립트를 고치지 않는다.

**끊긴 실행 이어 가기**: `.rss-work/`에서 가장 새 작업 폴더를 찾아 `next -w {작업 폴더} --resume`으로 계속한다. 끝난 단계는 다시 하지 않는다.

**에이전트나 모델을 쓸 수 없을 때**: 정의 파일이 있는데 목록에 없으면 몇 초 뒤 한 번 더 부른다. 그래도 안 되면 `general-purpose`에 정의 파일의 본문과 프롬프트를 함께 주고, `model`은 같은 계열의 별칭(`sonnet`, `opus`)으로 부른다. 이렇게 바꾼 역할과 이유는 최종 보고에 적는다.

## 3. 최종 보고 (사용자에게)

`=== 끝` 아래에 나온 값만 쓴다. 파일을 다시 읽지 않는다.

- `all`이면 맨 앞에 종합 파일의 전체 경로와 검증 결과, 추천 아이디어(이름, 점수, 고른 이유 한 줄)를 적는다. 이어서 폴더 보고서에서 바로잡은 내용, 고치지 못했거나 확인이 필요한 내용을 적는다.
- 폴더별로 한 줄씩: RUN_ID, 목록 / 선택 / 본문 성공 / 제외 건수, 아이디어의 이름과 점수(4개보다 적으면 비운 카테고리와 이유), Main Summary 경로, 검증 결과
- 건너뛰거나 중단한 폴더, 두 번 실패한 검사와 그 이유
- 역할별로 실제 쓴 모델과 effort. 위 표와 다르거나 `확인 불가`면 그대로 적는다.
