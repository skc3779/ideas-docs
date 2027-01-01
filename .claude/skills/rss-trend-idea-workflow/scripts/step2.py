"""RSS 2차 수집: 1차 JSON의 원문 페이지를 방문해 본문 요약을 추가한 JSON을 저장한다.

1차 JSON에 `판단`(선택/보류/제외)이 있으면 `선택`만 연다. 본문을 읽은 글이 MIN_OK 건보다
적을 때만 `보류`를 중요한 순서대로 더 연다. 열지 않은 글은 `수집상태`를 `보류`나 `제외`로 남긴다.
`판단`이 없는 파일은 전처럼 모두 연다.

사용 예 (워크스페이스 루트에서, PowerShell/Bash 공통):
    python .claude/skills/rss-trend-idea-workflow/scripts/step2.py -f 10_idea-google-search

마지막 줄에 `실행시간: YYYY-MM-DD_HHMMSS` 를 출력한다. Step 3 마크다운의 파일명/헤더에 이 값을 그대로 쓴다.
"""
import sys

# Windows 콘솔(cp949)에서도 한글 출력이 깨지지 않도록 강제 UTF-8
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
import time
import unicodedata
from collections import Counter
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, urlencode, urlparse

try:
    import requests
    from bs4 import BeautifulSoup
except ImportError as e:
    sys.exit(
        f"[ERROR] 필수 패키지 누락: {e.name}\n"
        "  -> pip install -r .claude/skills/rss-trend-idea-workflow/requirements.txt"
    )

try:
    from ddgs import DDGS
except Exception:
    try:
        from duckduckgo_search import DDGS
    except Exception:
        DDGS = None
try:
    from googlenewsdecoder import gnewsdecoder
except Exception:
    gnewsdecoder = None


def parse_args():
    parser = argparse.ArgumentParser(
        description="RSS 2차 수집: 원문 페이지 방문 후 요약 JSON 생성"
    )
    parser.add_argument(
        "-f", "--folder", default="10_idea-google-search",
        help="대상 폴더 경로 (기본값: 10_idea-google-search)",
    )
    parser.add_argument(
        "-i", "--input-json", default="",
        help="1차 수집 결과 JSON 경로 (미지정 시 대상 폴더의 최신 파일 자동 선택)",
    )
    parser.add_argument("-o", "--output-json", default="", help="2차 수집 결과 JSON 경로")
    parser.add_argument("-w", "--work", default="", help="저장한 파일 경로를 적어 둘 작업 폴더 (pipeline.py 용)")
    args = parser.parse_args()

    if not os.path.isdir(args.folder):
        sys.exit(f"[ERROR] 대상 폴더가 없습니다: {args.folder}")

    if not args.input_json:
        # 파일명에 포함된 타임스탬프 기준으로 최신 파일 선택
        # (ctime 은 복사/이동 시 바뀌므로 신뢰하기 어렵다)
        files = sorted(glob.glob(os.path.join(args.folder, "trends_data_1차_*.json")))
        if not files:
            sys.exit(f"[ERROR] 대상 폴더({args.folder})에 1차 수집 결과 파일이 없습니다. step1.py 를 먼저 실행하세요.")
        args.input_json = files[-1]
    elif not os.path.exists(args.input_json):
        args.input_json = os.path.join(args.folder, args.input_json)

    if not args.output_json:
        now = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        args.output_json = os.path.join(args.folder, f"trends_data_2차_{now}.json")
    return args


UA = {
    'User-Agent': (
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
        'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36'
    )
}

DISALLOWED_HOSTS = {
    'namu.wiki',
    'wikipedia.org',
    'github.com',
    'telegram.org',
    'desktop.telegram.org',
    'ez3c.tw',
}

MENU_KEYWORDS = [
    '로그인', '회원가입', '전체메뉴', '뉴스레터', '구독', '고객센터', '오피니언',
    '정치', '경제', '사회', '국제', '문화', '스포츠', '연예', '검색', '메뉴',
    'sign up', 'sign in', 'log in', 'subscribe', 'newsletter', 'advertise', 'privacy policy',
]
# 낱말 단위로만 센다. 글자만 보면 '사회복지', '경제적' 같은 본문 낱말까지 메뉴로 세어
# 멀쩡한 기사를 버리게 된다.
MENU_RE = re.compile(
    r'(?<![가-힣a-z])(?:' + '|'.join(re.escape(k) for k in MENU_KEYWORDS) + r')(?![가-힣a-z])',
    re.IGNORECASE,
)

FETCH_RETRIES = 3           # 같은 주소에 다시 시도하는 횟수(일시 오류일 때만)
MIN_OK = 8                  # 본문을 읽은 글이 이보다 적으면 `보류`를 더 연다(데이터 한계 기준과 같음)
MAX_HOLD = 8                # 그때 더 여는 `보류`의 최대 개수
MAX_SEARCH_CANDIDATES = 3   # 원문 주소를 모를 때 검색 결과에서 열어 볼 최대 개수
TITLE_MATCH_MIN = 0.6       # 제목이 같은 기사로 볼 최소 유사도(0~1)
MAX_DATE_GAP = timedelta(days=3)  # 피드 발행일과 페이지 발행일의 허용 차이
# 긴 제목이 똑같으면 더 넓게 본다. 페이지에 기사를 처음 쓴 날을 적는 사이트가 있다.
MAX_DATE_GAP_EXACT = timedelta(days=14)
BLOCKED_STATUS = {401, 403, 407, 429, 451}
BLOCK_PAGE_MARKERS = [
    'just a moment', 'access denied', 'attention required', 'security check',
    'are you a robot', '로봇이 아닙니다', 'enable javascript and cookies',
]
# 같은 기사의 주소 변형으로 보는 것: 추적 값과 모바일 호스트
TRACKING_PARAM_RE = re.compile(
    r'^(utm_\w+|fbclid|gclid|igshid|mc_cid|mc_eid|cmpid|ref|ref_src|from|outputtype)$', re.IGNORECASE)
MOBILE_HOST_RE = re.compile(r'^(?:www|m|mobile|amp)\.')

# 뉴스레터/블로그에 반복되는 상투 문구 (요약 앞부분 잡음 제거용)
BOILERPLATE_PATTERNS = [
    r'\{\{[^}]*\}\}',                                  # {{ first_name | ... }} 템플릿 변수
    r'Read Online\s*\|\s*Sign Up\s*\|\s*Advertise',    # The Rundown AI 헤더
    r'Good morning,?\s*',
    r'Welcome back!?\s*',
]


def host_of(url):
    try:
        return urlparse(url).netloc.lower().replace('www.', '')
    except Exception:
        return ''


def path_of(url):
    try:
        return urlparse(url).path or '/'
    except Exception:
        return '/'


def is_google_news_url(url):
    return 'news.google.com' in host_of(url)


def is_relay_url(url):
    """구글 뉴스·구글 트렌드의 중계 주소인지. 이 주소에는 기사 본문이 없어 원문을 따로 찾아야 한다."""
    return is_google_news_url(url) or host_of(url).startswith('trends.google.')


def normalize_domain(value):
    if not value:
        return ''
    if '://' in value:
        return host_of(value)
    return value.lower().replace('www.', '')


def derive_allowed_domain(item):
    """허용 도메인. 피드 '이름'이 아니라 데이터(출처도메인/링크 호스트)로 판단한다.

    - Google 뉴스: RSS source[url] 기반 `출처도메인`
    - 그 외 모든 피드: 피드가 준 link 의 도메인
      (v1 은 OpenAI/TechCrunch 만 제한해서 geeknews·Stratechery 등이 검색 재탐색 시
       전혀 무관한 사이트(쇼핑몰·Pinterest 등)의 글로 바뀌어 요약되는 문제가 있었다)
    """
    if item.get('출처도메인'):
        return normalize_domain(item['출처도메인'])
    link = item.get('link', '')
    if link and not is_relay_url(link):
        return host_of(link)
    return ''


def canonical_url(url):
    """주소 비교용 형태. 프로토콜, www/모바일 호스트, 추적 값, 끝 슬래시 차이를 없앤다."""
    try:
        u = urlparse(url)
    except Exception:
        return ''
    host = MOBILE_HOST_RE.sub('', u.netloc.lower())
    path = re.sub(r'/amp$', '', u.path.rstrip('/'))
    query = sorted((k, v) for k, v in parse_qsl(u.query, keep_blank_values=True)
                   if not TRACKING_PARAM_RE.match(k))
    return f'{host}{path}?{urlencode(query)}'


def is_same_address(a, b):
    return bool(a) and bool(b) and canonical_url(a) == canonical_url(b)


def domain_matches(url, allowed_domain):
    if not allowed_domain:
        return True
    h = host_of(url)
    return h == allowed_domain or h.endswith('.' + allowed_domain)


def is_root_or_section_url(url):
    p = path_of(url).rstrip('/')
    if p == '':
        return True
    section_only = {'/news', '/sports', '/entertainment', '/economy', '/it', '/world'}
    return p in section_only


def looks_like_article_path(url):
    p = path_of(url).lower()
    if p in {'', '/'}:
        return False
    article_keywords = ['article', 'arti', 'view', 'story', 'news', 'read', '/v/']
    if any(k in p for k in article_keywords):
        return True
    if re.search(r'/20\d{2}/\d{2}/\d{2}/', p):
        return True
    if re.search(r'[a-z0-9-]{20,}', p):
        return True
    return False


def is_valid_candidate_url(url, item, from_search=False):
    """열어 볼 만한 주소인지. 같은 기사인지는 페이지를 연 뒤 check_same_article() 이 판단한다."""
    if not url:
        return False, 'URL 없음'
    if is_relay_url(url):
        return False, '중계 링크'

    host = host_of(url)
    if not host:
        return False, '도메인 파싱 실패'
    if host in DISALLOWED_HOSTS and not is_same_address(url, item.get('link', '')):
        return False, '금지 도메인'

    allowed_domain = derive_allowed_domain(item)
    if allowed_domain and not domain_matches(url, allowed_domain):
        return False, f'허용 도메인 불일치({allowed_domain})'
    if is_root_or_section_url(url):
        return False, '루트/섹션 메인 URL'
    if from_search and not looks_like_article_path(url):
        return False, '기사형 경로 아님'
    return True, '유효'


def title_tokens(title):
    parts = re.findall(r'[^\W_]{2,}', unicodedata.normalize('NFKC', title or '').lower())
    stop = {'속보', '종합', '단독', '뉴스', '기자'}
    return [p for p in parts if p not in stop]


def compact(text):
    """비교용: 글자와 숫자만 남긴다. 따옴표, 말줄임표, 띄어쓰기 차이를 없앤다."""
    text = unicodedata.normalize('NFKC', text or '').lower()
    return ''.join(c for c in text if unicodedata.category(c)[0] in 'LNM')


def numbers_in(text):
    text = re.sub(r'(?<=\d),(?=\d{3})', '', unicodedata.normalize('NFKC', text or ''))
    return {n.lstrip('0') or '0' for n in re.findall(r'\d+', text)}


def item_title_variants(item):
    """피드 제목과, 피드가 덧붙인 말을 뗀 제목."""
    title = (item.get('title') or '').strip()
    out = [title]
    if is_google_news_url(item.get('link', '')):       # "제목 - 언론사"
        out.append(re.sub(r'\s+-\s+[^-]+$', '', title))
    m = re.match(r'^.{1,20}? : (.+)$', title)            # 구글 트렌드 "검색어 : 기사 제목"
    if m:
        out.append(m.group(1))
    return [t for t in dict.fromkeys(out) if t]


def page_title_variants(titles):
    """페이지 제목과, 뒤에 붙은 분류·사이트 이름을 뗀 제목."""
    out = []
    for t in titles:
        out.append(t)
        for m in re.finditer(r'\s+[<|:·–—-]+\s+|\s*[|｜]\s*', t):
            out.append(t[:m.start()])
    return [t for t in dict.fromkeys(x.strip() for x in out) if t]


def title_similarity(a, b):
    """두 제목의 유사도(0~1). 서로 다른 숫자(회차, 날짜, 금액)가 있으면 다른 글로 본다."""
    ca, cb = compact(a), compact(b)
    if not ca or not cb:
        return 0.0
    if ca == cb:
        return 1.0
    na, nb = numbers_in(a), numbers_in(b)
    if na - nb and nb - na:
        return 0.0
    short, long_ = sorted((ca, cb), key=len)
    if len(short) >= 10 and short in long_ and len(short) * 2 >= len(long_):
        return 0.95     # 한쪽이 잘렸거나 말머리가 붙은 경우
    ga = {ca[i:i + 2] for i in range(len(ca) - 1)}
    gb = {cb[i:i + 2] for i in range(len(cb) - 1)}
    if not ga or not gb:
        return 0.0
    return 2 * len(ga & gb) / (len(ga) + len(gb))


def best_title_similarity(item, titles):
    return max(
        (title_similarity(a, b)
         for a in item_title_variants(item) for b in page_title_variants(titles)),
        default=0.0,
    )


def parse_date(value):
    value = (value or '').strip()
    if not value:
        return None
    try:
        d = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        try:
            d = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return None
    return d if d.tzinfo else d.replace(tzinfo=timezone(timedelta(hours=9)))


def check_same_article(item, requested_url, page):
    """연 페이지가 피드가 가리킨 그 기사인지 판단한다. (같음 여부, 이유)

    - 피드가 준 주소 그대로 열렸으면 주소가 곧 증거다. 제목은 나중에 고쳐질 수 있으므로
      제목이나 본문에 피드 제목의 낱말이 어느 정도 있는지만 본다(안내문·첫 화면 대비).
    - 주소를 따로 찾았거나 다른 주소로 넘어갔으면 제목이 같고 발행일이 가까워야 한다.
    """
    similarity = best_title_similarity(item, page['titles'])
    link = item.get('link', '')
    if (not is_relay_url(link) and is_same_address(requested_url, link)
            and is_same_address(page['final_url'], link)):
        tokens = title_tokens(item_title_variants(item)[-1]) if item.get('title') else []
        blob = unicodedata.normalize('NFKC', ' '.join(page['titles']) + ' ' + page['text']).lower()
        hits = sum(1 for t in tokens if t in blob)
        if similarity >= TITLE_MATCH_MIN or hits >= 2 or (tokens and hits * 2 >= len(tokens)):
            return True, '피드가 준 주소와 같음'
        return False, '피드 주소의 내용이 제목과 다름'

    if similarity < TITLE_MATCH_MIN:
        shown = (page['titles'] or ['제목 없음'])[0][:40]
        return False, f'제목이 다른 기사(유사도 {similarity:.2f}, 페이지 제목: {shown})'
    feed_date = parse_date(item.get('발행일'))
    exact = similarity >= 0.95 and len(compact(item_title_variants(item)[-1])) >= 15
    max_gap = MAX_DATE_GAP_EXACT if exact else MAX_DATE_GAP
    if feed_date and page['dates'] and all(abs(d - feed_date) > max_gap for d in page['dates']):
        return False, f"발행일이 다른 기사(페이지 {page['dates'][0]:%Y-%m-%d})"
    return True, f'제목 일치({similarity:.2f})'


def body_mentions_title(item, text):
    """기사 주소는 맞는데 본문 대신 옆의 추천 목록만 읽힌 경우를 거른다.
    제목 낱말이 4개 이상인데 본문에 하나도 없을 때만 다른 내용으로 본다.
    'ai'처럼 짧은 영문은 어느 글에나 있어 세지 않는다."""
    if not item.get('title'):
        return True
    tokens = {t for t in title_tokens(item_title_variants(item)[-1]) if len(t) > 2 or not t.isascii()}
    body = unicodedata.normalize('NFKC', text).lower()
    return len(tokens) < 4 or any(t in body for t in tokens)


def parse_page(html, final_url=''):
    soup = BeautifulSoup(html, 'html.parser')

    def metas(*names):
        out = []
        for n in soup.find_all('meta'):
            key = (n.get('property') or n.get('name') or n.get('itemprop') or '').lower()
            if key in names and (n.get('content') or '').strip():
                out.append(n['content'].strip())
        return out

    titles = metas('og:title', 'twitter:title')
    if soup.title:
        titles.append(soup.title.get_text(' ', strip=True))
    h1s = [t for t in (h.get_text(' ', strip=True) for h in soup.find_all('h1')) if t]
    if len(h1s) == 1:       # 여러 개면 사이트 이름이나 추천 기사일 수 있어 쓰지 않는다
        titles.append(h1s[0])
    dates = [d for d in map(parse_date, metas(
        'article:published_time', 'datepublished', 'article:modified_time', 'datemodified')) if d]
    return {
        'text': extract_text(soup),
        'titles': [t for t in dict.fromkeys(titles) if t],
        'dates': dates,
        'final_url': final_url,
    }


def fetch_page(url):
    """페이지를 연다. 시간 초과나 서버 오류처럼 잠깐 생기는 문제만 같은 주소에 다시 시도한다.
    사이트가 막은 경우(401/403/429 등)에는 다시 시도하지 않는다. (page 또는 None, 실패 이유)"""
    reason = ''
    for n in range(FETCH_RETRIES):
        if n:
            time.sleep(2 * n)
        try:
            resp = requests.get(url, headers=UA, timeout=10)
        except (requests.Timeout, requests.ConnectionError) as e:
            reason = f'접속 실패({type(e).__name__})'
            continue
        except requests.RequestException as e:
            return None, f'접속 실패({type(e).__name__})'
        if resp.status_code >= 500:
            reason = f'HTTP {resp.status_code}'
            continue
        if resp.status_code in BLOCKED_STATUS:
            return None, f'HTTP {resp.status_code}(사이트가 접근을 막음)'
        if resp.status_code != 200:
            return None, f'HTTP {resp.status_code}'
        page = parse_page(resp.content, resp.url)
        head = ' '.join(page['titles'][:1] + [page['text'][:1000]]).lower()
        if len(page['text']) < 1000 and any(k in head for k in BLOCK_PAGE_MARKERS):
            return None, '접근 확인 화면(사이트가 접근을 막음)'
        return page, ''
    return None, reason


def extract_text(soup):
    for tag in soup(['script', 'style', 'nav', 'header', 'footer', 'aside', 'form']):
        tag.decompose()
    # 기사 본문 후보: 텍스트가 가장 많은 <article> (첫 <article> 이 기자정보/공유 박스인 사이트 대응)
    articles = soup.find_all('article')
    container = max(articles, key=lambda a: len(a.get_text(strip=True))) if articles else soup

    def texts_of(root, tags, min_len):
        out = []
        for n in root.find_all(tags):
            t = n.get_text(' ', strip=True)
            if len(t) > min_len:
                out.append(t)
        return out

    # <p> → <li>(GeekNews 처럼 요약을 목록으로 쓰는 사이트) → 페이지 전체 <div> 순으로
    # 처음 200자 이상 확보되는 결과를 사용. 모두 부족하면 가장 긴 결과.
    attempts = [
        lambda: texts_of(container, ['p'], 20),
        lambda: texts_of(container, ['p', 'li'], 20),
        lambda: texts_of(soup, ['div'], 40),
    ]
    best = []
    for get in attempts:
        parts = get()
        if sum(len(t) for t in parts) >= 200:
            best = parts
            break
        if sum(len(t) for t in parts) > sum(len(t) for t in best):
            best = parts
    # 노드 경계를 줄바꿈으로 보존 → summarize() 에서 문장 경계로 사용
    return '\n'.join(best)


def strip_boilerplate(text):
    for pat in BOILERPLATE_PATTERNS:
        text = re.sub(pat, ' ', text, flags=re.IGNORECASE)
    return re.sub(r'[ \t]{2,}', ' ', text).strip()


def nav_noise_ratio(text):
    if not text:
        return 1.0
    return len(MENU_RE.findall(text)) / max(1, len(text) / 50)


def summarize(text):
    if not text:
        return None, "본문 없음"

    fail_keywords = [
        "Google News", "Enable JavaScript", "접속 실패", "본문 추출 실패",
        "Access Denied", "Security Check", "로봇이 아닙니다", "Are you a robot",
        "페이지가 없어요", "잘못되었거나 바뀐",
    ]
    for kw in fail_keywords:
        if kw.lower() in text.lower() and len(text) < 1000:
            return None, f"저품질 텍스트 감지: {kw}"

    if nav_noise_ratio(text) > 0.5:
        return None, "메뉴/네비게이션 텍스트 비중 과다"

    text = strip_boilerplate(text)
    # 문장 경계: 종결부호/종결어미 뒤 공백, 또는 노드 경계(줄바꿈)
    sentences = re.split(r'(?<=[.!?다요])\s+|\n+', text)
    valid_sentences, seen = [], set()
    for s in sentences:
        s = s.strip()
        if len(s) > 15 and s not in seen:
            valid_sentences.append(s)
            seen.add(s)

    if len(valid_sentences) < 2:
        return None, "의미 있는 문장 2개 미만"

    summary = " ".join(valid_sentences[:10])
    if len(summary) < 120:
        summary = " ".join(valid_sentences[:20])
        if len(summary) < 120:
            return None, f"본문 길이 120자 미만 (현재 {len(summary)}자)"

    # 요약문이 너무 길면 자르기 (500자 내외)
    if len(summary) > 500:
        summary = summary[:500] + "..."
    return summary, "성공"


def search_candidates(ddgs, query):
    if ddgs is None:
        return []
    try:
        res = ddgs.text(query, max_results=8) or []
    except Exception:
        res = []
    time.sleep(1)  # 검색 rate limit 완화
    return [r.get('href', '') for r in res if r.get('href')]


def run_id_from_path(path):
    m = re.search(r'(\d{4}-\d{2}-\d{2}_\d{6})', os.path.basename(path))
    return m.group(1) if m else datetime.now().strftime("%Y-%m-%d_%H%M%S")


def collect_article(item, ddgs=None):
    """기사 한 건을 읽어 요약한다. (요약 또는 None, 원문 주소, 실패 이유, 시도한 주소들)

    주소를 알면 그 주소만 읽는다. 읽지 못해도 다른 기사로 대신하지 않는다.
    검색은 중계 주소(구글 뉴스·트렌드)인데 원문 주소를 모르거나, 1차에서 찾은 주소가
    다른 기사로 확인됐을 때만 하고, 찾은 페이지도 같은 기사인지 확인한다.
    """
    link = item.get('link', '')
    relay = is_relay_url(link)
    known = item.get('원문링크') if relay else link
    tried, fail_reason = [], ''

    def try_url(url):
        """(요약, 실패 이유, 다른 기사였는지)"""
        tried.append(url)
        print(f" -> 시도 {len(tried)}: {url}")
        page, reason = fetch_page(url)
        if page is None:
            return None, reason, False
        same, reason = check_same_article(item, url, page)
        if not same:
            return None, reason, True
        if page['text'] and not body_mentions_title(item, page['text']):
            return None, '본문 대신 다른 글 목록이 읽힘', False
        summary, reason = summarize(page['text'])
        return summary, reason, False

    ok, reason = is_valid_candidate_url(known, item)
    if ok:
        summary, reason, different = try_url(known)
        if summary:
            return summary, known, '', tried
        fail_reason = reason
        if not relay or not different:
            return None, '', fail_reason, tried
    elif not relay:
        return None, '', reason, tried
    else:
        print(f" -> 1차 원문링크 없음 또는 무효: {reason}")

    # 중계 주소의 원문 찾기: site: 제한 검색 → 일반 검색 순
    query = item_title_variants(item)[-1] if item.get('title') else ''
    if len(compact(query)) < 10:    # 검색어 한 낱말로는 같은 기사인지 확인할 수 없다
        return None, '', fail_reason or '기사 제목이 없어 원문을 확인할 수 없음', tried
    allowed_domain = derive_allowed_domain(item)
    opened = 0
    for q in ([f"site:{allowed_domain} {query}"] if allowed_domain else []) + [query]:
        for candidate in search_candidates(ddgs, q):
            if any(is_same_address(candidate, t) for t in tried):
                continue
            if not is_valid_candidate_url(candidate, item, from_search=True)[0]:
                continue
            if opened >= MAX_SEARCH_CANDIDATES:
                break
            opened += 1
            summary, reason, different = try_url(candidate)
            if summary:
                return summary, candidate, '', tried
            fail_reason = reason
            if not different:       # 같은 기사이거나 읽지 못한 주소: 다른 글로 넘어가지 않는다
                return None, '', fail_reason, tried
    return None, '', fail_reason or '원문 주소를 찾지 못함', tried


def resolve_google_news(item):
    """구글 뉴스 글의 원문 주소를 찾아 둔다. 못 찾으면 collect_article() 이 검색으로 찾는다."""
    link = item.get('link', '')
    if item.get('원문링크') or not is_google_news_url(link):
        return
    candidates = []
    if gnewsdecoder is not None:
        try:
            decoded = gnewsdecoder(link)
            candidates.append((decoded or {}).get('decoded_url', ''))
        except Exception:
            pass
    if not any(candidates):
        try:
            candidates.append(requests.get(link, headers=UA, timeout=8).url)
        except requests.RequestException:
            pass
    item['원문링크'] = next((u for u in candidates if is_valid_candidate_url(u, item)[0]), '')


def open_item(item, ddgs):
    """글 한 건을 열어 결과를 적는다. 본문을 읽었으면 True."""
    resolve_google_news(item)
    summary, url, fail_reason, tried_urls = collect_article(item, ddgs)
    if summary:
        item['원문링크'] = url
        item['요약정보'] = summary
        item['수집상태'] = '성공'
        print(" -> 요약 성공")
        return True
    item['요약정보'] = f"실패 사유: {fail_reason}, 시도 URL: {', '.join(tried_urls)}"
    item['수집상태'] = '실패'
    print(f" -> 요약 실패: {fail_reason}")
    return False


def collect_all(items, ddgs):
    """선택된 글을 모두 열고, 모자라면 보류를 순서대로 연다. 나머지에는 이유만 적는다."""
    def order(item):
        return item.get('판단순서', 0)

    chosen = sorted((it for it in items if it.get('판단', '선택') == '선택'), key=order)
    holds = sorted((it for it in items if it.get('판단') == '보류'), key=order)
    ok = 0
    for i, item in enumerate(chosen, 1):
        print(f"[{i}/{len(chosen)}] 처리 중: {item['title']}")
        ok += open_item(item, ddgs)
    for i, item in enumerate(holds[:MAX_HOLD], 1):
        if ok >= MIN_OK:
            break
        print(f"[보류 {i}] 본문을 읽은 글이 {ok}건이라 더 엽니다: {item['title']}")
        ok += open_item(item, ddgs)
    for item in items:
        if '수집상태' not in item:
            item['수집상태'] = item['판단']
            item['요약정보'] = f"{item['판단']} 사유: {item.get('판단이유', '')}"


def main():
    args = parse_args()
    with open(args.input_json, 'r', encoding='utf-8') as f:
        items = json.load(f)
    if isinstance(items, dict) and 'data' in items:   # 구버전 {"실행시간":..., "data": [...]} 호환
        items = items['data']

    ddgs = DDGS() if DDGS is not None else None
    if ddgs is None:
        print("[WARN] ddgs/duckduckgo_search 미설치 → 구글 뉴스 원문 검색을 건너뜁니다.")

    collect_all(items, ddgs)

    with open(args.output_json, 'w', encoding='utf-8') as f:
        json.dump(items, f, ensure_ascii=False, indent=2)

    n = Counter(it['수집상태'] for it in items)
    print("2차 수집 완료.")
    print(f"요약 성공: {n['성공']}/{n['성공'] + n['실패']}건")
    if n['제외'] or n['보류']:
        print(f"목록 {len(items)}건 중 열지 않음: 제외 {n['제외']}건, 보류 {n['보류']}건")
    print(f"입력 파일: {args.input_json}")
    print(f"저장 파일: {args.output_json}")
    if args.work:
        with open(os.path.join(args.work, '2차.txt'), 'w', encoding='utf-8') as f:
            f.write(args.output_json)
    print(f"실행시간: {run_id_from_path(args.output_json)}")


if __name__ == '__main__':
    main()
