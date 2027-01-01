---
name: rss-trend-idea-workflow
description: 지정 폴더의 rss-feeds.json에 정의된 RSS 피드에서 글 목록을 모으고, 읽을 글만 골라 본문을 요약한 뒤, 그 근거로 Software / Data&AI / IT Services / Media 4개 분야 사업 아이디어 보고서(Main Summary 1개 + 상세 4개 마크다운)를 생성·검증한다. 단계마다 정해진 Claude 모델의 하위 에이전트가 맡는다. `all`로 실행하면 마지막에 모든 폴더 결과를 종합 파일 하나로 묶는다. "/rss-trend-idea-workflow 10_idea-google-search", "오늘 트렌드로 아이디어 뽑아줘", "RSS 수집해서 아이디어 정리", "전체 폴더 아이디어 갱신" 같은 요청에 사용한다.
argument-hint: "[폴더명 ... | all] [-n 피드별목록개수]"
allowed-tools: Bash(python .claude/skills/rss-trend-idea-workflow/scripts/*), PowerShell(python .claude/skills/rss-trend-idea-workflow/scripts/*), Agent, Read, Write, Edit, Glob, Grep
---

# RSS Trend Idea Workflow

이 세션은 **진행만 맡는다**. 순서, RUN_ID, 검사는 `pipeline.py`가 관리하고, 글을 읽고 쓰는 일은 역할별 하위 에이전트가 한다. 기사, 근거표, 보고서를 이 세션에서 직접 읽거나 쓰지 않는다.
사람용 안내는 [GUIDE.md](GUIDE.md)에 있다.

| 순서 | 역할 | 에이전트 (`.claude/agents/`) | 모델 | effort | 하는 일 |
|---|---|---|---|---|---|
| 1 | 수집 | `rss-collect` | Sonnet 5.6 | low | 제목, RSS 요약, 링크, 날짜만 모은다. 본문은 열지 않는다 |
| 2 | 판단 | `rss-judge` | Opus 5.6 | medium | 모든 폴더 목록을 한 번에 보고 선택, 보류, 제외로 나눈다 |
| 3 | 상세 수집 | `rss-collect` | Sonnet 5.6 | low | 선택된 글만 본문을 읽고 요약한다 |
| 4 | 분석·정리 | `rss-analyze` | Sonnet 5.6 | medium | 폴더별 근거표를 만든다 |
| 5 | 종합 분석·아이디어 | `rss-idea` | Opus 5.6 | high | 폴더별 아이디어 4개, 판정, 점수를 결정표로 정한다 |
| 6 | 보고서 작성 | `rss-write` | Sonnet 5.6 | medium | 결정표대로 보고서 5개를 쓴다 |
| 7 | 종합 보고서 | `rss-total` | Opus 5.6 | medium | `all`일 때만. 보고서를 저장된 원문과 대조해 틀린 사실을 수정표에 적고 추천을 쓴다 |

모든 명령은 **워크스페이스 루트**에서 실행한다. PowerShell과 Bash 모두에서 그대로 동작한다.

## 1. 시작

입력 인자: `$ARGUMENTS`

```
python .claude/skills/rss-trend-idea-workflow/scripts/pipeline.py start {폴더 ... | all} [-n N]
```

- 인자가 비어 있으면 `10_idea-google-search`다. `-f 폴더명`(v1 형식)이면 폴더명만 넘긴다.
- `all`은 루트 바로 아래에서 `rss-feeds.json`을 가진 폴더 전체다. 종합 파일을 두는 `99_idea-total-summary`에는 `rss-feeds.json`을 만들지 않는다.
- `-n`은 **피드별 목록 개수**다. 본문을 여는 글 수가 아니다. 사용자가 줬을 때만 넘긴다(생략하면 15). 본문은 폴더마다 `선택`된 글(최대 12건)만 연다.
- 출력된 `작업 폴더`를 이후 모든 명령에 쓴다.

## 2. 반복

아래를 `=== 끝`이 나올 때까지 되풀이한다.

1. 다음 할 일을 묻는다.

   ```
   python .claude/skills/rss-trend-idea-workflow/scripts/pipeline.py next -w {작업 폴더}
   ```

2. 출력된 `=== 부를 에이전트:`마다 Agent를 부른다.
   - `subagent_type`은 출력된 이름, `prompt`는 그 아래 적힌 글 **그대로**다. 설명이나 의견을 덧붙이지 않는다.
   - `model`은 넘기지 않는다. 넘기면 정의에 고정한 모델 대신 별칭이 쓰인다.
   - 여러 개가 나오면 한 메시지에서 동시에 부른다(스크립트가 최대 3개로 나눠 준다).
3. 부른 에이전트가 **모두 끝난 뒤에** 1로 돌아간다. 에이전트가 끝났다고 말해도 통과 여부는 `next`의 검사 결과로만 판단한다.

`next`가 검사, 재시도(역할마다 한 번), 실패한 폴더 빼기, RUN_ID, 종합 자료 준비를 모두 한다. 같은 에이전트를 직접 다시 부르거나, 중간 파일이나 보고서를 이 세션에서 고치지 않는다. 스크립트를 수정하거나 따로 만들지 않는다.

**폴더 보고서 바로잡기**(`all`만): `rss-total`이 `수정표.json`에 적은 사실 오류를 다음 `next`가 이번 실행의 보고서와 결정표에 반영하고 다시 검사한다. 원문으로 확인되지 않거나 검사에서 걸린 것은 고치지 않는다. 결과는 종합 파일의 `바로잡은 내용`과 `확인 필요`에 스크립트가 적는다.

**끊긴 실행 이어 가기**: `.rss-work/`에서 가장 새 작업 폴더를 찾아 `next -w {작업 폴더} --resume`으로 계속한다. 끝난 단계는 다시 하지 않는다.

**에이전트나 모델을 쓸 수 없을 때**: 정의 파일이 있는데 목록에 없으면 몇 초 뒤 한 번 더 부른다. 그래도 안 되면 `general-purpose`에 정의 파일의 본문과 프롬프트를 함께 주고, `model`은 같은 계열의 별칭(`sonnet`, `opus`)으로 부른다. 이렇게 바꾼 역할과 이유는 최종 보고에 반드시 적는다.

## 3. 최종 보고 (사용자에게)

먼저 역할별로 실제 응답한 모델과 effort를 확인한다.

```
python .claude/skills/rss-trend-idea-workflow/scripts/pipeline.py models -w {작업 폴더}
```

폴더별로 다음을 짧게 보고한다.
- RUN_ID, 목록 / 선택 / 본문 성공 / 제외 건수
- 아이디어 4개: 영역, 이름, 점수(정수)
- Main Summary 경로 링크와 검증 결과(PASS, 경고 건수)
- 건너뛰거나 중단한 폴더, 데이터 한계, 두 번 실패한 검사와 그 이유

마지막에 역할별로 실제 쓴 모델과 effort를 적는다. 위 표와 다르거나 `확인 불가`면 그대로 적는다.

`all`이면 맨 앞에 종합 파일의 전체 경로와 검증 결과, 추천 아이디어(이름, 점수, 고른 이유 한 줄)를 적는다. 이어서 폴더 보고서에서 바로잡은 내용과 고치지 못했거나 확인이 필요한 내용을 종합 파일의 마지막 두 항목에서 옮겨 적는다(그 부분만 읽는다).
