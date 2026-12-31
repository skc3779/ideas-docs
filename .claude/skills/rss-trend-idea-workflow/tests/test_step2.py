"""step2.py 의 "같은 기사인지" 판정 시험. 네트워크를 쓰지 않는다.

실행: python -m unittest discover -s .claude/skills/rss-trend-idea-workflow/tests
"""
import contextlib
import importlib.util
import io
import os
import unittest
from unittest import mock

_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts', 'step2.py')
_spec = importlib.util.spec_from_file_location('step2', _PATH)
step2 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(step2)

GNEWS = 'https://news.google.com/rss/articles/CBMiTEST?oc=5'
YOYANG = 'https://www.yoyangnews.co.kr/news/articleView.html?idxno='


def html(title, body, date='', site=''):
    meta = f'<meta property="article:published_time" content="{date}">' if date else ''
    paras = ''.join(f'<p>{p}</p>' for p in body)
    return (f'<html><head><title>{title}{site}</title><meta property="og:title" content="{title}">'
            f'{meta}</head><body><article>{paras}</article></body></html>')


def body_for(title):
    return [f'{title} 소식을 자세히 전한다. 관계자는 이번 일을 두고 여러 의견을 냈다고 밝혔다.',
            '현장에서는 준비가 더 필요하다는 목소리가 나왔다. 담당 부서는 일정을 다시 살펴보겠다고 말했다.',
            '전문가들은 앞으로의 변화를 차분히 지켜봐야 한다고 설명했다. 자세한 내용은 추후 공개될 예정이다.']


class FakeResponse:
    def __init__(self, url, content='', status=200):
        self.url, self.status_code = url, status
        self.content = content.encode('utf-8')


class FakeWeb:
    """주소별로 정해 둔 응답을 돌려준다. 값이 목록이면 부를 때마다 하나씩 꺼낸다."""

    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def get(self, url, **_):
        self.calls.append(url)
        r = self.pages.get(url, FakeResponse(url, status=404))
        if isinstance(r, list):
            r = r.pop(0)
        if isinstance(r, Exception):
            raise r
        return r if isinstance(r, FakeResponse) else FakeResponse(url, r)


class FakeSearch:
    def __init__(self, urls=()):
        self.urls, self.queries = list(urls), []

    def text(self, query, **_):
        self.queries.append(query)
        return [{'href': u} for u in self.urls]


def run(item, pages, found=()):
    web, search = FakeWeb(pages), FakeSearch(found)
    with mock.patch.object(step2.requests, 'get', web.get), \
            mock.patch.object(step2.time, 'sleep'), \
            contextlib.redirect_stdout(io.StringIO()):
        summary, url, reason, tried = step2.collect_article(item, search)
    return summary, url, reason, web, search


class DirectFeed(unittest.TestCase):
    """피드가 원문 주소를 바로 주는 경우: 그 주소만 읽는다."""
    title = '국시원은 대구, 복지기관은 울산…돌봄 행정지도 재편'
    item = {'title': title, 'link': YOYANG + '24515', '원문링크': YOYANG + '24515',
            '발행일': '2026-12-24 09:00:00'}
    other = html('보건복지부, 통합돌봄 앞서 준비상황 점검', body_for('통합돌봄 복지기관 행정 대구'))

    def test_unreadable_page_is_not_replaced(self):
        for page in ('<html><title>x</title></html>', FakeResponse('', status=404)):
            summary, _, reason, web, search = run(
                self.item, {YOYANG + '24515': page, YOYANG + '24147': self.other}, [YOYANG + '24147'])
            self.assertIsNone(summary)
            self.assertTrue(reason)
            self.assertEqual(set(web.calls), {YOYANG + '24515'})
            self.assertEqual(search.queries, [])

    def test_welfare_words_are_not_menu(self):
        body = ['정부의 이전 계획에 따라 보건의료·사회복지 분야 공공기관의 지역별 배치가 재편된다. '
                '중앙사회서비스원과 사회복지협의회는 울산으로, 국시원은 대구로 옮긴다.',
                '사회보장정보원과 경제사회연구원도 이전 대상이다. 사회복지사와 돌봄 현장의 관심이 크다.',
                '국제기구와 문화재단의 이전 일정은 정치권 협의를 거쳐 정한다고 정부가 설명했다.']
        summary, url, _, _, _ = run(self.item, {YOYANG + '24515': html(self.title, body)})
        self.assertIn('국시원은 대구로', summary)
        self.assertEqual(url, YOYANG + '24515')

    def test_real_menu_still_rejected(self):
        menu = '정치 경제 사회 국제 문화 스포츠 연예 오피니언 로그인 회원가입 구독 검색 ' * 5
        self.assertIsNone(step2.summarize(menu)[0])

    def test_retitled_article_at_same_address_is_kept(self):
        page = html('Anthropic이 나쁜 회사인 이유', body_for('Anthropic 답변을 제한한 사용자'))
        item = {'title': '사용자 모르게 답변을 제한한 Anthropic을 믿을 수 없는 이유',
                'link': 'https://news.hada.io/topic?id=39961&utm_source=rss'}
        self.assertTrue(run(item, {item['link']: page})[0])

    def test_short_title_and_dash_in_title_are_kept(self):
        for title in ('Jarvis', 'EWM - Wayland 앱 창을 Emacs 버퍼로 관리하기'):
            item = {'title': title, 'link': 'https://example.com/2026/Dec/30/post/'}
            self.assertTrue(run(item, {item['link']: html(title, body_for(title))})[0], title)

    def test_redirect_to_other_article_fails(self):
        moved = FakeResponse(YOYANG + '24147', self.other)
        summary, _, reason, _, _ = run(self.item, {YOYANG + '24515': moved})
        self.assertIsNone(summary)
        self.assertIn('제목이 다른 기사', reason)

    def test_sidebar_only_body_fails(self):
        page = html(self.title, body_for('연말 환율 전망과 증시 마감'))
        self.assertIn('다른 글 목록', run(self.item, {YOYANG + '24515': page})[2])

    def test_copyright_notice_sharing_only_ai_fails(self):
        item = {'title': '"스페이스X, 앤트로픽 AI 도용했다가 적발"', 'link': 'https://science.example.com/view.php?key=1'}
        body = ['제호와 주소, 등록번호와 등록일자를 알린다. 발행인과 편집인은 아래와 같다고 적혀 있다.',
                '무단 전재, 재배포 및 AI 데이터 활용 금지. 대표전화와 청소년보호책임자를 안내한다.']
        self.assertIn('다른 글 목록', run(item, {item['link']: html(item['title'].strip('"'), body)})[2])

    def test_retry_only_same_address_on_temporary_error(self):
        ok = html(self.title, body_for(self.title))
        summary, _, _, web, _ = run(self.item, {
            YOYANG + '24515': [step2.requests.Timeout(), FakeResponse('', status=503), FakeResponse(YOYANG + '24515', ok)]})
        self.assertTrue(summary)
        self.assertEqual(web.calls, [YOYANG + '24515'] * 3)

    def test_blocked_site_is_not_retried(self):
        for status in (401, 403, 429):
            _, _, reason, web, search = run(self.item, {YOYANG + '24515': FakeResponse('', status=status)})
            self.assertIn('막음', reason)
            self.assertEqual((len(web.calls), search.queries), (1, []))


class RelayFeed(unittest.TestCase):
    """구글 뉴스: 원문을 찾아야 하므로 주소가 달라도 되지만 같은 기사여야 한다."""
    title = '서울경제진흥원 신임 대표에 이수연 전 서울시 경제실장'
    real = 'https://www.newsis.com/view/NISX20261231_0003930762'
    old = 'https://mobile.newsis.com/view/NISX20241230_0003015012'

    def item(self, url=''):
        return {'title': self.title + ' - 뉴시스', 'link': GNEWS, '원문링크': url,
                '출처도메인': 'newsis.com', '발행일': 'Thu, 31 Dec 2026 01:01:30 GMT'}

    def page(self, title=None, date='2026-12-31T10:01:30+09:00'):
        title = title or self.title
        return html(title, body_for(title), date, ' :: 공감언론 뉴시스 ::')

    def test_found_article_is_kept(self):
        summary, url, _, _, search = run(self.item(self.real), {self.real: self.page()})
        self.assertTrue(summary)
        self.assertEqual((url, search.queries), (self.real, []))

    def test_known_address_unreadable_is_not_replaced(self):
        empty = f'<html><title>{self.title}</title></html>'
        summary, _, _, web, search = run(self.item(self.real), {self.real: empty, self.old: self.page()}, [self.old])
        self.assertIsNone(summary)
        self.assertEqual((web.calls, search.queries), ([self.real], []))

    def test_search_skips_other_article_and_takes_same_one(self):
        other = self.page('서울신용보증재단 신임 이사장에 최항도 前 서울시 기조실장', '2024-12-30T14:49:06+09:00')
        summary, url, _, _, _ = run(self.item(), {self.old: other, self.real: self.page()}, [self.old, self.real])
        self.assertTrue(summary)
        self.assertEqual(url, self.real)

    def test_search_with_only_other_articles_fails(self):
        other = self.page('서울신용보증재단 신임 이사장에 최항도 前 서울시 기조실장', '2024-12-30T14:49:06+09:00')
        summary, _, reason, _, _ = run(self.item(), {self.old: other}, [self.old])
        self.assertIsNone(summary)
        self.assertIn('제목이 다른 기사', reason)

    def test_same_title_but_old_date_fails(self):
        _, _, reason, _, _ = run(self.item(self.real), {self.real: self.page(date='2024-12-31T10:00:00+09:00')})
        self.assertIn('발행일이 다른 기사', reason)

    def test_same_long_title_written_days_earlier_is_kept(self):
        self.assertTrue(run(self.item(self.real), {self.real: self.page(date='2026-12-27T10:00:00+09:00')})[0])

    def test_similar_title_from_last_week_fails(self):
        page = self.page('서울경제진흥원 신임 대표에 이수연 전 경제실장 내정', '2026-12-24T10:00:00+09:00')
        self.assertIn('발행일이 다른 기사', run(self.item(self.real), {self.real: page})[2])

    def test_trends_keyword_only_is_not_searched(self):
        item = {'title': '총학생회', 'link': 'https://trends.google.com/trending/rss?geo=KR'}
        summary, _, _, web, search = run(item, {}, [self.real])
        self.assertIsNone(summary)
        self.assertEqual((web.calls, search.queries), ([], []))


class Titles(unittest.TestCase):
    def test_same_article_written_differently(self):
        for a, b in [
            ('“유럽이 예전 같지 않다고?” … 내년 성장할 국가 3곳 ‘주목’', '"유럽이 예전같지 않다고?"...내년 성장할 국가 3곳 \'주목\''),
            ('반도체 뜨고 건설 꺾이고…수도권 경제 비중 53.3% 역대 최고 [Pick코노미]', '반도체 뜨고 건설 꺾이고…수도권 경제 비중 53.3% 역대 최고'),
            ('한파 속 5000명 모였다… 경상국립대도 규탄', '한파 속 5,000명 모였다...경상국립대도 규탄'),
            ('구글 뚫렸다…해커에 차세대 AI ‘제미나이4’ 코드 도난', '[속보] 구글 뚫렸다…해커에 차세대 AI ‘제미나이4’ 코드 도난당해'),
        ]:
            self.assertGreaterEqual(step2.title_similarity(a, b), step2.TITLE_MATCH_MIN, (a, b))

    def test_different_article_with_shared_words(self):
        for a, b in [
            ('인류, 54년 만에 다시 달로... 맞춤형 암 백신 현실로 성큼', '인류, 54년 만에 다시 달로…아르테미스Ⅱ 발사 성공'),
            ('[사계절 스키장] ③ 스키장이 살아야 지역경제도 산다(끝)', '[사계절 스키장] ② 스키장이 살아야 지역경제도 산다'),
            ('방미통위, 윤석열 정부 YTN 민영화 의결 직권취소', '내란특수본, ‘YTN 민영화 개입 의혹’ 추경호 첫 소환'),
        ]:
            self.assertLess(step2.title_similarity(a, b), step2.TITLE_MATCH_MIN, (a, b))

    def test_address_variants(self):
        base = 'https://www.newsis.com/view/A1?id=3'
        for v in ('http://newsis.com/view/A1/?id=3', 'https://mobile.newsis.com/view/A1?id=3&utm_source=rss',
                  'https://m.newsis.com/view/A1?fbclid=x&id=3#top'):
            self.assertTrue(step2.is_same_address(base, v), v)
        self.assertFalse(step2.is_same_address(base, 'https://www.newsis.com/view/A1?id=4'))


if __name__ == '__main__':
    unittest.main()
