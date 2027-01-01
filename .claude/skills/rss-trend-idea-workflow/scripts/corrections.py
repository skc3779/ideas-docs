"""종합 단계가 찾은 사실 오류를 그 실행의 폴더 보고서에 반영한다. 직접 실행하지 않고 pipeline.py가 쓴다.

종합 담당은 무엇이 틀렸는지만 `수정표.json`에 적고, 파일은 이 스크립트가 고친다.
- 저장된 원문(자료.md)에 그대로 있는 말을 근거로 댄 것만 고친다.
- 고치기 전 보고서와 결정표를 작업 폴더에 보관하고, 늘 그 사본에서 다시 계산한다. 그래서 몇 번을
  실행해도 결과가 같다.
- 한 건씩 고치고 검사한다. 검사에서 걸린 건은 그 건만 되돌린다.
"""
import glob
import json
import os
import re

KEEP = "고치기전"
LOG_HEADS = ("### 바로잡은 내용", "### 확인 필요")
MIN_BEFORE = 6          # `전`의 최소 글자 수. 짧으면 맞는 문장까지 바뀔 수 있다


def read_raw(path):
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def write_raw(path, text):
    """내용이 다를 때만 쓴다."""
    if not os.path.isfile(path) or read_raw(path) != text:
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)


def originals(keep, folder, run_id, decision):
    """{경로: 고치기 전 내용}. 처음 부를 때 사본을 만들고, 그 뒤에는 사본만 읽는다."""
    if not os.path.isdir(keep):
        half = keep + ".tmp"
        os.makedirs(half, exist_ok=True)
        for p in [*glob.glob(os.path.join(glob.escape(folder), f"{run_id}_idea_*.md")), decision]:
            write_raw(os.path.join(half, os.path.basename(p)), read_raw(p))
        os.replace(half, keep)
    return {(decision if name == os.path.basename(decision) else f"{folder}/{name}"): read_raw(os.path.join(keep, name))
            for name in sorted(os.listdir(keep))}


def load_plan(path):
    """수정표를 읽어 (고칠 것, 확인 필요, 모양 오류)를 돌려준다."""
    try:
        with open(path, encoding="utf-8") as f:
            plan = json.load(f)
        fixes, asks = plan["고칠것"], plan["확인필요"]
        for c in fixes:
            if not all(isinstance(c[k], str) and c[k].strip() for k in ("폴더", "내용", "근거글", "원문")) or not c["고침"] \
                    or not all(isinstance(e[k], str) for e in c["고침"] for k in ("전", "후")):
                raise ValueError("고칠것에는 폴더, 내용, 근거글, 원문, 고침[{전, 후}]이 있어야 함")
            s = c.get("점수변경")
            if s and not (isinstance(s["아이디어"], str) and isinstance(s["점수"], int)
                          and all(isinstance(g, dict) for g in s.get("기준", {}).values())
                          and all(isinstance(t, str) for t in s.get("점수근거", {}).values())):
                raise ValueError("점수변경에는 아이디어와 정수 점수가 있어야 함")
        for a in asks:
            if not all(isinstance(a[k], str) and a[k].strip() for k in ("폴더", "문장", "이유")):
                raise ValueError("확인필요에는 폴더, 문장, 이유가 있어야 함")
        return fixes, asks, []
    except FileNotFoundError:
        return [], [], ["수정표.json이 없음. 고칠 것이 없어도 빈 목록으로 써야 함"]
    except KeyError as e:
        return [], [], [f"수정표.json에 {e} 항목이 없음"]
    except (OSError, ValueError, TypeError, AttributeError) as e:
        return [], [], [f"수정표.json을 읽지 못함: {e}"]


def plain(text):
    """띄어쓰기와 따옴표 모양만 무시하고 견준다. 숫자 사이의 기호는 남긴다."""
    return re.sub(r"[\s\"'“”‘’]+", "", text)


def digits(text):
    return {d.replace(",", "") for d in re.findall(r"\d+(?:[.,]\d+)*", text)}


def article(material, gid):
    """자료.md에서 그 글의 제목, 링크, 요약."""
    m = re.search(rf"(?ms)^## {re.escape(gid)}\n(.*?)(?=^## |\Z)", material)
    return m.group(1) if m else ""


def problem(c, material):
    """원문으로 확인되지 않거나 맞는 문장까지 바꿀 수 있는 수정이면 그 이유."""
    source = article(material, c["근거글"])
    if not source:
        return f"근거글 {c['근거글']}이 그 폴더의 자료에 없음"
    if len(plain(c["원문"])) < 4 or plain(c["원문"]) not in plain(source):
        return "`원문`이 저장된 글에 그대로 있지 않음"
    for e in c["고침"]:
        before, after = e["전"], e["후"]
        if len(plain(before)) < MIN_BEFORE or plain(before) == plain(after) or not after.strip():
            return f"`전`이 너무 짧거나 `후`와 같음: {before[:40]}"
        if plain(before) in plain(material):
            return f"`전`이 저장된 원문에도 있는 말임. 틀린 부분이 드러나게 앞뒤 말을 더 넣어야 함: {before[:40]}"
        new = digits(after) - digits(before) - digits(source)
        if new:
            return f"`후`의 숫자 {sorted(new)}가 근거글에 없음"
        if any(u not in source for u in re.findall(r"https?://[^\s)\]>\"'|]+", after)):
            return "`후`의 링크가 근거글의 링크와 다름"
    return ""


def swap(text, before, after):
    """(바뀐 글, 바꾼 곳 수). 줄바꿈 방식은 그대로 둔다."""
    pattern = re.escape(before).replace("\\\n", "\r?\n")
    return re.subn(pattern, lambda m: after.replace("\n", "\r\n") if "\r" in m[0] or "\n" not in before and "\r\n" in text
                   else after, text)


def swap_json(node, before, after):
    if isinstance(node, str):
        return node.replace(before, after)
    if isinstance(node, list):
        return [swap_json(x, before, after) for x in node]
    if isinstance(node, dict):
        return {k: swap_json(v, before, after) for k, v in node.items()}
    return node


def put_line(text, head, value):
    """`- **항목**: 값` 줄의 값을 바꾼다."""
    return re.sub(rf"(?m)^(- \*\*(?:\d\. )?{re.escape(head)}\*\*: ).*?(\r?)$", lambda m: m[1] + value + m[2], text)


def rescore(texts, decision, d, change):
    """점수와 판정을 결정표, 상세 9절, 메인 평가표에 함께 적는다. 못 하면 이유를 돌려준다."""
    idea = next((i for i in d["아이디어"] if i["이름"] == change["아이디어"]), None)
    if not idea:
        return f"점수변경의 아이디어 {change['아이디어']}가 없음"
    old, new = idea["점수"], change["점수"]
    if not 1 <= new <= old:
        return f"사실을 바로잡으면서 점수를 올릴 수는 없음 ({old} → {new})"
    detail = next(p for p in texts if p.endswith(f"_idea_{idea['카테고리']}_{idea['이름']}.md"))
    main = next(p for p in texts if p.endswith("_idea_Main_Summary.md"))
    for name, grade in change.get("기준", {}).items():
        if name not in idea["기준"]:
            return f"점수변경의 기준 {name}이 없음"
        idea["기준"][name] = {**idea["기준"][name], **grade}
        g = idea["기준"][name]
        texts[detail] = put_line(texts[detail], name, f"`{g['판정']}` — {g['이유']}")
    for name, why in change.get("점수근거", {}).items():
        if name not in idea["점수근거"]:
            return f"점수변경의 점수근거 {name}이 없음"
        idea["점수근거"][name] = why
        texts[detail] = put_line(texts[detail], name, why)
    idea["점수"] = new
    texts[detail] = re.sub(r"(?m)^(## 9\..*\*\*)\d( / 5\*\*)", rf"\g<1>{new}\2", texts[detail])
    texts[main] = re.sub(rf"(?m)^(\|[^|\n]*{re.escape(idea['이름'])}[^|\n]*\|.*?\*\*)\d( / 5\*\*)", rf"\g<1>{new}\2", texts[main])
    texts[decision] = json.dumps(d, ensure_ascii=False, indent=2)
    return ""


def one_fix(c, texts, decision, material):
    """한 건을 반영한 새 내용. (내용, {파일: 곳 수}, 못 고친 이유)"""
    why = problem(c, material)
    if why:
        return texts, {}, why
    texts, places = dict(texts), {}
    d = json.loads(texts[decision])
    for e in c["고침"]:
        hit = 0
        for path in texts:
            if path != decision:
                texts[path], n = swap(texts[path], e["전"], e["후"])
                places[path] = places.get(path, 0) + n
                hit += n
        if not hit:
            return texts, {}, f"`전`이 보고서에 글자 그대로 없음: {e['전'][:40]}"
        d = swap_json(d, e["전"], e["후"])
    texts[decision] = json.dumps(d, ensure_ascii=False, indent=2)
    if c.get("점수변경"):
        why = rescore(texts, decision, d, c["점수변경"])
    return texts, {p: n for p, n in places.items() if n}, why


def apply_folder(fixes, texts, decision, material, check):
    """한 폴더의 수정을 원본에서부터 다시 계산해 쓴다. check()는 지금 파일의 오류 목록을 돌려준다.
    (고친 것 [(수정, 곳)], 못 고친 것 [(수정, 이유)])"""
    done, failed = [], []
    for path, text in texts.items():
        write_raw(path, text)
    for c in fixes:
        new, places, why = one_fix(c, texts, decision, material)
        if not why:
            for path, text in new.items():
                write_raw(path, text)
            errs = check()
            if errs:
                why = "고친 뒤 검사에서 걸려 되돌림: " + "; ".join(errs[:3])
                for path, text in texts.items():
                    write_raw(path, text)
        if why:
            failed.append((c, why))
        else:
            texts = new
            done.append((c, places))
    return done, failed


def one_line(text):
    """따온 말이 표, 제목, 링크로 읽히지 않게 한 줄로 만든다."""
    return re.sub(r"\s+", " ", text).replace("](", "] (").strip()


def said(text):
    """종합 담당이 쓴 설명. 독자가 모르는 글ID `(15-03)`은 뺀다."""
    return re.sub(r"\s?\(\d{2}-\d{2,3}\)", "", one_line(text))


def log_lines(done, failed, asks, link_of):
    out = [LOG_HEADS[0], ""]
    for c, places in done:
        out.append(f"- **`{c['폴더']}`**: {said(c['내용'])}")
        out += [f"  - 고치기 전: \"{one_line(e['전'])}\" → 고친 후: \"{one_line(e['후'])}\"" for e in c["고침"]]
        if c.get("점수변경"):
            out.append(f"  - 점수: {c['점수변경']['아이디어']} {c['점수변경']['전점수']}점 → {c['점수변경']['점수']}점")
        out.append("  - 고친 곳: " + ", ".join(f"`{os.path.basename(p)}` {n}곳" for p, n in places.items()))
        out.append(f"  - 근거 원문: {link_of(c)} \"{one_line(c['원문'])}\"")
    if not done:
        out.append("- 없음")
    out += ["", LOG_HEADS[1], ""]
    for c, why in failed:
        out.append(f"- **`{c['폴더']}`**: {said(c['내용'])} 고치지 못해 보고서에는 그대로 남아 있다. "
                   f"(문장: \"{one_line(c['고침'][0]['전'])}\" / 이유: {one_line(why)})")
    out += [f"- **`{a['폴더']}`**: \"{one_line(a['문장'])}\" — {said(a['이유'])}" for a in asks]
    if not failed and not asks:
        out.append("- 없음")
    return out


def put_log(path, lines):
    """종합 파일의 참고할 점 끝에 기록을 넣는다. 이미 있으면 바꿔 넣는다."""
    raw = read_raw(path)
    text = raw.replace("\r\n", "\n")
    for head in LOG_HEADS:
        text = re.sub(rf"(?ms)^{head}\s*$.*?(?=^##|\Z)", "", text)
    block = "\n".join(lines) + "\n"
    m = re.search(r"(?m)^## .*참고할 점.*$", text)
    nxt = re.search(r"(?m)^## ", text[m.end():]) if m else None
    at = m.end() + nxt.start() if nxt else len(text)
    text = text[:at].rstrip("\n") + "\n\n" + block + ("\n" + text[at:] if nxt else "")
    write_raw(path, text.replace("\n", "\r\n") if "\r\n" in raw else text)
