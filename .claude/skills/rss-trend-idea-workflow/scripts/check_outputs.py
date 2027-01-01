"""Step 3 결과물(마크다운 5개) 검증기.

사용 예:
    python .claude/skills/rss-trend-idea-workflow/scripts/check_outputs.py -f 10_idea-google-search
    python .claude/skills/rss-trend-idea-workflow/scripts/check_outputs.py -f 10_idea-google-search -r 2026-07-04_142224

검사 항목
  [FAIL] 파일 5개 규칙: {실행시간}_idea_Main_Summary.md + 카테고리별 1개씩
         ({실행시간}_idea_Software_*.md / _DataAI_* / _ITServices_* / _Media_*)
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
    known_urls = ok_urls | failed_urls
    unread_urls -= known_urls

    print(f"검증 대상: {args.folder} / 실행시간 {run_id}")
    print(f"근거 JSON: {os.path.basename(src_json)} (항목 {len(items)}개)\n")

    md_files = sorted(glob.glob(os.path.join(args.folder, f"{run_id}_idea_*.md")))
    names = [os.path.basename(m) for m in md_files]
    main_name = f"{run_id}_idea_Main_Summary.md"

    # 1) 파일 5개 규칙
    if main_name not in names:
        fails.append(f"메인 파일 없음: {main_name}")
    for cat in CATEGORIES:
        hits = [n for n in names if n.startswith(f"{run_id}_idea_{cat}_")]
        if len(hits) != 1:
            fails.append(f"{cat} 상세 파일이 정확히 1개여야 함 (현재 {len(hits)}개: {hits})")
    extra = [n for n in names if n != main_name and not any(n.startswith(f"{run_id}_idea_{c}_") for c in CATEGORIES)]
    if extra:
        fails.append(f"규칙에 맞지 않는 파일명: {extra}")

    # 2) 파일별 내용 검사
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

        if name != main_name:
            # 기사에서 따온 `4.7/5` 같은 평점은 아이디어 점수가 아니다
            scores = SCORE_RE.findall("\n".join(ln for ln in text.splitlines() if not ln.startswith("- **요약정보**")))
            if not scores:
                fails.append(f"{name}: 실현 가능성 점수(`N / 5`) 표기 없음")
            for s in scores:
                v = float(s)
                if not v.is_integer() or not 1 <= v <= 5:
                    fails.append(f"{name}: 점수는 1~5 정수여야 함 (발견: {s} / 5)")
                    break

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
