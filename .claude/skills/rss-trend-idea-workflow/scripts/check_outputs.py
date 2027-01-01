"""Step 3 결과물(메인 보고서와 아이디어 문서) 검증기.

사용 예:
    python .claude/skills/rss-trend-idea-workflow/scripts/check_outputs.py -f 10_idea-google-search
    python .claude/skills/rss-trend-idea-workflow/scripts/check_outputs.py -f 10_idea-google-search -r 2026-07-04_142224

검사 항목
  [FAIL] 파일 규칙: {실행시간}_idea_Main_Summary.md + 아이디어마다 1개. 한 카테고리에 2개는 안 됨
         ({실행시간}_idea_Software_*.md / _DataAI_* / _ITServices_* / _Media_*)
  [FAIL] 아이디어 수: 카테고리마다 1개씩 4개. 모든 아이디어가 기사 1건에만 기대면 1~2개
         (COUNT_RULE_SINCE 전의 실행은 그때 규칙대로 늘 4개)
  [FAIL] 메인 파일에 적은 아이디어 수와 비운 카테고리가 실제 문서와 같음
  [FAIL] 모든 파일 첫 줄이 `실행시간 : {실행시간}`
  [FAIL] 상세 파일마다 실현 가능성 점수(`N / 5`)가 있고 정수 1~5
  [FAIL] 상세 파일마다 2차 JSON에 실제로 존재하는 근거 링크가 1개 이상
  [FAIL] 본문을 열지 않은 글(수집상태가 `제외`나 `보류`)의 링크나 제목을 씀
  [FAIL] 판단 단계를 거친 데이터면 메인 파일에 목록/선택/본문 성공/제외 건수가 실제와 같게 있음
  [WARN] 2차 JSON에 없는 링크 인용 (환각 가능성) / 요약 실패 항목을 근거로 인용
종료 코드: FAIL 이 있으면 1, 없으면 0
"""
import sys

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import argparse
import glob
import json
import os
import re
from collections import Counter

CATEGORIES = ["Software", "DataAI", "ITServices", "Media"]
CRITERIA = ["실제 불편", "크기", "수익", "끌림", "실현성"]    # 생활 유익성 기준
COUNT_RULE_SINCE = "2027-01-02_000000"     # 이 실행시간부터 아래 상한을 적용한다. 지난 결과는 그때 규칙으로 본다
ONE_ARTICLE_MAX = 2                         # 모든 아이디어가 기사 1건에만 기댈 때 낼 수 있는 수
SHORT_MARK = "> 짧은 문서:"      # 추천이 아닌 아이디어의 상세 파일에 있는 줄 (templates/idea-short.md)
UNREAD = ("제외", "보류")     # 판단 단계에서 열지 않기로 한 글의 수집상태
URL_RE = re.compile(r"https?://[^\s)\]>\"'|]+")
SCORE_RE = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*/\s*5(?:\.0)?(?![\d])")


def parse_args():
    p = argparse.ArgumentParser(description="Step 3 마크다운 결과물 검증")
    p.add_argument("-f", "--folder", required=True, help="대상 폴더")
    p.add_argument("-r", "--run-id", default="", help="실행시간 (미지정 시 최신 2차 JSON의 타임스탬프)")
    return p.parse_args()


def norm_url(u):
    return u.rstrip(".,;:/").replace("://www.", "://")


def count_line(items):
    """보고서에 적는 건수. 보류에서 더 연 글도 본문 성공이나 실패에 들어간다."""
    state = Counter(it.get("수집상태") for it in items)
    chosen = sum(it.get("판단") == "선택" for it in items)
    return (f"목록 {len(items)}건 / 선택 {chosen}건 / 보류에서 더 연 글 {state['성공'] + state['실패'] - chosen}건 / "
            f"본문 성공 {state['성공']}건 / 실패 {state['실패']}건 / 제외 {state['제외']}건 / 보류 {state['보류']}건")


def count_error(run_id, ideas, articles):
    """아이디어 수가 근거 기사 수와 맞지 않으면 그 이유. 결정표 검사(pipeline.py)도 이 함수를 쓴다.
    articles는 모든 아이디어가 근거로 댄 서로 다른 기사 수다. 쓸 수 있는 기사가 1건뿐이면 늘 1이다."""
    if run_id < COUNT_RULE_SINCE or articles > 1:
        return "" if ideas == len(CATEGORIES) else f"아이디어는 카테고리마다 하나씩 {len(CATEGORIES)}개여야 함 (현재 {ideas}개, 근거 기사 {articles}건)"
    return "" if 1 <= ideas <= ONE_ARTICLE_MAX else \
        f"모든 아이디어가 기사 1건에만 기대면 1~{ONE_ARTICLE_MAX}개여야 함 (현재 {ideas}개)"


def empty_line(ideas, reasons):
    """비운 카테고리가 있을 때 메인 파일에 적는 한 줄. reasons는 {카테고리: 이유}."""
    return f"- **낸 아이디어**: {ideas}개. 비운 카테고리: " + "; ".join(f"`{c}` — {why.rstrip('. ')}" for c, why in reasons.items())


def main_count_errors(name, text, made):
    """메인 파일에 적은 아이디어 수와 비운 카테고리가 실제 문서와 다르면 그 이유. made는 {카테고리: [문서]}."""
    total, empty = sum(map(len, made.values())), [c for c, docs in made.items() if not docs]
    head = re.search(r"(?m)^## .*아이디어 제안 \((\d+)개\)", text)
    errs = [] if head and int(head[1]) == total else [f"{name}: `아이디어 제안 (N개)`의 수가 실제 문서({total}개)와 다름"]
    line = next((ln for ln in text.splitlines() if ln.startswith("- **낸 아이디어**")), "")
    if [c for c in CATEGORIES if re.search(rf"`{c}` — \S", line)] != empty or empty and not line.startswith(f"- **낸 아이디어**: {total}개."):
        errs.append(f"{name}: `낸 아이디어` 줄에 아이디어 수({total}개)와 비운 카테고리({', '.join(empty) or '없음'})의 이유를 적어야 함")
    return errs


def main():
    args = parse_args()
    fails, warns = [], []

    jsons = sorted(glob.glob(os.path.join(args.folder, "trends_data_2차_*.json")))
    if args.run_id:
        jsons = [j for j in jsons if args.run_id in os.path.basename(j)]
    if not jsons:
        sys.exit(f"[FAIL] {args.folder} 에서 2차 JSON을 찾지 못했습니다 (run-id={args.run_id or '최신'}).")
    src_json = jsons[-1]
    run_id = args.run_id or re.search(r"(\d{4}-\d{2}-\d{2}_\d{6})", src_json).group(1)

    with open(src_json, encoding="utf-8") as f:
        items = json.load(f)
    if isinstance(items, dict):
        items = items.get("data", [])

    ok_urls, failed_urls, unread_urls = set(), set(), set()
    article_of = {}         # 주소 → 기사. 목록 주소와 원문 주소는 한 기사다
    unread_titles = {it.get("title", "") for it in items if it.get("수집상태") in UNREAD}
    unread_titles -= {it.get("title", "") for it in items if it.get("수집상태") not in UNREAD}
    for it in items:
        if it.get("수집상태") in UNREAD:
            unread_urls |= {norm_url(it[key]) for key in ("link", "원문링크") if it.get(key)}
            continue
        failed = it.get("수집상태") == "실패" or str(it.get("요약정보", "")).startswith("실패")
        for key in ("link", "원문링크"):
            if it.get(key):
                (failed_urls if failed else ok_urls).add(norm_url(it[key]))
                if not failed:
                    article_of[norm_url(it[key])] = norm_url(it.get("원문링크") or it[key])
    known_urls = ok_urls | failed_urls
    unread_urls -= known_urls

    print(f"검증 대상: {args.folder} / 실행시간 {run_id}")
    print(f"근거 JSON: {os.path.basename(src_json)} (항목 {len(items)}개)\n")

    md_files = sorted(glob.glob(os.path.join(args.folder, f"{run_id}_idea_*.md")))
    names = [os.path.basename(m) for m in md_files]
    main_name = f"{run_id}_idea_Main_Summary.md"

    # 1) 파일 규칙
    counted = run_id >= COUNT_RULE_SINCE
    if main_name not in names:
        fails.append(f"메인 파일 없음: {main_name}")
    made = {cat: [n for n in names if n.startswith(f"{run_id}_idea_{cat}_")] for cat in CATEGORIES}
    for cat, hits in made.items():
        if len(hits) > 1 or not hits and not counted:
            fails.append(f"{cat} 상세 파일이 정확히 1개여야 함 (현재 {len(hits)}개: {hits})")
    extra = [n for n in names if n != main_name and not any(n.startswith(f"{run_id}_idea_{c}_") for c in CATEGORIES)]
    if extra:
        fails.append(f"규칙에 맞지 않는 파일명: {extra}")

    # 2) 파일별 내용 검사
    based_on = set()        # 모든 아이디어가 근거로 댄 기사
    for path in md_files:
        name = os.path.basename(path)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
        if first != f"실행시간 : {run_id}":
            fails.append(f"{name}: 첫 줄이 `실행시간 : {run_id}` 가 아님 (현재: {first[:40]!r})")

        cited = {norm_url(u) for u in URL_RE.findall(text)}
        grounded = cited & known_urls
        unknown = cited - known_urls - unread_urls
        if not grounded:
            fails.append(f"{name}: 2차 JSON에 있는 근거 링크가 하나도 없음")
        if unknown:
            warns.append(f"{name}: JSON에 없는 링크 {len(unknown)}개 → {sorted(unknown)[:3]}")
        if cited & unread_urls:
            fails.append(f"{name}: 본문을 열지 않은 글(제외·보류)을 인용 → {sorted(cited & unread_urls)[:3]}")
        used = [t for t in unread_titles if len(t) >= 12 and t in text]
        if used:
            fails.append(f"{name}: 본문을 열지 않은 글(제외·보류)의 제목을 씀 → {used[:3]}")
        if name == main_name and any("판단" in it for it in items) and count_line(items) not in text:
            fails.append(f"{name}: 수집 건수가 실제와 다름 → `{count_line(items)}` 를 그대로 적어야 함")
        body = text
        if any("판단" in it for it in items):      # 6절 표에 `실패`로 적은 줄은 인용이 아니다
            body = "\n".join(ln for ln in text.splitlines() if not ln.rstrip().endswith("| 실패 |"))
        bad_evidence = {norm_url(u) for u in URL_RE.findall(body)} & failed_urls
        if bad_evidence:
            warns.append(f"{name}: 요약 실패 항목을 근거로 인용 → {sorted(bad_evidence)[:3]}")

        if name == main_name and counted:
            fails += main_count_errors(name, text, made)
        if name != main_name:
            # 기사에서 따온 말은 뺀다. `4.7/5` 같은 평점은 점수가 아니고, 기사 속 주소는 근거가 아니다
            own = "\n".join(ln for ln in text.splitlines() if not ln.startswith("- **요약정보**"))
            based_on |= {article_of[u] for u in map(norm_url, URL_RE.findall(own)) if u in article_of}
            scores = SCORE_RE.findall(own)
            if not scores:
                fails.append(f"{name}: 실현 가능성 점수(`N / 5`) 표기 없음")
            for s in scores:
                v = float(s)
                if not v.is_integer() or not 1 <= v <= 5:
                    fails.append(f"{name}: 점수는 1~5 정수여야 함 (발견: {s} / 5)")
                    break

    # 3) 아이디어 수
    if counted:
        why = count_error(run_id, sum(map(len, made.values())), len(based_on))
        if why:
            fails.append(why)

    for w in warns:
        print(f"[WARN] {w}")
    for e in fails:
        print(f"[FAIL] {e}")
    if fails:
        print(f"\n결과: FAIL {len(fails)}건, WARN {len(warns)}건 → 위 항목을 수정한 뒤 다시 검증하세요.")
        sys.exit(1)
    print(f"결과: PASS (파일 {len(md_files)}개, WARN {len(warns)}건)")


if __name__ == "__main__":
    main()
