# RSS Trend Idea Workflow 따라하기 가이드 (v2 · Claude Code)

> RSS 피드에서 오늘의 트렌드를 모으고, 그 근거로 **사업 아이디어 4개**를 정리한 보고서 5개를 자동으로 만드는 Claude Code 스킬입니다.
> 이 문서를 위에서 아래로 따라 하면 첫 실행부터 새 피드 추가까지 할 수 있습니다.

---

## 한눈에 보기

```
/rss-trend-idea-workflow 10_idea-google-search
        │
        ├─ ① 수집        Sonnet 5.6 · low     제목과 RSS 요약만 모음      → trends_data_1차_{시간}.json
        ├─ ② 판단        Opus 5.6 · medium    읽을 글을 선택/보류/제외    → 1차 JSON에 판단과 이유
        ├─ ③ 상세 수집   Sonnet 5.6 · low     선택된 글만 본문을 읽음     → trends_data_2차_{시간}.json
        ├─ ④ 분석·정리   Sonnet 5.6 · medium  글마다 불편, 크기, 지출     → 근거표 (중간 파일)
        ├─ ⑤ 아이디어    Opus 5.6 · high      아이디어 4개, 판정, 점수    → 결정표 (중간 파일)
        ├─ ⑥ 보고서      Sonnet 5.6 · medium  결정표대로 작성             → {시간}_idea_*.md × 5
        └─ ⑦ 종합        Opus 5.6 · medium    all로 실행할 때만           → 99_idea-total-summary/{시각}_idea_Total_Summary.md
```

- 단계마다 스크립트가 결과를 검사합니다. 걸리면 그 역할이 한 번 고치고, 또 걸리면 그 폴더만 멈추고 나머지는 계속합니다.
- 모델과 effort는 `.claude/agents/rss-*.md`에 전체 이름으로 고정되어 있습니다. 바꾸려면 그 파일의 `model`, `effort`를 고치세요.
- 중간 파일은 `.rss-work/{시각}/`에 있고 커밋되지 않습니다. 다 본 뒤에는 지워도 됩니다.

---

## 따라하기 0. 처음 한 번만 준비하기 (약 2분)

### 0-1. Python 패키지 설치

VS Code 터미널(PowerShell)을 열고 **워크스페이스 루트**(`06_ideas-docs`)에서 실행합니다.

```powershell
pip install -r .claude/skills/rss-trend-idea-workflow/requirements.txt
```

### 0-2. 스킬이 인식되는지 확인

Claude Code 채팅창에 `/`를 입력합니다. 목록에 **`rss-trend-idea-workflow`** 가 보이면 준비가 끝난 것입니다.

> 보이지 않으면 Claude Code를 다시 시작하세요. 스킬은 `.claude/skills/` 폴더에서 자동으로 읽힙니다.

---

## 따라하기 1. 첫 실행 (약 10분)

### 1-1. 명령 입력

Claude Code 채팅창에 아래를 입력합니다.

```
/rss-trend-idea-workflow 10_idea-google-search
```

> v1 형식인 `/rss-trend-idea-workflow -f 10_idea-google-search` 도 그대로 동작합니다.
> 폴더명을 생략하면 `10_idea-google-search`를 대상으로 실행합니다.

### 1-2. 진행 화면 읽는 법

| 화면에 보이는 것 | 의미 | 걸리는 시간 |
|---|---|---|
| `작업 폴더: .rss-work/...` | 이번 실행의 중간 파일을 두는 곳 | |
| `부를 에이전트: rss-collect (수집, ...)` | ① 피드별 글 목록 수집 | 1분 안쪽 |
| `부를 에이전트: rss-judge` | ② 제목과 요약만 보고 읽을 글 고르기 | 1~2분 |
| `선택 12건, 보류 20건, 제외 38건` | ② 완료 | |
| `부를 에이전트: rss-collect (상세, ...)` | ③ 선택된 글의 본문 읽기 | 1~2분 |
| `목록 70건 / 선택 12건 / ... , RUN_ID 2027-01-02_103226` | ③ 완료. **RUN_ID**는 파일 이름에 그대로 쓰입니다 | |
| `부를 에이전트: rss-analyze`, `rss-idea`, `rss-write` | ④ 근거표 → ⑤ 결정표 → ⑥ 보고서 | 5~8분 |
| `보고서 PASS`, `=== 끝` | 규칙 검증 통과 | |

> 권한 확인 창이 뜨면 **허용**을 누르세요. 스킬이 자체 스크립트 실행은 미리 허용해 두지만, 환경에 따라 한 번 물어볼 수 있습니다.

### 1-3. 결과 확인

`10_idea-google-search/` 폴더에 다음 파일이 새로 생깁니다.

```
trends_data_1차_2026-11-21_103001.json      ← 글 목록과 선택/보류/제외 판단
trends_data_2차_2026-11-21_103226.json      ← 선택된 글의 본문 요약 포함 (근거 데이터)
2026-11-21_103226_idea_Main_Summary.md      ← ★ 먼저 열어볼 파일
2026-11-21_103226_idea_Software_XXX.md
2026-11-21_103226_idea_DataAI_XXX.md
2026-11-21_103226_idea_ITServices_XXX.md
2026-11-21_103226_idea_Media_XXX.md
```

**`Main_Summary.md` 를 먼저 열어** 다음을 확인하세요.

1. **수집 개요**: 목록 / 선택 / 본문 성공 / 제외 건수와 "데이터 한계"
2. **평가표**: 아이디어 4개의 점수(1~5 정수)와 근거 기사 링크
3. 관심 있는 아이디어는 **상세 파일**에서 MVP, 수익 모델, 리스크를 확인

---

## 따라하기 2. 여러 폴더 한 번에 실행하기

```
/rss-trend-idea-workflow 10_idea-google-search 11_idea-geeknews 12_idea-bytebytego
```

전체 폴더(`rss-feeds.json`이 있는 모든 폴더)를 한 번에 실행하려면:

```
/rss-trend-idea-workflow all
```

> 수집, 분석, 작성은 폴더 **3개씩 동시에** 진행합니다. 판단과 아이디어는 폴더끼리 겹치지 않도록 한곳에서 정합니다.
> 폴더마다 **각자의 실행시간**이 붙습니다. v1에서는 5개 폴더가 같은 시간값을 쓰는 문제가 있었습니다.

### `all`이 끝나면 종합 파일부터 보기

`all`로 실행하면 마지막에 모든 폴더의 결과를 한 파일로 묶어 줍니다.

```
99_idea-total-summary/2027-01-01_090000_idea_Total_Summary.md
```

- **먼저 볼 만한 아이디어** 3개 안팎과 고른 이유, 나머지 아이디어 표, 폴더끼리 겹치는 불편, 참고할 점이 들어 있습니다.
- 종합 단계는 폴더별 보고서를 저장된 기사 요약과 대조합니다. 틀린 사실(숫자, 이름, 날짜, 링크 등)을 찾으면 **이번 실행의 폴더 보고서에서도 그 오류가 나오는 곳을 모두 고칩니다.** 아래 "틀린 내용은 어떻게 고치나"를 보세요.
- 파일 이름의 시각은 종합 파일을 만든 때입니다. 폴더별 실행시간은 파일 안의 "실행 개요" 표에 있습니다.
- 실패하거나 건너뛴 폴더는 빠지고 이유가 적힙니다. 폴더 이름을 직접 적어 실행하면 종합 파일은 만들지 않습니다.
- `99_idea-total-summary` 폴더에는 `rss-feeds.json`을 넣지 마세요. 넣으면 수집 대상으로 잡힙니다.

### 틀린 내용은 어떻게 고치나

1. 종합 담당(Opus 5.6)이 틀린 문장, 바로잡은 문장, 근거가 되는 원문을 수정표에 적습니다. 파일을 직접 고치지는 않습니다.
2. 스크립트가 원문이 저장된 기사에 정말 있는지 확인한 뒤 메인·상세 보고서를 고칩니다. 사실이 바뀌어 점수의 이유가 무너지면 점수도 세 곳(메인, 상세, 종합)에서 함께 내립니다.
3. 고친 뒤 검사를 다시 합니다. 걸리면 그 수정만 되돌립니다.

종합 파일의 "참고할 점" 끝에서 결과를 볼 수 있습니다.

- **바로잡은 내용**: 고치기 전 → 고친 후, 고친 파일, 근거 기사 링크
- **확인 필요**: 저장된 기사만으로는 맞는지 알 수 없거나 고치지 못한 것. 짐작으로 고치지 않으니 직접 확인하세요.

고치기 전 보고서는 `.rss-work/{시각}/{폴더}/고치기전/`에 있습니다. 지난 실행의 보고서는 고치지 않습니다. 폴더 이름을 적어 실행하면 종합 단계가 없으므로 이 대조도 하지 않습니다.

### `-n`으로 목록 넓히기

`-n`은 **피드마다 목록에 올릴 글 수**입니다(생략하면 15). 예전처럼 본문을 여는 글 수가 아닙니다.

```
/rss-trend-idea-workflow 13_idea-ai-models -n 30
```

매일 실행하면 직전 실행과 같은 글은 스크립트가 먼저 빼므로 15로 충분합니다. 새 폴더를 처음 돌리거나 오래 쉬었다가 돌릴 때는 `-n 30`이 좋습니다. 판단 시간과 비용은 그만큼 늘어납니다.

본문은 목록이 아무리 길어도 폴더마다 `선택`된 글(최대 12건)만 엽니다. 본문을 읽은 글이 8건보다 적을 때만 `보류`를 중요한 것부터 더 엽니다.

### 판단이 맞았는지 보기

`trends_data_2차_*.json`에는 열지 않은 글도 남습니다. `판단`(선택/보류/제외)과 `판단이유`를 보면 왜 뺐는지 알 수 있습니다. `수집상태`가 `제외`나 `보류`인 글은 실패가 아니라 열지 않은 글이고, 근거로 쓸 수 없습니다.

### 중간에 끊겼을 때

채팅창에 "끊긴 RSS 실행 이어서 해줘"라고 쓰면 `.rss-work/`의 가장 새 실행을 끝난 단계 다음부터 계속합니다.

---

## 따라하기 3. 새 피드 폴더 추가하기

예: Hacker News 기반 폴더 만들기

**① 폴더 만들기**

```powershell
mkdir 16_idea-hackernews
```

**② `16_idea-hackernews/rss-feeds.json` 작성**

```json
{
  "Hacker News": "https://hnrss.org/frontpage",
  "Lobsters": "https://lobste.rs/rss"
}
```

> 피드 이름은 자유롭게 지어도 됩니다. 스킬은 이름이 아니라 **URL로** 피드 종류(Google 트렌드, Google 뉴스, 일반 RSS)를 판별합니다.
> 이제 폴더마다 `step1.py`, `step2.py`를 복사할 필요가 없습니다. 스킬 폴더의 스크립트 하나를 공통으로 씁니다.

**③ 실행**

```
/rss-trend-idea-workflow 16_idea-hackernews
```

---

## 따라하기 4. 스크립트만 직접 실행하기 (선택)

Claude 없이 수집만 하거나 디버깅할 때 사용합니다. 워크스페이스 루트에서 실행하며, PowerShell과 Bash 모두 같은 명령입니다.

```powershell
# ① 목록 수집 (피드별 15건, -n 으로 변경 가능)
python .claude/skills/rss-trend-idea-workflow/scripts/step1.py -f 10_idea-google-search

# ③ 본문 요약 (폴더의 최신 1차 파일을 자동 선택. 판단이 없는 파일이면 목록 전체를 엽니다)
python .claude/skills/rss-trend-idea-workflow/scripts/step2.py -f 10_idea-google-search

# 보고서 검증 (-r 생략 시 최신 실행시간)
python .claude/skills/rss-trend-idea-workflow/scripts/check_outputs.py -f 10_idea-google-search

# 종합 파일 검증 (-r 에 묶은 폴더와 실행시간을 모두 적음)
python .claude/skills/rss-trend-idea-workflow/scripts/total_summary.py --check 99_idea-total-summary/{시각}_idea_Total_Summary.md -r 10_idea-google-search={실행시간} 11_idea-geeknews={실행시간}
```

| 스크립트 | 주요 옵션 |
|---|---|
| `pipeline.py` | `start` 새 실행, `next` 결과 검사와 다음 할 일, `models` 역할별로 실제 쓴 모델 |
| `step1.py` | `-f` 폴더, `-n` 피드별 목록 개수(기본 15), `-i` 피드 JSON, `-o` 출력 경로 |
| `step2.py` | `-f` 폴더, `-i` 1차 JSON(생략 시 최신), `-o` 출력 경로 |
| `check_outputs.py` | `-f` 폴더, `-r` 실행시간(생략 시 최신) |
| `total_summary.py` | `--prep` 종합에 넣을 값 출력, `--check` 종합 파일 검증, `-r` 폴더=실행시간(여러 개, 필수) |

> v1처럼 `$env:PYTHONIOENCODING="utf-8";`를 앞에 붙일 필요가 없습니다.

---

## 문제 해결

| 증상 | 원인 | 해결 |
|---|---|---|
| `[ERROR] 필수 패키지 누락: feedparser` | 패키지 미설치 | 따라하기 0-1 실행 |
| `[ERROR] 대상 폴더가 없습니다` | 폴더명 오타 | 폴더명 확인 (`ls`) |
| `[WARN] a16z Blog: 항목 0개` | 피드 URL이 바뀌었거나 차단됨 | 브라우저로 URL을 열어 확인하고 `rss-feeds.json` 수정 |
| `실패 사유: 제목이 다른 기사` | 찾은 페이지가 피드의 기사와 다름 | 정상 동작입니다. 다른 기사로 대신하지 않고 실패로 적습니다 |
| `요약 성공: 3/15건`처럼 낮음 | 사이트 차단, JS 렌더링 페이지 | 그대로 진행해도 됩니다. 보고서에 "데이터 한계"로 표시됩니다 |
| `[FAIL] 점수는 1~5 정수여야 함` | 소수점 점수 사용 | Claude가 자동으로 고칩니다. 직접 쓴 경우 정수로 수정 |
| `[WARN] JSON에 없는 링크` | 근거 외 링크 인용 | 근거 링크라면 JSON 링크로 교체하고, 단순 참고 링크면 무시 |
| `[FAIL] 본문을 열지 않은 글(제외·보류)을 인용` | 판단 단계에서 뺀 글을 근거로 씀 | 보고서 담당이 한 번 고칩니다. 그래도 남으면 최종 보고에 나옵니다 |
| 종합 파일에 `고치지 못해 보고서에는 그대로 남아 있다` | 찾은 오류를 원문으로 확인하지 못했거나 고친 뒤 검사에서 걸림 | 적힌 이유와 근거 기사를 보고 직접 고침 |
| 최종 보고의 모델이 표와 다름 | 그 모델을 쓸 수 없는 계정이거나 환경 변수로 바뀜 | `CLAUDE_CODE_SUBAGENT_MODEL_FORCE`, `CLAUDE_CODE_EFFORT_LEVEL`이 설정되어 있는지 확인 |
| 기존 파일과 이름 충돌 | 같은 실행시간 재사용 | 스킬이 멈추고 알려줍니다. 수집부터 다시 실행 |

---

## v1 → v2 무엇이 바뀌었나

| 구분 | v1 (`.agent/skills`) | v2 (`.claude/skills`) |
|---|---|---|
| **근거 정확도** | geeknews·Stratechery 등 비-Google 항목의 약 23%(171건 중 40건)가 **무관한 사이트 글**(쇼핑몰, Pinterest 등)로 바뀌어 요약됨 | 피드가 준 원문 링크를 신뢰하고, 재검색은 같은 도메인 안에서만 → 원문 기준 요약 |
| GeekNews 본문 | `<p>`만 읽어 대부분 실패 → 검색 대체 | `<li>` 목록 본문도 읽어 원문 요약 성공 |
| 뉴스레터 잡음 | `Read Online \| Sign Up`, `{{ first_name }}` 포함 | 자동 제거 |
| 실행시간 | "JSON의 실행시간 필드" 지시(필드 없음) → 폴더 간 같은 값 재사용 | step2가 `실행시간:`을 출력하고 폴더마다 고유 |
| 점수 | 소수점, 4.2~4.8에 몰림 | 1~5 정수, 고난도 영역 상한, 근거 4줄 |
| 아이디어 반복 | 직전 실행과 같은 아이디어 반복 | 직전 Main_Summary와 대조, 겹치면 `(후속)` 표시 |
| 결과 검증 | 없음 | `check_outputs.py`가 파일명, 헤더, 점수, 근거 링크를 자동 검사 |
| 인코딩 | `$env:PYTHONIOENCODING` 접두어 필수 (PowerShell 전용) | 스크립트가 직접 처리해 PowerShell·Bash 공통 |
| 피드 판별 | 피드 **이름**에 하드코딩 (`"Google 트렌드"`) | 피드 **URL**로 판별 |
| 스크립트 위치 | 폴더마다 사본 6벌 | 스킬 폴더 1벌 공유 |
| 수집 개수 | 3건 고정 | 피드별 목록 15건(`-n`), 본문은 선택된 글만 |
| 실행 단위 | 폴더 1개 | 여러 폴더 또는 `all`, 병렬 수집 |
| 규칙 문서 | 외부 `02_skills/…v2.md` 참조 (CLI 예시가 옛 버전) | 스킬 안 `references/idea-rules.md`에 포함 |

---

## 스킬 폴더 구조

```
.claude/skills/rss-trend-idea-workflow/
├── SKILL.md                  # Claude가 읽는 실행 지침
├── GUIDE.md                  # 이 문서 (사람용 따라하기)
├── requirements.txt          # Python 패키지 목록
├── scripts/
│   ├── pipeline.py           # 단계 순서, 중간 결과 검사, 실제 쓴 모델 확인
│   ├── step1.py              # ① 글 목록 수집
│   ├── step2.py              # ③ 선택된 글의 본문 요약
│   ├── corrections.py        # ⑦에서 찾은 사실 오류를 폴더 보고서에 반영 (pipeline.py가 씀)
│   ├── check_outputs.py      # 보고서 검증
│   └── total_summary.py      # 종합 자료 뽑기, 종합 파일 검증
├── tests/                    # 네트워크 없이 도는 시험 (python -m unittest discover -s 이 폴더)
│   ├── test_step2.py         # 같은 기사 판정
│   └── test_pipeline.py      # 판단, 중간 결과 검사, 진행 순서, 바로잡기
├── references/
│   └── idea-rules.md         # 글 선택, 아이디어 도출, 점수, 파일 규칙
└── templates/
    ├── main-summary.md       # 메인 보고서 틀
    ├── idea-detail.md        # 상세 보고서 틀
    └── total-summary.md      # 종합 파일 틀 (all 전용)
```

역할 정의는 스킬 폴더 밖에 있습니다.

```
.claude/agents/
├── rss-collect.md   # ① 수집, ③ 상세 수집
├── rss-judge.md     # ② 판단
├── rss-analyze.md   # ④ 분석·정리
├── rss-idea.md      # ⑤ 종합 분석·아이디어
├── rss-write.md     # ⑥ 보고서 작성
└── rss-total.md     # ⑦ 종합 보고서 (all 전용)
```
