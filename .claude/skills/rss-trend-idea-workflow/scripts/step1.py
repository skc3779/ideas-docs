"""RSS 1차 수집: 피드별 최신 글의 제목/RSS 요약/링크/발행일을 JSON으로 저장한다.

피드만 읽고 기사 페이지는 열지 않는다. 구글 뉴스의 원문 주소도 여기서 찾지 않고,
읽을 글로 선택된 것만 step2.py 가 찾는다.

사용 예 (워크스페이스 루트에서, PowerShell/Bash 공통):
    python .claude/skills/rss-trend-idea-workflow/scripts/step1.py -f 10_idea-google-search
"""
import sys

# Windows 콘솔(cp949)에서도 한글 출력이 깨지거나 UnicodeEncodeError가 나지 않도록 강제 UTF-8
# (기존 $env:PYTHONIOENCODING="utf-8" 접두어가 더 이상 필요 없음)
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import argparse
import json
import os
import re
import time
from collections import Counter
from datetime import datetime
from urllib.parse import urlparse

try:
    import feedparser
    import requests
    from bs4 import BeautifulSoup
except ImportError as e:
    sys.exit(
        f"[ERROR] 필수 패키지 누락: {e.name}\n"
        "  -> pip install -r .claude/skills/rss-trend-idea-workflow/requirements.txt"
    )

DEFAULT_FEEDS = {
    "Google 트렌드": "https://trends.google.com/trending/rss?geo=KR",
    "Google 전체 뉴스": "https://news.google.com/rss?hl=ko&gl=KR&ceid=KR:ko",
    "Google 경제 뉴스": "https://news.google.com/rss/search?q=경제&hl=ko&gl=KR&ceid=KR:ko",
    "Google 과학 뉴스": "https://news.google.com/rss/search?q=과학&hl=ko&gl=KR&ceid=KR:ko",
    "Google AI 뉴스": "https://news.google.com/rss/search?q=AI&hl=ko&gl=KR&ceid=KR:ko",
    "geeknews": "https://feeds.feedburner.com/geeknews-feed",
    "TechCrunch AI": "https://techcrunch.com/category/artificial-intelligence/feed/",
    "OpenAI Blog": "https://openai.com/blog/rss.xml",
}

UA = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    )
}

DEFAULT_LIMIT = 15      # 피드별 목록 개수
SUMMARY_MAX = 300       # RSS 요약 최대 글자 수


def parse_args():
    parser = argparse.ArgumentParser(
        description="RSS 1차 수집: 제목/RSS 요약/링크/발행일 JSON 생성"
    )
    parser.add_argument(
        "-f", "--folder", default="10_idea-google-search",
        help="대상 폴더 경로 (기본값: 10_idea-google-search)",
    )
    parser.add_argument(
        "-i", "--input-json", default="",
        help="피드 설정 JSON 경로(선택). 미지정 시 폴더 내 rss-feeds.json 사용.",
    )
    parser.add_argument("-o", "--output-json", default="", help="출력 JSON 경로")
    parser.add_argument(
        "-n", "--limit", type=int, default=DEFAULT_LIMIT,
        help=f"피드별 목록 개수 (기본값: {DEFAULT_LIMIT}). 본문을 여는 글 수가 아니다",
    )
    parser.add_argument("-w", "--work", default="", help="저장한 파일 경로를 적어 둘 작업 폴더 (pipeline.py 용)")
    args = parser.parse_args()

    if not os.path.isdir(args.folder):
        sys.exit(f"[ERROR] 대상 폴더가 없습니다: {args.folder}")
    if args.limit < 1:
        sys.exit("[ERROR] --limit 은 1 이상이어야 합니다.")

    if not args.input_json:
        args.input_json = os.path.join(args.folder, "rss-feeds.json")
    if not args.output_json:
        now = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        args.output_json = os.path.join(args.folder, f"trends_data_1차_{now}.json")
    return args


def load_feeds(input_json_path):
    if not input_json_path or not os.path.exists(input_json_path):
        print(f"[WARN] 피드 설정 파일이 없어 내장 기본 피드를 사용합니다: {input_json_path}")
        return DEFAULT_FEEDS

    with open(input_json_path, "r", encoding="utf-8") as f:
        payload = json.load(f)

    if isinstance(payload, dict):
        return payload

    if isinstance(payload, list):
        out = {}
        for row in payload:
            if not isinstance(row, dict):
                continue
            name = row.get("name") or row.get("source")
            url = row.get("url")
            if name and url:
                out[name] = url
        if out:
            return out

    raise ValueError("입력 JSON 형식이 올바르지 않습니다. dict 또는 list[dict] 형식이어야 합니다.")


def host_of(url):
    try:
        return urlparse(url).netloc.lower().replace("www.", "")
    except Exception:
        return ""


def is_google_news_url(url):
    return "news.google.com" in (host_of(url) or "")


def is_google_trends_feed(url):
    """피드 '이름'이 아니라 URL로 판별 → rss-feeds.json에서 이름을 바꿔도 동작한다."""
    return "trends.google." in (host_of(url) or "")


def normalize_domain(domain_or_url):
    h = host_of(domain_or_url) if "://" in (domain_or_url or "") else (domain_or_url or "").lower()
    return h.replace("www.", "")


def extract_source_domain(entry):
    src = entry.get("source") if isinstance(entry, dict) else getattr(entry, "source", None)
    if not src:
        return ""
    if isinstance(src, dict):
        href = src.get("href") or src.get("url") or ""
    else:
        href = getattr(src, "href", "") or getattr(src, "url", "") or ""
    return normalize_domain(href) if href else ""


def clean_summary(html, title):
    """피드가 준 요약에서 태그를 떼고 줄인다. 제목을 되풀이할 뿐이면(구글 뉴스 검색) 비운다."""
    soup = BeautifulSoup(html or "", "html.parser")
    links = [a.get_text(" ", strip=True) for a in soup.select("ol li a")]
    if links:       # 구글 전체 뉴스: 같은 사건을 다룬 다른 기사 제목들
        return ("관련 기사: " + " / ".join(links[1:]))[:SUMMARY_MAX] if links[1:] else ""
    text = re.sub(r"\s+", " ", soup.get_text(" ")).strip()
    letters = re.sub(r"\W+", "", text)
    if not letters or letters in re.sub(r"\W+", "", title or ""):
        return ""
    return text[:SUMMARY_MAX] + ("..." if len(text) > SUMMARY_MAX else "")


def collect_google_trends(name, url, limit):
    rows = []
    resp = requests.get(url, headers=UA, timeout=10)
    soup = BeautifulSoup(resp.content, "xml")
    for item in soup.find_all("item")[:limit]:
        title_node = item.find("title")
        title = title_node.text if title_node else ""
        news_item = item.find("ht:news_item")
        if news_item:
            nt = news_item.find("ht:news_item_title")
            nu = news_item.find("ht:news_item_url")
            final_title = f"{title} : {nt.text if nt else ''}"
            final_link = nu.text if nu else ""
        else:
            final_title = title
            link_node = item.find("link")
            final_link = link_node.text if link_node else ""
        others = [n.text.strip() for n in item.find_all("ht:news_item_title")[1:] if n.text.strip()]
        pub = item.find("pubDate")
        rows.append({
            "source": name,
            "title": final_title,
            "link": final_link,
            "RSS요약": ("관련 기사: " + " / ".join(others))[:SUMMARY_MAX] if others else "",
            "발행일": pub.text if pub else "",
        })
    return rows


def collect_rss(name, url, limit):
    rows = []
    d = feedparser.parse(url, agent=UA["User-Agent"])
    if not d.entries:       # 구글 뉴스 검색 피드는 가끔 빈 목록을 준다
        time.sleep(3)
        d = feedparser.parse(url, agent=UA["User-Agent"])
    if not d.entries:
        print(f"  [WARN] {name}: 항목 0개 (피드 URL/접속 상태 확인 필요)")
    for entry in d.entries[:limit]:
        row = {
            "source": name,
            "title": entry.get("title", ""),
            "link": entry.get("link", ""),
            "RSS요약": clean_summary(entry.get("summary", ""), entry.get("title", "")),
            "발행일": entry.get("published", "") or entry.get("updated", ""),
        }
        if is_google_news_url(row["link"]):
            row["원문링크"] = ""      # 선택된 글만 step2 에서 찾는다
            row["출처도메인"] = extract_source_domain(entry)
        else:
            # 일반 피드는 link 자체가 원문 (geeknews/TechCrunch/OpenAI/ByteByteGo 등 공통)
            row["원문링크"] = row["link"]
        rows.append(row)
    return rows


def main():
    args = parse_args()
    feeds = load_feeds(args.input_json)

    data = []
    for name, url in feeds.items():
        print(f"Fetching {name}...")
        try:
            if is_google_trends_feed(url):
                data.extend(collect_google_trends(name, url, args.limit))
            else:
                data.extend(collect_rss(name, url, args.limit))
        except Exception as e:
            print(f"  [ERROR] {name}: {e}")

    with open(args.output_json, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print(f"1차 수집 완료. 총 항목 수: {len(data)}")
    counts = Counter(row["source"] for row in data)
    for src in feeds:
        print(f"  - {src}: {counts[src]}건" + ("" if counts[src] else "  [WARN] 0건"))
    print(f"저장 파일: {args.output_json}")
    if args.work:
        os.makedirs(args.work, exist_ok=True)
        with open(os.path.join(args.work, "1차.txt"), "w", encoding="utf-8") as f:
            f.write(args.output_json)


if __name__ == "__main__":
    main()
