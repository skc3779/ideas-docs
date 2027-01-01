"""결정표의 문장을 글자 그대로 옮겨 보고서를 채운다. 직접 실행하지 않고 pipeline.py가 쓴다.

모델이 쓰는 것은 추천 아이디어의 상세 문서뿐이다. 나머지 상세 문서(짧은 문서), 메인 보고서, 종합 파일은
여기서 templates/ 의 `{이름}` 자리를 채워 만든다. 그래서 결정표를 원문과 대조하면 이 문서들도 대조한 것이 된다.
"""
import os
import re

from check_outputs import CATEGORIES, CRITERIA, SHORT_MARK, count_line, empty_line
from total_summary import NO_SCORE, cell, is_ok, item_url, picked, read, score_text

TEMPLATES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "templates")
AREAS = {"Software": "소프트웨어 (Software)", "DataAI": "데이터 및 인공지능 (Data & AI)",
         "ITServices": "서비스 및 플랫폼 (IT Services)", "Media": "유튜브 콘텐츠 및 미디어 (YouTube & Media)"}
SCORE_LINES = ("기술 난이도", "초기 비용", "시장 진입", "수요 신호")
LINK_ONLY = "혼삶레터"        # 본문을 길게 옮기지 않고 짧은 요약과 링크만 쓰는 소스
MIN_OK = 8                  # 본문을 읽은 글이 이보다 적으면 데이터 한계로 적는다
FULL, SHORT = "자세한 문서", "짧은 문서"


def template(name):
    return read(os.path.join(TEMPLATES, name))


def fill(name, values):
    return re.sub(r"\{([^{}\n]+)\}", lambda m: str(values[m[1]]), template(name))


def one_line(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def doc_name(run_id, idea):
    return f"{run_id}_idea_{idea['카테고리']}_{idea['이름']}.md"


def kind_of(text):
    """실제 문서를 보고 자세한 문서인지 짧은 문서인지 말한다."""
    return SHORT if SHORT_MARK in text else FULL


def articles(idea, items):
    """10절처럼 쓰는 근거 기사. 제목, 링크, 요약은 수집한 값 그대로다."""
    out = []
    for e in idea["근거"]:
        it = items[e["글"]]
        quote = one_line(it["요약정보"])
        if LINK_ONLY in it["source"] and len(quote) > 80:
            quote = quote[:80].rstrip() + "…"
        out += [f"### {one_line(it['title'])}", f"- **소스**: {it['source']}", f"- **링크**: {item_url(it)}",
                f"- **요약정보**: {quote}", f"- **이 아이디어와의 연결**: {e['연결']}", ""]
    return "\n".join(out).rstrip()


def grades(idea):
    return "\n".join(f"- **{n}. {c}**: `{idea['기준'][c][0]}` — {idea['기준'][c][1]}" for n, c in enumerate(CRITERIA, 1))


def short_doc(run_id, idea, items):
    return fill("idea-short.md", {**idea, "RUN_ID": run_id, "영역": AREAS[idea["카테고리"]], "판정": grades(idea),
                                  "근거기사": articles(idea, items)})


def full_doc(run_id, idea, items):
    """추천 문서를 스크립트가 채운 것. 추천이 바뀌었거나 작성 담당이 두 번 실패했을 때만 쓴다."""
    def rows(head, body):
        return "\n".join([f"| {' | '.join(head)} |", "|" + "---|" * len(head), *(f"| {' | '.join(r)} |" for r in body)])
    mvp, why = idea["MVP"], idea["점수근거"]
    body = {
        1: f"- **영역**: {AREAS[idea['카테고리']]}\n- **세부 카테고리**: {idea['세부카테고리']}\n- **직전 실행과의 관계**: {idea['직전관계']}",
        2: f"- **문제 정의**: {idea['문제']}\n- **타겟 사용자**: {idea['누가언제얼마나']}\n- **지금 해결법**: {idea['지금해결법']}",
        3: rows(("기능", "설명", "기존 대안 대비 차별점"), idea["핵심기능"]),
        4: f"- **MVP 범위 (0~3개월)**: {mvp['만들것']}\n- **만들지 않을 것**: {mvp['만들지않을것']}\n"
           f"- **확장 (3~12개월)**: {idea['확장']}\n- **기술 스택**: {mvp['기술']}",
        5: f"- {idea['수익모델']}",
        6: f"- {idea['첫고객']}",
        7: rows(("기간", "마일스톤", "필요 인력/비용"), [("0~3개월", mvp["만들것"], "정하지 않음"), ("3~12개월", idea["확장"], "정하지 않음")]),
        8: rows(("리스크", "영향", "대응"), idea["위험"]),
        9: "\n".join(f"- **{k}**: {why[k]}" for k in SCORE_LINES) + f"\n\n### 생활 유익성\n{grades(idea)}",
        10: articles(idea, items)}
    out = [f"실행시간 : {run_id}", f"# {idea['이름']}: {idea['한줄설명']}"]
    for head in re.findall(r"(?m)^## .+$", template("idea-detail.md")):
        n = int(re.match(r"## (\d+)", head)[1])
        out.append(re.sub(r"\{.*?\}", str(idea["점수"]), head) + "\n" + body[n])
    return "\n\n".join(out) + "\n"


def main_doc(run_id, folder, d, rows, feeds, previous):
    """메인 보고서. rows는 2차 JSON의 모든 글, previous는 (직전 RUN_ID, {이름: 한줄설명})."""
    items = {it["글ID"]: it for it in rows if is_ok(it)}
    zero = [n for n in feeds if n not in {it["source"] for it in rows}]
    limits = ([f"본문을 읽은 글이 {len(items)}건뿐이다."] if len(items) < MIN_OK else []) + \
        ([f"목록이 0건인 피드: {', '.join(zero)}."] if zero else []) + [d["데이터한계"]]
    themes = [f"{n}. **{t['이름']}**: {t['설명']} (근거: {' / '.join(one_line(items[g]['title']) for g in t['근거'])})"
              for n, t in enumerate(d["테마"], 1)]
    ideas, table = [], []
    for n, i in enumerate(d["아이디어"], 1):
        mark = " (후속)" if i["직전관계"].startswith("(후속)") else ""
        ideas += [f"### [{n}] {AREAS[i['카테고리']]} — {i['이름']}{mark}", f"- **한 줄 요약**: {i['한줄설명']}", f"- **핵심 문제**: {i['문제']}",
                  f"- **해결 방안**: {i['해결방안']}", doc_line(run_id, i, FULL if i.get("자세히") else SHORT), ""]
        links = ", ".join(f"[{cell(one_line(items[e['글']]['title']))}]({cell(item_url(items[e['글']]))})" for e in i["근거"])
        table.append(f"| {i['이름']} | {i['카테고리']} / {i['세부카테고리']} | {score_text(i['점수'])} | "
                     f"{i['한줄설명'].rstrip('.')}. 돈을 낼 사람: {i['수익모델']} | {links} |")
    opened = [it for it in rows if is_ok(it)] + [it for it in rows if it["수집상태"] == "실패"]
    prev, names = previous
    return fill("main-summary.md", {
        "RUN_ID": run_id, "수집일시": f"{run_id[:10]} {run_id[11:13]}:{run_id[13:15]}:{run_id[15:17]}", "폴더": folder,
        "소스": ", ".join(feeds), "건수": count_line(rows), "데이터한계": " ".join(limits), "테마": "\n".join(themes),
        "개수": len(d["아이디어"]), "비움": f"\n{empty_line(len(d['아이디어']), d['비운카테고리'])}\n" if d.get("비운카테고리") else "",
        "아이디어": "\n".join(ideas).rstrip(), "평가표": "\n".join(table),
        "직전실행": f"`{prev}` ({', '.join(names)})" if names else prev, "직전대비": d["직전대비"],
        "글표": "\n".join(f"| {n} | {cell(it['source'])} | {cell(one_line(it['title']))} | {cell(item_url(it))} | {it['수집상태']} |"
                         for n, it in enumerate(opened, 1))})


def doc_line(run_id, idea, kind):
    return f"- **상세 문서**: `{doc_name(run_id, idea)}` ({kind})"


# ---------------------------------------------------------------- 종합 파일

def total_doc(stamp, runs, decisions, picks, words, notes, log):
    """종합 파일. 이름, 설명, 점수, 문서 종류는 바로잡은 뒤의 실제 상세 보고서(runs)에서 읽는다.
    picks는 추천 [(폴더, 이름)], words는 종합 담당이 쓴 글, notes는 참고할 점에 넣을 값."""
    info = {(f, i["이름"]): i for f, d in decisions.items() for i in d["아이디어"]}
    ideas = {(i["folder"], i["name"]): (link, i, r) for r in runs for link, i in r["ideas"].items()}
    rows, total = [], dict.fromkeys(("목록", "선택", "성공", "제외"), 0)
    fewer = ", ".join(f"`{f}` {len(d['아이디어'])}개" for f, d in decisions.items() if len(d["아이디어"]) < len(CATEGORIES))
    for r in runs:
        chosen, dropped = picked(r["items"]) or ("-", "-")
        rows.append(f"| `{r['folder']}` | `{r['run_id']}` | {len(r['items'])} | {chosen} | {r['ok']} | {dropped} | "
                    f"{r['status']} (WARN {r['warn']}) | [Main Summary]({r['main']}) |")
        for k, v in zip(total, (len(r["items"]), chosen, r["ok"], dropped)):
            total[k] += v if isinstance(v, int) else 0

    def links(r, i, count=None):
        return ", ".join(f"[{cell(one_line(r['titles'][u]))}]({cell(u)})" for u in i["urls"][:count])
    chosen = []
    for n, key in enumerate(picks, 1):
        link, i, r = ideas[key]
        d = info[key]
        why = words["추천이유"].get(i["name"]) or \
            f"{i['score']}점이다. 실제 불편은 `{d['기준']['실제 불편'][0]}`, 수익은 `{d['기준']['수익'][0]}`이다. {d['점수이유']}"
        note = " (짧은 문서. 추천에 새로 들어왔지만 실행 계획은 만들지 못했다)" if kind_of(i["text"]) == SHORT else ""
        chosen += [f"### [{n}] {i['name']}", f"- **한 문장 소개**: {i['desc']}", f"- **누가 왜 돈을 내나**: {d['수익모델']}",
                   f"- **점수**: {score_text(i['score'])}", f"- **고른 이유**: {why}", f"- **폴더 / 카테고리**: `{i['folder']}` / {i['cat']}",
                   f"- **상세 보고서**: [{i['name']}]({link}){note}", f"- **근거 기사**: {links(r, i)}", ""]
    rest = sorted((k for k in ideas if k not in picks), key=lambda k: (-float(ideas[k][1]["score"]), k[0], CATEGORIES.index(ideas[k][1]["cat"])))
    low = [f"{k[1]}({info[k]['점수']}점): {info[k]['점수이유']}" for k in rest if info[k]["점수"] <= 2]
    return fill("total-summary.md", {
        "시각": stamp, "개요": "\n".join(rows),
        "합계": f"폴더 {len(runs)}개, 목록 {total['목록']}건, 선택 {total['선택']}건, 본문 성공 {total['성공']}건, "
                f"제외 {total['제외']}건, 아이디어 {len(ideas)}개" + (f" (근거 기사가 1건뿐이라 줄인 폴더: {fewer})" if fewer else ""),
        "빠진폴더": notes["빠진폴더"], "추천": "\n".join(chosen).rstrip() or f"추천 없음. {words['추천없음']}",
        "나머지": "\n".join(
            f"| {i['name']} | {cell(i['desc'])} | `{i['folder']}` | {i['cat']} | {score_text(i['score'])} | "
            f"[{kind_of(i['text'])}]({link}) | {links(r, i, 1)} |" for link, i, r in (ideas[k] for k in rest)),
        "겹침": "\n".join(f"- **{a}**: {b}" for a, b in words["겹침"]) or "- 없음", "추정": words["추정"],
        "낮은점수": bullets(low), "데이터한계": bullets(f"`{f}`: {d['데이터한계']}" for f, d in decisions.items()),
        "경고": bullets(notes["경고"]), "같은기사": "; ".join(notes["같은기사"]), "빈피드": "; ".join(notes["빈피드"]) or "없음",
        "기록": "\n".join(log)})


def bullets(lines):
    lines = list(lines)
    return "\n" + "\n".join(f"  - {x}" for x in lines) if lines else "없음"


def plain_warning(text):
    """검사 경고를 읽는 사람이 아는 말로 바꾼다."""
    name = f"`{text.split(':', 1)[0]}`" if text.startswith("20") else ""
    for key, meaning in (("없는 수치", "기사와 결정표에 없는 숫자가 있다. 계획을 쓰면서 더한 어림값일 수 있다"),
                         ("JSON에 없는 링크", "수집한 기사가 아닌 링크가 있다"), ("요약 실패", "본문을 읽지 못한 기사의 링크가 근거처럼 쓰였다")):
        if key in text:
            detail = re.search(r"\[.*\]", text)
            return f"{name}: {meaning} {detail[0] if detail else ''}".strip()
    return text
