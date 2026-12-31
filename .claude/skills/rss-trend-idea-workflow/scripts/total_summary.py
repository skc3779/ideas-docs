"""`all` 실행의 종합 파일(99_idea-total-summary) 자료 뽑기와 검증기.

사용 예 (워크스페이스 루트에서):
    # 자료 뽑기: 파일은 만들지 않고, 새 파일 이름과 표에 넣을 값을 출력한다
    python .claude/skills/rss-trend-idea-workflow/scripts/total_summary.py --prep -r 폴더=RUN_ID 폴더=RUN_ID ...
    # 검증
    python .claude/skills/rss-trend-idea-workflow/scripts/total_summary.py --check 99_idea-total-summary/{시각}_idea_Total_Summary.md -r 폴더=RUN_ID ...

-r 에는 이번 실행에서 보고서까지 만든 폴더를 모두 적는다. 스크립트가 최신 파일을 대신 고르지 않는다.

검사 항목
  [FAIL] 위치와 파일명, 첫 줄 `실행시간 : {시각}`, 시각이 폴더별 RUN_ID보다 늦음, 99 폴더에 rss-feeds.json 없음
  [FAIL] 실행 개요 표의 폴더·RUN_ID·수집(목록)·선택·성공·제외 수·검증 결과·Main Summary 링크가 실제와 같음
  [FAIL] 대상 폴더의 아이디어가 추천과 나머지 표를 합쳐 정확히 한 번씩 있음
  [FAIL] 점수·한 줄 설명·폴더·카테고리가 상세 보고서와 같음
  [FAIL] 추천이 점수가 높은 것부터이고, check_outputs.py가 FAIL인 폴더의 아이디어가 추천에 없음
  [FAIL] 상대 링크의 파일이 실제로 있음 (GitHub처럼 대소문자까지 확인)
  [FAIL] 근거 링크가 그 폴더의 2차 JSON에 성공 항목으로 있고, 상세 보고서에도 있음
  [WARN] rss-feeds.json이 있는 폴더가 종합 파일에 언급되지 않음 / 다른 절에 성공 항목이 아닌 링크가 있음
종료 코드: FAIL 이 있으면 1, 없으면 0
"""
import argparse
import glob
import io
import json
import os
import re
import sys
from contextlib import redirect_stdout
from datetime import datetime
from urllib.parse import unquote

import check_outputs  # 출력 UTF-8 설정도 함께 적용된다
from check_outputs import CATEGORIES, SCORE_RE

TOTAL_DIR = "99_idea-total-summary"
NAME_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}_\d{6})_idea_Total_Summary\.md$")
# 주소 안에 괄호가 한 겹 있는 경우까지 읽는다
LINK_RE = re.compile(r"\]\(\s*<?((?:[^()\s<>]|\([^()\s]*\))+)>?\s*\)")
NO_SCORE = "확인 불가"


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def is_ok(item):
    return item.get("수집상태") == "성공" and not str(item.get("요약정보", "")).startswith("실패")


def item_url(item):
    return item.get("원문링크") or item.get("link") or ""


def load_items(path):
    data = json.loads(read(path))
    return data.get("data", []) if isinstance(data, dict) else data


def run_folder_check(base, run_id):
    """폴더별 검사(check_outputs.py)를 그대로 돌려 (통과 여부, 출력)을 돌려준다."""
    argv, buf = sys.argv, io.StringIO()
    sys.argv = ["check_outputs.py", "-f", base, "-r", run_id]
    try:
        with redirect_stdout(buf):
            check_outputs.main()
        ok = True
    except SystemExit as e:
        ok = not e.code
    finally:
        sys.argv = argv
    return ok, buf.getvalue()


def load_run(root, folder, run_id):
    """한 폴더의 이번 실행 결과를 JSON과 상세 보고서에서 읽는다."""
    base = os.path.join(root, folder)
    src = os.path.join(base, f"trends_data_2차_{run_id}.json")
    main_md = f"{run_id}_idea_Main_Summary.md"
    for need in (src, os.path.join(base, main_md)):
        if not os.path.isfile(need):
            sys.exit(f"[FAIL] 파일이 없습니다: {need}")
    items = load_items(src)
    titles = {}
    for it in items:
        if is_ok(it):
            for key in ("link", "원문링크"):
                if it.get(key):
                    titles[it[key]] = it.get("title", "")

    ideas = {}
    for cat in CATEGORIES:
        for path in sorted(glob.glob(os.path.join(glob.escape(base), f"{run_id}_idea_{cat}_*.md"))):
            text = read(path)
            fname = os.path.basename(path)
            h1 = next((ln[2:].strip() for ln in text.splitlines() if ln.startswith("# ")), "")
            score_line = next((ln for ln in text.splitlines() if "실현 가능성 점수" in ln and SCORE_RE.search(ln)), text)
            score = SCORE_RE.search(score_line)
            ideas[f"../{folder}/{fname}"] = {
                "name": fname[len(f"{run_id}_idea_{cat}_"):-3],
                "desc": h1.split(": ", 1)[1].strip() if ": " in h1 else None,
                "folder": folder,
                "cat": cat,
                "score": score.group(1) if score else NO_SCORE,
                "text": text,
                # 상세 보고서에 먼저 나온 기사가 대표 근거다
                "urls": sorted((u for u in {item_url(it) for it in items if is_ok(it)} if u and u in text), key=text.index),
            }

    passed, out = run_folder_check(base, run_id)
    warn = re.search(r"WARN (\d+)건", out)
    return {
        "folder": folder, "run_id": run_id, "items": items, "titles": titles, "ideas": ideas,
        "ok": sum(map(is_ok, items)), "main": f"../{folder}/{main_md}",
        "status": "PASS" if passed else "FAIL",
        "warn": int(warn.group(1)) if warn else 0,
        "log": [ln for ln in out.splitlines() if ln.startswith(("[WARN]", "[FAIL]"))],
    }


def cell(s):
    return str(s).replace("|", "\\|")


def picked(items):
    """판단 단계를 거친 데이터의 (선택 수, 제외 수). 예전 데이터는 None."""
    if not any("판단" in it for it in items):
        return None
    return (sum(it.get("판단") == "선택" for it in items), sum(it.get("수집상태") == "제외" for it in items))


def score_text(s):
    return s if s == NO_SCORE else f"**{s} / 5**"


def score_num(s):
    return -1.0 if s == NO_SCORE else float(s)


def prep(root, runs):
    now = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    print(f"새 파일: {TOTAL_DIR}/{now}_idea_Total_Summary.md")
    print(f"첫 줄: 실행시간 : {now}\n")
    print("## 실행 개요 표")
    for r in runs:
        chosen, dropped = picked(r["items"]) or ("-", "-")
        print(f"| `{r['folder']}` | `{r['run_id']}` | {len(r['items'])} | {chosen} | {r['ok']} | {dropped} | "
              f"{r['status']} (WARN {r['warn']}) | [Main Summary]({r['main']}) |")
    print("\n## 참고할 점에 쓸 값")
    for r in runs:
        base = os.path.join(root, r["folder"])
        with_run = sorted(glob.glob(os.path.join(glob.escape(base), "trends_data_2차_*.json")))
        prev = [p for p in with_run if os.path.basename(p) < f"trends_data_2차_{r['run_id']}.json"]
        if prev:
            old = {item_url(it) for it in load_items(prev[-1])}
            same = sum(it["판단이유"] == "직전 실행과 같은 글" for it in r["items"]) if picked(r["items"]) else \
                sum(item_url(it) in old for it in r["items"])
            prev_text = f"직전 실행({os.path.basename(prev[-1])[len('trends_data_2차_'):-5]})과 같은 기사 {same}건"
        else:
            prev_text = "직전 실행 없음"
        feeds = json.loads(read(os.path.join(base, "rss-feeds.json")))
        seen = {it.get("source") for it in r["items"]}
        zero = [name for name in feeds if name not in seen]
        print(f"- {r['folder']}: {prev_text}, 수집 0건 피드: {', '.join(zero) or '없음'}")
        for ln in r["log"]:
            print(f"    {ln}")
    print("\n## 아이디어 표 (점수순. 추천으로 옮긴 것은 나머지 표에서 뺀다)")
    ideas = [(link, i, r) for r in runs for link, i in r["ideas"].items()]
    for link, i, r in sorted(ideas, key=lambda x: -score_num(x[1]["score"])):
        url = i["urls"][0] if i["urls"] else ""
        print(f"| {i['name']} | {cell(i['desc'])} | `{i['folder']}` | {i['cat']} | {score_text(i['score'])} | "
              f"[상세 보고서]({link}) | [{cell(r['titles'].get(url, ''))}]({cell(url)}) |")


def sections(text):
    """`## ` 제목별로 본문을 나눈다."""
    parts = re.split(r"(?m)^## (.+)$", text)
    return {parts[i].strip(): parts[i + 1] for i in range(1, len(parts), 2)}


def table(body):
    """표를 {머리글: 값} 목록으로 읽는다. `\\|`는 글자로 본다."""
    rows = [[c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", ln.strip())[1:-1]]
            for ln in body.splitlines() if ln.strip().startswith("|")]
    return [dict(zip(rows[0], row)) for row in rows[2:]] if len(rows) > 2 else []


def exists_exact(root, path):
    """대소문자까지 같은 파일이 저장소 안에 있는지 본다."""
    rel = os.path.relpath(path, root)
    if os.path.isabs(rel) or rel.startswith(".."):
        return False
    cur = root
    for part in rel.split(os.sep):
        if not os.path.isdir(cur) or part not in os.listdir(cur):
            return False
        cur = os.path.join(cur, part)
    return os.path.isfile(cur)


def check(path, root, runs):
    fails, warns = [], []
    text = read(path)
    name = os.path.basename(path)

    # 1) 위치, 파일명, 첫 줄
    if os.path.basename(os.path.dirname(path)) != TOTAL_DIR:
        fails.append(f"종합 파일은 {TOTAL_DIR} 폴더에 있어야 함")
    if os.path.exists(os.path.join(os.path.dirname(path), "rss-feeds.json")):
        fails.append(f"{TOTAL_DIR}에 rss-feeds.json이 있으면 수집 대상으로 잡힘")
    m = NAME_RE.match(name)
    if not m:
        fails.append(f"파일명이 `{{yyyy-mm-dd_HHMMSS}}_idea_Total_Summary.md` 형식이 아님: {name}")
    else:
        stamp = m.group(1)
        try:
            datetime.strptime(stamp, "%Y-%m-%d_%H%M%S")
        except ValueError:
            fails.append(f"파일명의 시각이 올바르지 않음: {stamp}")
        first = text.splitlines()[0].strip() if text else ""
        if first != f"실행시간 : {stamp}":
            fails.append(f"첫 줄이 `실행시간 : {stamp}` 가 아님 (현재: {first[:40]!r})")
        fails += [f"종합 시각이 {r['folder']}의 RUN_ID {r['run_id']}보다 이름" for r in runs if stamp < r["run_id"]]

    # 2) 절 찾기
    secs = sections(text)

    def section(key):
        body = next((b for t, b in secs.items() if key in t), None)
        if body is None:
            fails.append(f"`{key}` 절이 없음")
        return body or ""

    overview, picks_body, rest_body = section("실행 개요"), section("먼저 볼 만한 아이디어"), section("나머지 아이디어")
    section("겹치")
    section("참고할 점")

    # 3) 실행 개요
    rows = {}
    for row in table(overview):
        folder = row.get("폴더", "").strip("`")
        if folder in rows:
            fails.append(f"실행 개요에 폴더가 두 번 있음: {folder}")
        rows[folder] = row
    by_folder = {r["folder"]: r for r in runs}
    fails += [f"실행 개요에 폴더가 없음: {f}" for f in by_folder if f not in rows]
    fails += [f"실행 개요에 이번 대상이 아닌 폴더가 있음: {f}" for f in rows if f not in by_folder]
    for folder, row in rows.items():
        r = by_folder.get(folder)
        if not r:
            continue
        want = {"RUN_ID": r["run_id"], "수집": str(len(r["items"])), "요약 성공": str(r["ok"]),
                "검증 결과": f"{r['status']} (WARN {r['warn']})"}
        if picked(r["items"]):
            want["선택"], want["제외"] = map(str, picked(r["items"]))
        for col, val in want.items():
            got = row.get(col, "").strip("`")
            if got != val:
                fails.append(f"실행 개요 {folder}의 {col} 값이 다름 (종합 {got!r}, 실제 {val!r})")
        if LINK_RE.findall(row.get("Main Summary", "")) != [r["main"]]:
            fails.append(f"실행 개요 {folder}의 Main Summary 링크가 {r['main']} 가 아님")

    # 4) 아이디어: 추천 블록과 나머지 표를 같은 모양으로 모은다
    entries = []
    for block in re.split(r"(?m)^### ", picks_body)[1:]:
        fields = dict(re.findall(r"(?m)^- \*\*(.+?)\*\*\s*:\s*(.+?)\s*$", block))
        head = re.sub(r"^\[\d+\]\s*", "", block.splitlines()[0]).strip()
        entries.append({"pick": True, "name": head, "desc": fields.get("한 문장 소개", ""), "score": fields.get("점수", ""),
                        "where": fields.get("폴더 / 카테고리", ""), "text": block})
        fails += [f"추천 {head}: `{f}` 항목이 없음" for f in ("누가 왜 돈을 내나", "고른 이유") if f not in fields]
    if not entries and "추천 없음" not in picks_body:
        fails.append("추천이 없으면 `추천 없음`과 그 이유를 적어야 함")
    for row in table(rest_body):
        entries.append({"pick": False, "name": row.get("아이디어", ""), "desc": row.get("한 줄 설명", ""),
                        "score": row.get("점수", ""), "where": f"{row.get('폴더', '')} / {row.get('카테고리', '')}",
                        "text": " ".join(row.values())})

    ideas = {link: i for r in runs for link, i in r["ideas"].items()}
    count = dict.fromkeys(ideas, 0)
    pick_scores, rest_scores = [], []
    for e in entries:
        links = LINK_RE.findall(e["text"])
        detail = [unquote(u) for u in links if not u.startswith("http")]
        if len(detail) != 1 or detail[0] not in ideas:
            fails.append(f"{e['name']}: 이번 실행의 상세 보고서 링크가 정확히 1개여야 함 (현재 {detail})")
            continue
        i = ideas[detail[0]]
        r = by_folder[i["folder"]]
        count[detail[0]] += 1
        if e["name"].replace("(후속)", "").strip() != i["name"]:
            fails.append(f"{e['name']}: 이름이 상세 보고서 {i['name']} 와 다름")
        if e["score"].strip("* ") != score_text(i["score"]).strip("* "):
            fails.append(f"{i['name']}: 점수가 다름 (종합 {e['score']!r}, 상세 보고서 {score_text(i['score'])!r})")
        if i["desc"] is not None and e["desc"] != i["desc"]:
            fails.append(f"{i['name']}: 설명이 상세 보고서 제목과 다름 ({e['desc'][:40]!r})")
        if e["where"].replace("`", "") != f"{i['folder']} / {i['cat']}":
            fails.append(f"{i['name']}: 폴더 / 카테고리가 다름 ({e['where']!r})")
        if e["pick"] and r["status"] == "FAIL":
            fails.append(f"{i['name']}: 검증 FAIL인 폴더({i['folder']})의 아이디어는 추천할 수 없음")
        if r["status"] == "PASS":
            (pick_scores if e["pick"] else rest_scores).append(score_num(i["score"]))
        urls = [u for u in links if u.startswith("http")]
        if not urls and i["urls"]:
            fails.append(f"{i['name']}: 근거 기사 링크가 없음")
        for u in urls:
            if u not in r["titles"]:
                fails.append(f"{i['name']}: 근거 링크가 {i['folder']} JSON의 성공 항목에 없음 → {u}")
            elif u not in i["text"]:
                fails.append(f"{i['name']}: 근거 링크가 상세 보고서에 없음 → {u}")
    for link, n in count.items():
        if n != 1:
            fails.append(f"아이디어는 한 번씩 있어야 함: {ideas[link]['name']} ({ideas[link]['folder']}) 현재 {n}번")
    if pick_scores != sorted(pick_scores, reverse=True) or (pick_scores and max(rest_scores, default=-1) > pick_scores[-1]):
        fails.append("추천은 점수가 가장 높은 것부터여야 함")

    # 5) 파일 전체의 링크
    known = {u for r in runs for u in r["titles"]}
    for u in dict.fromkeys(LINK_RE.findall(text)):
        if u.startswith("http"):
            if u not in known and u not in picks_body + rest_body:
                warns.append(f"성공 항목이 아닌 링크 → {u}")
        elif not u.startswith("#"):
            target = os.path.normpath(os.path.join(os.path.dirname(path), unquote(u.split("#")[0])))
            if "\\" in u or not exists_exact(root, target):
                fails.append(f"상대 링크의 파일이 없음 → {u}")

    # 6) 빠진 폴더도 이유를 적었는지
    for feed in sorted(glob.glob(os.path.join(glob.escape(root), "*", "rss-feeds.json"))):
        folder = os.path.basename(os.path.dirname(feed))
        if folder not in text:
            warns.append(f"수집 폴더 {folder}가 종합 파일에 없음 (뺐다면 이유를 적는다)")

    print(f"검증 대상: {name} / 폴더 {len(runs)}개, 아이디어 {len(ideas)}개 (추천 {sum(e['pick'] for e in entries)}개)\n")
    for w in warns:
        print(f"[WARN] {w}")
    for e in fails:
        print(f"[FAIL] {e}")
    if fails:
        print(f"\n결과: FAIL {len(fails)}건, WARN {len(warns)}건 → 위 항목을 수정한 뒤 다시 검증하세요.")
        sys.exit(1)
    print(f"결과: PASS (WARN {len(warns)}건)")


def main():
    p = argparse.ArgumentParser(description="종합 파일 자료 뽑기와 검증")
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prep", action="store_true", help="종합 파일에 넣을 값 출력 (파일은 만들지 않음)")
    mode.add_argument("--check", metavar="파일", help="검증할 종합 파일")
    p.add_argument("-r", "--runs", nargs="+", required=True, metavar="폴더=RUN_ID", help="이번 실행의 폴더별 RUN_ID")
    args = p.parse_args()

    if args.check and not os.path.isfile(args.check):
        sys.exit(f"[FAIL] 종합 파일이 없습니다: {args.check}")
    path = os.path.abspath(args.check) if args.check else ""
    root = os.path.dirname(os.path.dirname(path)) if path else os.getcwd()
    pairs = {}
    for arg in args.runs:
        folder, sep, run_id = arg.partition("=")
        folder = folder.strip("/\\")
        if not sep or not re.fullmatch(r"\d{4}-\d{2}-\d{2}_\d{6}", run_id):
            sys.exit(f"[FAIL] -r 은 `폴더=YYYY-MM-DD_HHMMSS` 형식이어야 합니다: {arg}")
        if folder in pairs:
            sys.exit(f"[FAIL] 같은 폴더를 두 번 적었습니다: {folder}")
        pairs[folder] = run_id
    runs = [load_run(root, folder, run_id) for folder, run_id in pairs.items()]
    if args.prep:
        prep(root, runs)
    else:
        check(path, root, runs)


if __name__ == "__main__":
    main()
