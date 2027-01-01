"""판단 단계, 중간 결과 검사, 진행 순서 시험. 네트워크와 모델을 쓰지 않는다.

실행: python -m unittest discover -s .claude/skills/rss-trend-idea-workflow/tests
"""
import contextlib
import io
import json
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import check_outputs  # noqa: E402
import pipeline  # noqa: E402
import reports  # noqa: E402
import step1  # noqa: E402
import step2  # noqa: E402

F = '15_test'
RID = '2027-01-02_100000'
RSS = '''<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>
<item><title>응급실 비용이 병원마다 다르다</title><link>https://a.com/1</link><pubDate>Thu, 31 Dec 2026 02:00:00 GMT</pubDate>
<description>&lt;p&gt;환자가 &lt;b&gt;90%&lt;/b&gt;를 낸다&lt;/p&gt;</description></item>
<item><title>돌봄 공백 커진다 - 한겨레</title><link>https://news.google.com/rss/articles/X1</link>
<description>&lt;a href="x"&gt;돌봄 공백 커진다&lt;/a&gt; 한겨레</description><source url="https://www.hani.co.kr">한겨레</source></item>
</channel></rss>'''


def quiet(fn, *args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        result = fn(*args)
    return result, out.getvalue()


def item(n, **extra):
    return {'source': '피드', 'title': f'생활 불편을 다룬 {n}번째 기사 제목', 'link': f'https://a.com/news/{n}',
            '원문링크': f'https://a.com/news/{n}', '발행일': '', 'RSS요약': '요약', **extra}


class Step1(unittest.TestCase):
    def test_keeps_summary_and_opens_no_article(self):
        parsed = step1.feedparser.parse(RSS)
        with mock.patch.object(step1.feedparser, 'parse', return_value=parsed), \
                mock.patch.object(step1.requests, 'get', side_effect=AssertionError('페이지를 열면 안 됨')):
            rows = step1.collect_rss('피드', 'https://a.com/rss', 5)
        self.assertEqual(rows[0]['RSS요약'], '환자가 90% 를 낸다')
        self.assertEqual((rows[1]['RSS요약'], rows[1]['원문링크'], rows[1]['출처도메인']), ('', '', 'hani.co.kr'))


    def test_empty_feed_is_read_once_more(self):
        empty, full = step1.feedparser.parse('<rss/>'), step1.feedparser.parse(RSS)
        with mock.patch.object(step1.feedparser, 'parse', side_effect=[empty, full]), mock.patch.object(step1.time, 'sleep'):
            self.assertEqual(len(step1.collect_rss('피드', 'https://a.com/rss', 5)), 2)


class Step2(unittest.TestCase):
    def collect(self, items, bad=()):
        opened = []

        def fake(it, _):
            opened.append(it['link'])
            return (None, '', '본문 없음', []) if it['link'] in bad else ('요약', it['link'], '', [])
        with mock.patch.object(step2, 'collect_article', fake), mock.patch.object(step2, 'resolve_google_news'):
            quiet(step2.collect_all, items, None)
        return opened

    def test_old_file_without_verdict_opens_all(self):
        items = [item(1), item(2)]
        self.assertEqual(len(self.collect(items)), 2)
        self.assertEqual({it['수집상태'] for it in items}, {'성공'})

    def test_only_chosen_are_opened(self):
        items = [item(n, 판단='선택', 판단이유='x', 판단순서=n) for n in range(8)]
        items += [item(20, 판단='보류', 판단이유='애매함', 판단순서=20), item(21, 판단='제외', 판단이유='인사 소식', 판단순서=21)]
        self.assertEqual(len(self.collect(items)), 8)
        self.assertEqual([it['수집상태'] for it in items[-2:]], ['보류', '제외'])
        self.assertEqual(items[-1]['요약정보'], '제외 사유: 인사 소식')

    def test_holds_fill_shortage_in_order(self):
        items = [item(n, 판단='선택', 판단이유='x', 판단순서=n) for n in range(8)]
        items += [item(n, 판단='보류', 판단이유='x', 판단순서=60 - n) for n in (30, 31, 32)]
        opened = self.collect(items, bad=('https://a.com/news/0', 'https://a.com/news/1'))
        self.assertEqual(opened[8:], ['https://a.com/news/32', 'https://a.com/news/31'])
        self.assertEqual(items[8]['수집상태'], '보류')


NAMES = ('One', 'Two', 'Three', 'Four')


def decision(scores=(3, 2, 2, 3), prefix=''):
    """One이 추천 1순위(점수가 같은 Four보다 카테고리가 앞)."""
    def idea(cat, name, score):
        return {
            '카테고리': cat, '이름': prefix + name, '한줄설명': f'{name} 설명', '세부카테고리': '생활', '직전관계': '신규', '문제': f'{name} 문제다',
            '누가언제얼마나': f'{name}을 매일 겪는다', '지금해결법': f'{name}은 직접 적는다(추정)', '해결방안': f'{name}으로 푼다',
            '수익모델': f'{name} 월 이용료(가설)',
            '기준': {c: ['충족', f'{name} {c} 이유'] for c in check_outputs.CRITERIA} | {'수익': ['부분', f'{name} 지출 근거 없음']},
            '지출근거': [], '점수': score, '점수이유': f'{name}은 근거가 적다',
            '근거': [{'글': '15-05' if name == 'Four' else '15-01', '연결': f'{name}의 근거'}]}
    return {'테마': [{'이름': '비용', '설명': '비용 부담이 나온다', '근거': ['15-01']}], '데이터한계': '글이 적다', '직전대비': '겹치지 않는다',
            '아이디어': [idea(c, n, k) for c, n, k in zip(check_outputs.CATEGORIES, NAMES, scores)]}


def few(*names, source='', scores=(3, 2, 2, 3), prefix=''):
    """names만 낸 결정표. 나머지 카테고리는 비운 이유를 적는다. source를 주면 모두 그 글에만 기댄다."""
    d = decision(scores, prefix)
    d['비운카테고리'] = {i['카테고리']: f"{i['이름']}을 뒷받침할 글이 없다." for i in d['아이디어'] if i['이름'] not in names}
    d['아이디어'] = [i for i in d['아이디어'] if i['이름'] in names]
    for i in d['아이디어'] if source else []:
        i['근거'][0]['글'] = source
    return d


def plan(name, folder=F):
    return {'폴더': folder, '아이디어': name, '핵심기능': [[f'{name} 기능', '설명', '차별점']],
            'MVP': {'만들것': f'{name} 화면', '만들지않을것': '진단', '기술': '웹'}, '확장': '기관용 화면', '첫고객': '동네 모임',
            '위험': [['잊는다', '안 쓴다', '알린다']], '점수근거': {k: f'{name} {k}' for k in reports.SCORE_LINES},
            '기준이유': {c: f'{name} {c} 자세한 이유' for c in check_outputs.CRITERIA}}


class Workspace(unittest.TestCase):
    """임시 작업 공간. 모델 자리에는 정해 둔 결과를 넣는다."""
    FOLDERS, ARGS = (F,), (F,)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(tmp.name)
        for f in self.FOLDERS:
            os.mkdir(f)
            pipeline.dump(f'{f}/rss-feeds.json', {'피드': 'https://a.com/rss'})
        _, self.first = quiet(pipeline.main, ['start', *self.ARGS])
        self.work = self.first.split('작업 폴더: ')[1].splitlines()[0]

    def next(self, *extra):
        return quiet(pipeline.main, ['next', '-w', self.work, *extra])[1]

    def run_(self):
        return pipeline.Run(self.work)

    def order(self, out):
        """출력된 지시 파일의 내용."""
        return '\n'.join(pipeline.ts.read(p) for p in re.findall(r'지시 파일: (\S+)', out))

    def put_list(self, count=4, folder=F):
        path = f'{folder}/trends_data_1차_2027-01-02_095900.json'
        pipeline.dump(path, [item(n) for n in range(1, count + 1)])
        pipeline.write(f'{self.work}/{folder}/1차.txt', path)
        return path

    def judge(self, *lines, name='판단.txt'):
        pipeline.write(f'{self.work}/{name}', '\n'.join(lines))

    def read_articles(self, folder=F):
        """상세 수집까지 끝난 것으로 만든다."""
        path = f'{folder}/trends_data_1차_2027-01-02_095900.json'
        data = pipeline.load(path)
        for it, state in zip(data, ('성공', '실패', '보류', '제외', '성공')):
            it['수집상태'], it['요약정보'] = state, f'{state} 내용'
        pipeline.dump(f'{folder}/trends_data_2차_{RID}.json', data)
        pipeline.write(f'{self.work}/{folder}/2차.txt', f'{folder}/trends_data_2차_{RID}.json')

    def to_decision(self, usable=2):
        """아이디어 담당을 부른 데까지. 본문을 읽은 글은 15-01과 15-05이고 앞의 usable건만 쓸 수 있다."""
        self.put_list(5)
        self.next()
        self.judge('15-01 | 선택 | a', '15-02 | 선택 | b', '15-03 | 보류 | c', '제외 | 인사 소식 | 15-04', '15-05 | 선택 | d')
        self.assertIn('collect 본문', self.next())
        self.read_articles()
        self.assertIn('rss-analyze', self.next())
        self.evidence(usable=usable)
        out = self.next()
        self.assertIn('rss-idea', out)
        return out

    def evidence(self, folder=F, usable=2, **extra):
        """본문을 읽은 글의 근거표. extra는 첫 글에만 넣는다."""
        rows = [{'글ID': g, '본문확인': '일치', '실제불편': 'x', '크기': 'x', '지출신호': '없음', '기존해결법': '없음',
                 '쓸수있음': n < usable, '이유': 'x', '글성격': '보도'} for n, g in enumerate(self.run_().ok_items(folder))]
        rows[0].update(extra)
        pipeline.dump(f'{self.work}/{folder}/근거표.json', rows)

    def decide(self, d, folder=F):
        pipeline.dump(f'{self.work}/{folder}/결정표.json', d)
        return pipeline.check_decision(self.run_(), folder)

    def plans(self, *rows, name='상세계획.json'):
        pipeline.dump(f'{self.work}/{name}', list(rows))

    def doc(self, name, folder=F):
        i = next(i for i in self.run_().decision(folder)['아이디어'] if i['이름'] == name)
        return f'{folder}/{pipeline.doc_name(RID, i)}'

    def write_picks(self):
        """작성 담당 대신 추천 문서를 쓴다."""
        run = self.run_()
        for f, name in run.conf['추천']:
            i = next(i for i in run.decision(f)['아이디어'] if i['이름'] == name)
            pipeline.write(self.doc(name, f), reports.full_doc(RID, i, run.ok_items(f)))


class Flow(Workspace):
    def test_whole_run_writes_one_full_document_and_fills_the_rest(self):
        self.assertIn('collect 목록', self.first)
        self.to_decision()
        material = pipeline.ts.read(f'{self.work}/{F}/자료.md')
        self.assertIn('https://a.com/news/1', material)
        self.assertIn('https://a.com/news/5', material)
        for n in (2, 3, 4):
            self.assertNotIn(f'https://a.com/news/{n}', material)
        self.decide(decision())
        self.plans(plan('One'))
        out = self.next()
        self.assertEqual(out.count('=== 부를 에이전트'), 1)
        self.assertIn('rss-write', out)
        order = self.order(out)
        self.assertIn('One 기능', order)
        self.assertNotIn('Four 문제다', order)
        self.write_picks()
        out = self.next()
        for want in ('보고서 PASS', '=== 끝', f'자세한 문서를 쓴 아이디어: {F}/One', 'Software One 3점', '목록 5건 / 선택 3건'):
            self.assertIn(want, out)
        self.assertEqual([reports.kind_of(pipeline.ts.read(self.doc(n))) for n in NAMES], [reports.FULL] + [reports.SHORT] * 3)

    def test_filled_sentences_are_the_decision_sentences(self):
        self.to_decision()
        self.decide(decision())
        self.plans(plan('One'))
        self.next()
        main = pipeline.ts.read(f'{F}/{RID}_idea_Main_Summary.md')
        d = self.run_().decision(F)
        for want in ('비용 부담이 나온다', '겹치지 않는다', '본문을 읽은 글이 2건뿐이다. 글이 적다',
                     '## 3. 아이디어 제안 (4개)\n\n먼저 볼', '목록 5건 / 선택 3건 / 보류에서 더 연 글 0건 / 본문 성공 2건 / 실패 1건 / 제외 1건 / 보류 1건'):
            self.assertIn(want, main)
        for i in d['아이디어']:
            for k in ('한줄설명', '문제', '해결방안', '수익모델'):
                self.assertIn(i[k], main)
        self.assertEqual((main.count('(자세한 문서)'), main.count('(짧은 문서)')), (1, 3))
        self.assertNotIn('비운 카테고리', main)
        for i in d['아이디어'][1:]:
            text = pipeline.ts.read(self.doc(i['이름']))
            for want in [i[k] for k in ('한줄설명', '문제', '누가언제얼마나', '지금해결법', '해결방안', '수익모델', '점수이유')] + \
                    [f'`{g}` — {why}' for g, why in i['기준'].values()] + ['성공 내용', i['근거'][0]['연결'], 'https://a.com/news/' + i['근거'][0]['글'][-1]]:
                self.assertIn(want, text)

    def test_plan_for_wrong_idea_asks_only_for_the_missing_one(self):
        self.to_decision()
        self.decide(decision())
        self.plans(plan('Four'))        # 추천 1순위는 One
        out = self.next()
        self.assertIn('rss-idea (상세계획)', out)
        order = self.order(out)
        self.assertIn('상세계획_2.json', order)
        self.assertIn('One 문제다', order)
        self.assertNotIn('Two 문제다', order)
        self.plans(plan('One'), name='상세계획_2.json')
        self.assertIn('rss-write', self.next())
        self.assertFalse(self.run_().decision(F)['아이디어'][3].get('자세히'))

    def test_plan_failing_twice_leaves_short_document(self):
        self.to_decision()
        self.decide(decision())
        bad = plan('One')
        bad['MVP'] = '화면'
        self.plans(bad)
        self.assertIn('상세계획', self.next())
        self.assertIn('재시도', self.next())
        out = self.next()
        self.assertIn('짧은 문서로 남긴다', out)
        self.assertIn('보고서 PASS', out)
        self.assertEqual(reports.kind_of(pipeline.ts.read(self.doc('One'))), reports.SHORT)

    def test_written_document_failing_twice_is_filled_by_script(self):
        self.to_decision()
        self.decide(decision())
        self.plans(plan('One'))
        self.next()
        for want in ('재시도', '보고서 PASS'):
            pipeline.write(self.doc('One'), f'실행시간 : {RID}\n\n# One: One 설명\n')
            out = self.next()
            self.assertIn(want, out)
        self.assertIn('두 번 검사에서 걸려', out)
        text = pipeline.ts.read(self.doc('One'))
        for want in ('## 3. 핵심 기능', 'One 기능', '## 8. 리스크', 'One 실제 불편 자세한 이유', '## 10. 참고 RSS FEED'):
            self.assertIn(want, text)

    def test_missing_verdict_is_asked_alone_once_then_folder_stops(self):
        self.put_list()
        self.next()
        self.judge('15-01 | 선택 | a', '제외 | 인사 소식 | 15-03, 15-04')
        out = self.next()
        self.assertIn('재시도', out)
        order = self.order(out)
        self.assertIn('15-02 |', order)
        self.assertNotIn('15-01 |', order)
        self.assertIn('중단', self.next())

    def test_added_verdict_completes_the_first(self):
        path = self.put_list()
        self.next()
        self.judge('15-01 | 선택 | a', '제외 | 인사 소식 | 15-03 15-04')
        self.next()
        self.judge('15-02 | 보류 | b', name='판단_추가.txt')
        self.assertIn('collect 본문', self.next())
        self.assertEqual([(it['판단'], it['판단이유']) for it in pipeline.load(path)],
                         [('선택', 'a'), ('보류', 'b'), ('제외', '인사 소식'), ('제외', '인사 소식')])

    def test_same_article_twice_fails(self):
        self.put_list()
        self.next()
        self.judge('15-01 | 선택 | a', '15-02 | 보류 | b', '제외 | 인사 소식 | 15-01, 15-03, 15-04')
        self.assertIn('두 번 적음', self.next())

    def test_resume_counts_tries_again(self):
        self.next()
        self.assertIn('중단', self.next())
        conf = pipeline.load(f'{self.work}/run.json')
        pipeline.dump(f'{self.work}/run.json', {**conf, '중단': {}})
        self.assertIn('rss-collect', self.next('--resume'))

    def test_resume_after_reports_keeps_them(self):
        self.to_decision()
        self.decide(decision())
        self.plans(plan('One'))
        self.next()
        short = pipeline.ts.read(self.doc('Two'))
        self.assertIn('rss-write', self.next('--resume'))       # 추천 문서만 아직 없다
        self.write_picks()
        self.assertIn('=== 끝', self.next('--resume'))
        self.assertEqual(pipeline.ts.read(self.doc('Two')), short)

    def test_too_many_chosen_fails(self):
        self.put_list(pipeline.SELECT_MAX + 1)
        self.next()
        self.judge(*(f'15-{n:02d} | 선택 | x' for n in range(1, pipeline.SELECT_MAX + 2)))
        out = self.next()
        self.assertIn('상한', out)
        self.assertIn('가장 약한 1건', self.order(out))

    def test_empty_list_stops_folder(self):
        self.put_list(0)
        self.assertIn('목록 0건', self.next())

    def test_repeats_are_dropped_by_rule(self):
        old = [item(1, 수집상태='성공'), item(2, 수집상태='보류'), item(3, 수집상태='제외')]
        pipeline.dump(f'{F}/trends_data_2차_2027-01-01_100000.json', old)
        path = self.put_list()
        self.next()
        got = [it.get('판단이유') for it in pipeline.load(path)]
        self.assertEqual(got, ['직전 실행과 같은 글', None, '직전 실행과 같은 글', None])
        self.assertNotIn('15-01 |', pipeline.ts.read(f'{self.work}/{F}/목록.md'))

    def test_hard_to_read_site_is_marked(self):
        old = [item(n, 수집상태='실패') for n in (90, 91, 92)] + [item(93, 수집상태='제외')]
        pipeline.dump(f'{F}/trends_data_2차_2027-01-01_100000.json', old)
        self.put_list()
        self.next()
        self.assertIn('[최근 본문 0/3건만 읽힌 사이트]', pipeline.ts.read(f'{self.work}/{F}/목록.md'))

    def test_previous_ideas_are_given_as_names_and_lines(self):
        pipeline.write(f'{F}/2027-01-01_100000_idea_Main_Summary.md', '지난 메인')
        pipeline.write(f'{F}/2027-01-01_100000_idea_Media_Old.md', '실행시간 : x\n\n# Old: 지난 설명\n\n지난 본문')
        self.to_decision()
        text = pipeline.ts.read(f'{self.work}/{F}/아이디어자료.md')
        self.assertIn('Old: 지난 설명', text)
        self.assertNotIn('지난 본문', text)

    def test_unusable_article_is_not_passed_on(self):
        self.put_list()
        self.next()
        self.judge('15-01 | 선택 | a', '15-02 | 선택 | b', '제외 | 인사 소식 | 15-03 15-04')
        self.next()
        self.read_articles()
        path = f'{F}/trends_data_2차_{RID}.json'
        data = pipeline.load(path)
        data[1].update(수집상태='성공', 요약정보='로그인 안내')
        pipeline.dump(path, data)
        self.next()
        self.evidence()
        rows = pipeline.load(f'{self.work}/{F}/근거표.json')
        self.assertEqual([r['글ID'] for r in rows], ['15-01', '15-02'])
        rows[1] = {'글ID': '15-02', '쓸수있음': False, '이유': '본문이 아님'}
        pipeline.dump(f'{self.work}/{F}/근거표.json', rows)
        self.assertIn('rss-idea', self.next())
        text = pipeline.ts.read(f'{self.work}/{F}/아이디어자료.md')
        self.assertIn('쓸 수 있는 글 1건', text)
        self.assertNotIn('로그인 안내', text)

    def test_score_caps_and_profit_rule(self):
        self.to_decision()
        d = decision()
        d['아이디어'][0]['점수'] = 4
        self.assertIn('상한은 3점', ' '.join(self.decide(d)))
        d['아이디어'][0]['기준']['수익'][0] = '충족'
        self.assertIn('지출근거', ' '.join(self.decide(d)))
        d['아이디어'][0]['지출근거'] = ['15-01']
        self.evidence(글성격='자사발표·홍보', 지출신호='회사 발표: 2,400만 명 이용')
        self.assertIn('자사 발표', ' '.join(self.decide(d)))
        self.evidence(글성격='보도', 지출신호='월 5만 원을 냄')
        self.assertEqual(self.decide(d), [])

    def test_odd_shape_is_reported_not_raised(self):
        self.to_decision()
        for bad in ('모두 충족', {c: '충족' for c in check_outputs.CRITERIA}):
            d = decision()
            d['아이디어'][0]['기준'] = bad
            self.assertTrue(self.decide(d))

    def test_article_id_in_sentence_fails(self):
        self.to_decision()
        d = decision()
        d['데이터한계'] = '세금 글(15-01)은 회사 블로그다'
        self.assertIn('글ID를 씀', ' '.join(self.decide(d)))
        d['데이터한계'] = '2027-15-01 기준'
        self.assertEqual(self.decide(d), [])

    def test_unread_article_is_not_evidence(self):
        self.to_decision()
        d = decision()
        d['아이디어'][0]['근거'] = [{'글': '15-04', '연결': 'x'}]
        self.assertIn('15-04', ' '.join(self.decide(d)))

    def test_sentences_cannot_break_the_tables(self):
        self.to_decision()
        d = decision()
        d['아이디어'][1]['수익모델'] = '월 1만원 | 연 10만원\n(가설)'
        self.assertEqual(self.decide(d), [])
        self.assertEqual(self.run_().decision(F)['아이디어'][1]['수익모델'], '월 1만원 / 연 10만원 (가설)')

    def test_rating_quoted_from_article_is_not_a_score(self):
        self.to_decision()
        path = f'{F}/trends_data_2차_{RID}.json'
        data = pipeline.load(path)
        data[0]['요약정보'] = '이용자 평점은 4.7 / 5 점이다'
        pipeline.dump(path, data)
        self.decide(decision())
        self.plans(plan('One'))
        self.next()
        self.write_picks()
        self.assertIn('보고서 PASS', self.next())

    def test_changed_report_fails(self):
        self.to_decision()
        self.decide(decision())
        self.plans(plan('One'))
        self.next()
        self.write_picks()
        good = {n: pipeline.ts.read(self.doc(n)) for n in ('One', 'Two')}
        self.assertEqual(pipeline.check_report(self.run_(), F), ([], []))
        for name, old, new, want in [
                ('One', '**3 / 5**', '**4 / 5**', '점수가 결정표'), ('Two', '**2 / 5**', '**3 / 5**', '점수가 결정표'),
                ('One', '`부분`', '`충족`', '수익'), ('Two', '`부분`', '`충족`', '수익'), ('Two', 'Two 설명', '다른 설명', '제목이 결정표'),
                ('One', '## 8. 리스크 및 대응', '## 리스크', '`## 8. 리스크 및 대응` 절이 없음'),
                ('Two', '> 짧은 문서:', '> 문서:', '문서 종류'),
                ('One', 'https://a.com/news/1\n', 'https://a.com/news/1\nhttps://a.com/news/4\n', '제외·보류')]:
            self.assertIn(old, good[name])
            pipeline.write(self.doc(name), good[name].replace(old, new))
            self.assertIn(want, ' '.join(pipeline.check_report(self.run_(), F)[0]))
            pipeline.write(self.doc(name), good[name])

    def test_wrong_counts_fail(self):
        self.to_decision()
        self.decide(decision())
        self.plans(plan('One'))
        self.next()
        self.write_picks()
        path = f'{F}/{RID}_idea_Main_Summary.md'
        pipeline.write(path, pipeline.ts.read(path).replace('목록 5건', '목록 2건'))
        self.assertIn('수집 건수', ' '.join(pipeline.check_report(self.run_(), F)[0]))

    def test_rules_are_cut_by_role(self):
        judge, idea = pipeline.rules('9.', '생활 유익성 기준'), pipeline.rules('1.', '5.', '추천 순서')
        self.assertIn('제외한다', judge)
        self.assertNotIn('## 5.', judge)
        self.assertIn('보정 규칙', idea)
        self.assertIn('앞의 3개', idea)
        self.assertNotIn('## 6.', idea)


class ManyFolders(Workspace):
    FOLDERS = tuple(f'{n}_x' for n in range(20, 26))
    ARGS = (*FOLDERS, '없는폴더')

    def to_evidence(self):
        for f in self.FOLDERS:
            pipeline.dump(self.put_list(folder=f), [item(f'{f}{n}') for n in range(1, 6)])
        self.next()
        self.judge(*(f'{f[:2]}-{n:02d} | 선택 | x' for f in self.FOLDERS for n in (1, 2, 5)), '제외 | 그 밖 | '
                   + ', '.join(f'{f[:2]}-{n:02d}' for f in self.FOLDERS for n in (3, 4)))
        self.next()
        for f in self.FOLDERS:
            self.read_articles(f)
        return self.next()

    def evidence_of(self, f):
        self.evidence(f)

    def decision_of(self, f, scores):
        text = json.dumps(decision(scores, prefix=f'N{f[:2]}'), ensure_ascii=False).replace('15-0', f'{f[:2]}-0')
        pipeline.dump(f'{self.work}/{f}/결정표.json', json.loads(text))

    def test_one_collector_for_all_and_failed_folder_does_not_block_others(self):
        self.assertIn('[WARN] 없는폴더', self.first)
        self.assertEqual(self.first.count('=== 부를 에이전트'), 1)
        ran, lock = [], []

        def fake(cmd, **_):
            f = cmd[cmd.index('-f') + 1]
            ran.append(f)
            lock.append(f)
            self.assertLessEqual(len(lock), pipeline.MAX_PARALLEL)
            if f != '20_x':
                self.put_list(folder=f)
            lock.remove(f)
            return mock.Mock(stdout='1차 수집 완료. 총 항목 수: 4\n긴 출력', returncode=int(f == '20_x'))
        with mock.patch.object(pipeline.subprocess, 'run', fake):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
                pipeline.main(['collect', '목록', '-w', self.work])
            self.assertEqual(sorted(ran), list(self.FOLDERS))
            self.assertIn('20_x: 실패', out.getvalue())
            self.assertNotIn('긴 출력', out.getvalue())
            self.assertIn('재시도', self.next())
            ran.clear()
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
                pipeline.main(['collect', '목록', '-w', self.work])
            self.assertEqual(ran, ['20_x'])     # 끝난 폴더는 다시 하지 않는다
        out = self.next()
        self.assertIn('20_x: 수집 단계를 두 번 실패함', out)
        self.assertIn('rss-judge', out)

    def test_analysis_is_grouped_and_only_failed_folder_is_retried(self):
        out = self.to_evidence()
        self.assertEqual(out.count('rss-analyze'), 2)
        for f in self.FOLDERS[:-1]:
            self.evidence_of(f)
        out = self.next()
        self.assertEqual(out.count('rss-analyze'), 1)
        order = self.order(out)
        self.assertIn('25_x', order)
        self.assertNotIn('20_x', order)

    def test_three_best_of_all_folders_get_full_documents(self):
        self.to_evidence()
        for f in self.FOLDERS:
            self.evidence_of(f)
        self.assertIn('앞의 3개', self.order(self.next()))
        for f in self.FOLDERS:
            self.decision_of(f, (2, 3, 2, 2) if f in ('21_x', '23_x', '24_x', '25_x') else (1, 2, 2, 1))
        best = json.load(open(f'{self.work}/24_x/결정표.json', encoding='utf-8'))
        best['아이디어'][1]['근거'].append({'글': '24-01', '연결': '같은 글은 한 번만 센다'})
        best['아이디어'][1]['기준']['끌림'][0] = '부분'         # 충족이 하나 적어 25_x보다 뒤
        pipeline.dump(f'{self.work}/24_x/결정표.json', best)
        picks = [('21_x', 'N21Two'), ('23_x', 'N23Two'), ('25_x', 'N25Two')]
        self.plans(*(plan(n, f) for f, n in picks))
        out = self.next()
        self.assertEqual(out.count('=== 부를 에이전트: rss-write'), 1)
        self.assertEqual([tuple(x) for x in self.run_().conf['추천']], picks)
        self.write_picks()
        out = self.next()
        self.assertEqual(out.count(': 보고서 PASS'), 6)
        self.assertNotIn('종합 파일', out)        # 폴더를 적어 돌리면 종합은 없다

    def test_failed_decision_is_asked_again_without_the_others(self):
        self.to_evidence()
        for f in self.FOLDERS:
            self.evidence_of(f)
        self.next()
        for f in self.FOLDERS:
            self.decision_of(f, (2, 3, 2, 2))
        self.decision_of('22_x', (2, 5, 2, 2))
        out = self.next()
        order = self.order(out)
        self.assertIn('상한은 3점', order)
        self.assertIn('결정표 ' + self.work + '/22_x/결정표.json', order)
        self.assertNotIn('결정표 ' + self.work + '/21_x/결정표.json', order)
        self.assertIn('21_x / N21Two: Two 설명 (3점', order)


class Corrections(Workspace):
    """종합 단계가 찾은 오류를 폴더 보고서에 반영한다. One은 추천(자세한 문서), 나머지는 짧은 문서다."""
    ARGS = ('all',)
    SOURCE = '수도권에 5㎜ 안팎의 비나 1~7㎝의 눈이 내린다. 경기도는 비상 1단계를 가동했다. 등유는 리터당 1320원이다.'
    WRONG, RIGHT = '수도권에 1~7㎝의 눈이나 비가 온다', '수도권에 5㎜ 안팎의 비나 1~7㎝의 눈이 온다'
    WRONG2, RIGHT2 = '등유가 리터당 1230원이다', '등유가 리터당 1320원이다'

    def setUp(self):
        super().setUp()
        self.to_decision()
        path = f'{F}/trends_data_2차_{RID}.json'
        data = pipeline.load(path)
        data[0]['요약정보'] = self.SOURCE
        pipeline.dump(path, data)
        quiet(pipeline.make_material, self.run_(), F)
        self.old = f'{F}/2027-01-01_100000_idea_Software_Old.md'
        pipeline.write(self.old, self.WRONG)
        d = decision((3, 2, 2, 2))
        for k in (0, 1):
            d['아이디어'][k]['문제'] = self.WRONG + '.'
        d['아이디어'][1]['점수이유'] = self.WRONG2
        self.decide(d)
        self.plans(plan('One'))
        self.next()
        self.write_picks()
        self.assertIn('rss-total', self.next())
        self.before = self.reports()

    def reports(self):
        return {n: pipeline.fix.read_raw(f'{F}/{n}') for n in sorted(os.listdir(F)) if n.endswith('.md')}

    def fix(self, *edits, **extra):
        return {'폴더': F, '내용': 'One: 눈과 비의 양을 합침', '근거글': '15-01', '원문': '5㎜ 안팎의 비나 1~7㎝의 눈',
                '고침': [{'전': a, '후': b} for a, b in edits or [(self.WRONG, self.RIGHT)]], **extra}

    def total(self, *fixes, asks=(), plan=True, **words):
        """종합 담당 대신 수정표와 종합글을 쓴다."""
        pipeline.dump(f'{self.work}/종합글.json', {
            '추천이유': {n: f'{n}을 고른 이유(15-01)' for n in NAMES}, '추천없음': '', '겹침': [['날씨', 'One(15), Two(15)']], '추정': '가격은 가설이다', **words})
        if plan:
            pipeline.dump(f'{self.work}/수정표.json', {'고칠것': list(fixes), '확인필요': list(asks)})

    def finish(self):
        """마지막 `next`. 종합 파일의 시각이 RUN_ID보다 늦게 한다."""
        conf = pipeline.load(f'{self.work}/run.json')
        pipeline.dump(f'{self.work}/run.json', {**conf, '종합파일': '99_idea-total-summary/2027-01-02_110000_idea_Total_Summary.md'})
        return self.next()

    def summary(self):
        return pipeline.ts.read('99_idea-total-summary/2027-01-02_110000_idea_Total_Summary.md')

    def test_total_reads_filled_sentences_once(self):
        order = self.order(f"지시 파일: {self.work}/지시/{sorted(os.listdir(self.work + '/지시'))[-1]}")
        self.assertIn('← 추천', order)
        self.assertIn(self.doc('One'), order)
        self.assertNotIn(self.doc('Two'), order)
        text = pipeline.ts.read(f'{self.work}/{F}/대조.md')
        for want in (self.SOURCE, self.WRONG2, 'Two 크기 이유', 'Three의 근거'):
            self.assertIn(want, text)
        self.assertNotIn('One 크기 자세한 이유', text)      # 자세한 문서에서 본다

    def test_fixes_every_place_of_this_run_only(self):
        self.total(self.fix(), self.fix((self.WRONG2, self.RIGHT2), 원문='등유는 리터당 1320원'))
        out = self.finish()
        for want in ('=== 끝', '고침 2건', '못고침 0건', 'PASS'):
            self.assertIn(want, out)
        after = self.reports()
        for name, text in self.before.items():      # 지난 보고서는 그대로다
            want = text if name == os.path.basename(self.old) else \
                text.replace(self.WRONG, self.RIGHT).replace(self.WRONG2, self.RIGHT2)
            self.assertEqual(after[name], want)
        self.assertNotIn(self.WRONG2, after[os.path.basename(self.doc('Two'))])
        kept = pipeline.ts.read(f'{self.work}/{F}/결정표.json')
        self.assertIn(self.RIGHT, kept)
        self.assertNotIn(self.WRONG2, kept)
        text = self.summary()
        for want in ('### [1] One', 'One을 고른 이유.\n', '[짧은 문서](', '- **날씨**: One(15), Two(15)', '추정에 기댄 부분**: 가격은 가설이다',
                     'Two(2점): ' + self.RIGHT2, self.WRONG, 'DataAI_Two.md` 1곳', 'Main_Summary.md` 2곳', '(https://a.com/news/1)',
                     '### 확인 필요\n\n- 없음'):
            self.assertIn(want, text)

    def test_resume_does_not_apply_twice(self):
        # 고친 말 안에 틀린 말이 들어 있으면 두 번 적용할 때 글이 망가진다
        self.total(self.fix((self.WRONG, self.WRONG + '. ' + self.RIGHT)))
        self.finish()
        once, text = self.reports(), self.summary()
        conf = pipeline.load(f'{self.work}/run.json')
        conf.pop('종합통과')        # 통과를 적기 전에 끊긴 경우
        pipeline.dump(f'{self.work}/run.json', conf)
        pipeline.write(self.doc('One'), self.before[os.path.basename(self.doc('One'))])      # 일부만 고치고 끊긴 경우
        for _ in range(2):
            self.next('--resume')
            self.assertEqual(self.reports(), once)
            self.assertEqual(self.summary(), text)

    def test_unconfirmed_fix_is_refused_and_logged(self):
        bad = [self.fix(원문='눈 9㎝가 내린다'), self.fix(근거글='15-02'), self.fix((self.WRONG, '수도권에 9㎝의 눈이 온다')),
               self.fix(('비상 1단계를 가동했다', '비상 단계를 가동했다')), self.fix(('비가 온다', '눈이 온다')),
               self.fix(('보고서에 없는 문장이다', '바꾼 문장이다')), self.fix((self.WRONG, '[a](https://a.com/news/4) 수도권'))]
        bad.append({**self.fix(), '폴더': '11_other'})
        asks = [{'폴더': F, '문장': '겨울에 몇 차례다', '이유': '근거 글(15-01)에 없음'}]
        self.total(*bad, asks=asks)
        self.assertIn('재시도', self.finish())
        self.assertEqual(self.reports(), self.before)
        self.assertIn('못고침 8건', self.next())
        self.assertEqual(self.reports(), self.before)
        log = self.summary().split('### 바로잡은 내용')[1]
        self.assertIn('"겨울에 몇 차례다" — 근거 글에 없음', log)
        self.assertEqual(log.count('고치지 못해'), 8)

    def test_fix_that_breaks_check_is_rolled_back_alone(self):
        broken = self.fix(('## 실현 가능성 점수: **2 / 5**\n- **점수를 정한 이유**', '- **점수를 정한 이유**'))
        self.total(self.fix(), broken)
        self.finish()
        self.assertEqual(self.reports(), self.before)        # 다시 부를 때는 고치기 전으로 돌려 둔다
        out = self.next()
        self.assertIn('\n- 고침 1건', out)
        self.assertIn('못고침 1건', out)
        self.assertIn(self.RIGHT, pipeline.fix.read_raw(self.doc('Two')))
        self.assertIn('**2 / 5**', pipeline.fix.read_raw(self.doc('Two')))

    def test_score_changes_in_all_places_of_short_and_full_documents(self):
        def change(name, score):
            return {'아이디어': name, '점수': score, '기준': {'수익': ['미충족', '낼 사람이 없다']}, '점수이유': '근거가 무너졌다',
                    '점수근거': {'수요 신호': '약함'}}
        self.total(self.fix(점수변경=change('Two', 1)), self.fix((self.RIGHT, self.RIGHT + ' 그렇다'), 점수변경=change('One', 2)))
        self.finish()
        full, short, main = (pipeline.ts.read(p) for p in (self.doc('One'), self.doc('Two'), f'{F}/{RID}_idea_Main_Summary.md'))
        for text, score in ((full, 2), (short, 1)):
            self.assertIn(f'점수: **{score} / 5**', text)
            self.assertIn('- **3. 수익**: `미충족` — 낼 사람이 없다', text)
        self.assertIn('- **수요 신호**: 약함', full)
        self.assertIn('- **점수를 정한 이유**: 근거가 무너졌다', short)
        self.assertNotIn('수요 신호', short)
        self.assertRegex(main, r'\| One \|[^|]+\| \*\*2 / 5')
        self.assertRegex(main, r'\| Two \|[^|]+\| \*\*1 / 5')
        self.assertRegex(main, r'\| Three \|[^|]+\| \*\*2 / 5')

    def test_score_cannot_rise_or_break_cap(self):
        up = self.fix(점수변경={'아이디어': 'One', '점수': 4})
        over = self.fix(점수변경={'아이디어': 'One', '점수': 3, '기준': {'수익': ['미충족', 'x']}})
        for c, want in ((up, '올릴 수는 없음'), (over, '상한은 2점')):
            self.total(c)
            self.assertIn(want, self.next('--resume'))
            self.assertEqual(self.reports(), self.before)

    DROP = {'아이디어': 'One', '점수': 1, '기준': {'실제 불편': ['미충족', '불편이 없다'], '수익': ['미충족', '낼 사람이 없다']}}

    def test_new_pick_gets_full_document_without_another_total(self):
        self.total(self.fix(점수변경=self.DROP))
        out = self.finish()
        self.assertIn('rss-idea (상세계획)', out)
        self.assertEqual(out.count('=== 부를 에이전트'), 1)
        order = self.order(out)
        self.assertIn(self.RIGHT, order)        # 바로잡은 결정표로 계획을 세운다
        self.plans(plan('Two'), name='상세계획_2.json')
        out = self.next()
        self.assertIn('추천 Two: 2 / 5', out)
        self.assertIn('종합 파일', out)
        text, main = pipeline.ts.read(self.doc('Two')), pipeline.ts.read(f'{F}/{RID}_idea_Main_Summary.md')
        self.assertEqual(reports.kind_of(text), reports.FULL)
        for want in ('Two 기능', '## 8. 리스크', self.RIGHT):
            self.assertIn(want, text)
        self.assertNotIn(self.WRONG, text)
        self.assertIn('DataAI_Two.md` (자세한 문서)', main)
        total = self.summary()
        picks, rest = total.split('## 3. 나머지')[0], total.split('## 3. 나머지')[1].split('## 4.')[0]
        self.assertIn('### [1] Two', picks)
        self.assertNotIn('짧은 문서', picks)
        self.assertIn('| One |', rest)
        self.assertIn('[자세한 문서](', rest)        # 내려간 아이디어의 문서는 그대로 자세하다
        done = self.reports()
        conf = pipeline.load(f'{self.work}/run.json')
        conf.pop('종합통과')
        pipeline.dump(f'{self.work}/run.json', conf)
        self.assertIn('=== 끝', self.next('--resume'))
        self.assertEqual(self.reports(), done)

    def test_new_pick_without_plan_is_labelled_short(self):
        self.total(self.fix(점수변경=self.DROP))
        self.finish()
        self.assertIn('재시도', self.next())
        out = self.next()
        self.assertIn('=== 끝', out)
        self.assertIn('(PASS', out)
        picks = self.summary().split('## 3. 나머지')[0]
        self.assertIn('### [1] Two', picks)
        self.assertIn('(짧은 문서. 추천에 새로 들어왔지만', picks)

    def test_unconfirmed_idea_is_not_recommended(self):
        ask = {'폴더': F, '문장': '62%가 겪는다', '이유': '원문에 없다', '추천제외': 'One'}
        self.total(asks=[{**ask, '추천제외': 'Nobody'}])
        self.assertIn('아이디어 이름이 아님', self.finish())
        self.total(asks=[ask])
        self.plans(plan('Two'), name='상세계획_2.json')
        out = self.next()
        self.assertIn('(PASS', out)
        self.assertIn('### [1] Two', self.summary())
        self.assertIn('아이디어 `One`를 추천에서 뺐다', self.summary())

    def test_no_recommendation_keeps_reason(self):
        self.total(추천없음='모두 근거가 약하다')
        self.assertIn('(PASS', self.finish())
        self.assertIn('추천 없음. 모두 근거가 약하다', self.summary())

    def test_total_check_failing_restores_reports(self):
        self.total(self.fix())
        with mock.patch.object(pipeline.ts, 'check', side_effect=lambda path, *_: print(
                '' if '되돌림' in pipeline.ts.read(path) else '[FAIL] 시험용 오류')):
            out = self.finish()
        self.assertIn('고치기 전으로 되돌린다', out)
        self.assertEqual(self.reports(), self.before)
        self.assertNotIn(self.RIGHT, pipeline.ts.read(f'{self.work}/{F}/결정표.json'))
        self.assertIn('되돌림', self.summary())

    def test_missing_or_odd_result_is_asked_again_then_noted(self):
        self.total(plan=False)
        self.assertIn('수정표.json이 없음', self.finish())
        pipeline.write(f'{self.work}/수정표.json', '{"고칠것": ["x"], "확인필요": []}')
        pipeline.write(f'{self.work}/종합글.json', '{}')
        out = self.next()
        self.assertIn('=== 끝', out)
        self.assertIn('아무것도 고치지 않았다', self.summary())
        self.assertIn('실제 불편은 `충족`', self.summary())       # 고른 이유는 결정표에서 채운다

    def test_total_agent_writing_nothing_twice_still_leaves_summary(self):
        self.assertIn('재시도', self.next())
        self.assertIn('=== 끝', self.finish())
        self.assertIn('아무것도 고치지 않았다', self.summary())

    def test_nothing_to_fix(self):
        self.total()
        self.assertIn('고침 0건', self.finish())
        self.assertEqual(self.reports(), self.before)
        self.assertIn('### 바로잡은 내용\n\n- 없음\n\n### 확인 필요\n\n- 없음', self.summary())

    def test_wrong_document_label_fails(self):
        self.total()
        self.finish()
        path = '99_idea-total-summary/2027-01-02_110000_idea_Total_Summary.md'
        pipeline.write(path, self.summary().replace('[짧은 문서](', '[상세 보고서](', 1))
        _, out = pipeline.call(pipeline.ts.check, os.path.abspath(path), os.getcwd(), pipeline.load_runs({F: RID}))
        self.assertIn('짧은 문서인지', out)


class FewIdeas(Workspace):
    """기사 1건에만 기대면 아이디어는 1~2개, 아니면 4개다."""

    def test_one_usable_article_gives_one_or_two(self):
        out = self.to_decision(usable=1)
        self.assertIn('결정표.json (쓸 수 있는 글이 1건뿐: 아이디어 1~2개)', self.order(out))
        for names in (NAMES[:1], NAMES[2:3], NAMES[:2], NAMES[1:3]):
            self.assertEqual(self.decide(few(*names, source='15-01')), [], names)
        for names in ((), NAMES[:3], NAMES):
            self.assertIn(f'1~2개여야 함 (현재 {len(names)}개)', ' '.join(self.decide(few(*names, source='15-01'))))

    def test_many_articles_but_all_ideas_on_one(self):
        self.assertNotIn('1건뿐', self.order(self.to_decision()).split('## 1.')[0])
        for names in (NAMES[:3], NAMES):
            self.assertIn('1~2개여야 함', ' '.join(self.decide(few(*names, source='15-05'))))
        for names in (NAMES[:1], NAMES[:2]):
            self.assertEqual(self.decide(few(*names, source='15-05')), [])

    def test_two_articles_need_four_ideas(self):
        self.to_decision()
        self.assertEqual(self.decide(few(*NAMES)), [])
        for names in (('One', 'Four'), ('One', 'Two', 'Four')):
            self.assertIn(f'4개여야 함 (현재 {len(names)}개', ' '.join(self.decide(few(*names))))

    def test_same_article_listed_twice_counts_once(self):
        self.to_decision()
        path = f'{F}/trends_data_2차_{RID}.json'
        data = pipeline.load(path)
        data[4]['원문링크'] = data[0]['원문링크']       # 목록 주소는 다르고 원문이 같은 글
        pipeline.dump(path, data)
        self.assertIn('1~2개여야 함 (현재 4개)', ' '.join(self.decide(decision())))

    def test_empty_categories_need_a_reason_each(self):
        self.to_decision()
        for change in ({}, {'Media': 'x'}, {'DataAI': 'x', 'ITServices': 'x', 'Media': ''}, 'DataAI, ITServices, Media',
                       {c: 'x' for c in check_outputs.CATEGORIES}):
            self.assertTrue(self.decide({**few('One'), '비운카테고리': change}), change)
        self.assertIn('비운카테고리', ' '.join(self.decide({**decision(), '비운카테고리': {'Media': 'x'}})))
        twice = few('One', 'Two')
        twice['아이디어'][1]['카테고리'] = 'Software'
        self.assertIn('한 카테고리에 하나까지', ' '.join(self.decide(twice)))

    def test_whole_run_with_one_idea(self):
        self.to_decision(usable=1)
        self.decide(few('Three', source='15-01'))
        self.plans(plan('Three'))
        self.assertIn('rss-write', self.next())
        self.write_picks()
        out = self.next('--resume')
        line = '낸 아이디어: 1개. 비운 카테고리: `Software` — One을 뒷받침할 글이 없다; `DataAI` — Two을 뒷받침할 글이 없다; `Media` — Four을 뒷받침할 글이 없다'
        for want in ('보고서 PASS', f'자세한 문서를 쓴 아이디어: {F}/Three', 'ITServices Three 2점\n  ' + line):
            self.assertIn(want, out)
        main = f'{F}/{RID}_idea_Main_Summary.md'
        self.assertEqual(sorted(n for n in os.listdir(F) if n.endswith('.md')),
                         [f'{RID}_idea_ITServices_Three.md', os.path.basename(main)])
        good = pipeline.ts.read(main)
        self.assertIn('## 3. 아이디어 제안 (1개)\n\n- **' + line.replace('어:', '어**:', 1) + '\n\n먼저 볼', good)
        for old, new in (('제안 (1개)', '제안 (4개)'), ('어**: 1개', '어**: 2개'), ('`Media` — ', '`Media`'), ('- **낸 아이디어**', '- 낸 아이디어')):
            self.assertIn(old, good)
            pipeline.write(main, good.replace(old, new))
            self.assertIn('아이디어', ' '.join(pipeline.check_report(self.run_(), F)[0]), new)
        pipeline.write(main, good)
        self.assertEqual(pipeline.check_report(self.run_(), F), ([], []))

    def test_no_usable_article_stops_folder(self):
        self.to_decision(usable=0)
        self.decide(few('One'))
        self.assertIn('쓸 수 있는 글이 아님', self.next())
        self.assertEqual(self.decide({**few(), '테마': [{'이름': '없음', '설명': '없음', '근거': []}]}), ['쓸 수 있는 글이 0건이라 아이디어를 낼 수 없음'])
        out = self.next()
        self.assertIn(f'{F}: 중단 (아이디어 단계 실패: 쓸 수 있는 글이 0건', out)
        self.assertFalse([n for n in os.listdir(F) if n.endswith('.md')])


class CheckedFiles(Workspace):
    """check_outputs.py만 따로 돌릴 때. 새 규칙은 정한 실행시간부터 적용한다."""
    OLD = '2027-01-01_235959'

    def check(self, d, rid):
        """그 실행시간으로 보고서를 만들어 검사한 [FAIL] 줄."""
        for n in os.listdir(F):
            if n.endswith('.md') or '2차' in n:
                os.remove(f'{F}/{n}')
        rows = [{**item(n), '글ID': f'15-0{n}', '수집상태': '성공', '요약정보': f'{n}번 글. 더 보기 https://a.com/news/{6 - n}'} for n in (1, 5)]
        pipeline.dump(f'{F}/trends_data_2차_{rid}.json', rows)
        items = {it['글ID']: it for it in rows}
        for i in d['아이디어']:
            pipeline.write(f'{F}/{reports.doc_name(rid, i)}', reports.short_doc(rid, i, items))
        pipeline.write(f'{F}/{rid}_idea_Main_Summary.md', reports.main_doc(rid, F, d, rows, {'피드': ''}, ('없음', {})))
        return [ln for ln in pipeline.ts.run_folder_check(F, rid)[1].splitlines() if ln.startswith('[FAIL]')]

    def test_new_runs_follow_the_count_rule(self):
        for names, source, want in (
                (NAMES[:1], '15-01', ''), (NAMES[:2], '15-01', ''), (NAMES[:3], '15-01', '1~2개여야 함 (현재 3개)'),
                (NAMES, '15-01', '1~2개여야 함 (현재 4개)'), (NAMES, '', ''), (('One', 'Four'), '', '4개여야 함 (현재 2개'),
                (('One', 'Two', 'Four'), '', '4개여야 함 (현재 3개')):
            for rid in (check_outputs.COUNT_RULE_SINCE, RID):
                fails = self.check(few(*names, source=source), rid)
                self.assertEqual(len(fails), int(bool(want)), (names, source, fails))
                self.assertIn(want, ' '.join(fails))

    def test_past_runs_keep_their_own_rule(self):
        self.assertEqual(self.check(few(*NAMES, source='15-01'), self.OLD), [])
        fails = self.check(few('One', 'Two', source='15-01'), self.OLD)
        self.assertEqual(len(fails), 2)
        self.assertIn('ITServices 상세 파일이 정확히 1개여야 함', fails[0])

    def test_stray_document_fails(self):
        self.check(few('One', 'Two', source='15-01'), RID)
        text = pipeline.ts.read(f'{F}/{RID}_idea_DataAI_Two.md')
        pipeline.write(f'{F}/{RID}_idea_Media_Stray.md', text)
        out = pipeline.ts.run_folder_check(F, RID)[1]
        for want in ('1~2개여야 함 (현재 3개)', '실제 문서(3개)와 다름', '비운 카테고리(ITServices)'):
            self.assertIn(want, out)


class MixedTotal(Workspace):
    """4개를 낸 폴더와 줄인 폴더가 섞인 종합 보고서."""
    OTHER = '16_test'
    FOLDERS, ARGS = (F, OTHER), ('all',)
    TOTAL = '99_idea-total-summary/2027-01-02_110000_idea_Total_Summary.md'
    WRONG, RIGHT = '등유가 리터당 1230원이라 근거가 없다', '등유가 리터당 1320원이라 근거가 없다'

    def to_total(self, first, second, picks):
        """종합 담당을 부른 데까지. 16_test는 쓸 수 있는 글이 1건뿐이다."""
        for f in self.FOLDERS:
            pipeline.dump(self.put_list(folder=f), [item(f'{f[:2]}{n}') for n in range(1, 6)])
        self.next()
        self.judge(*(f'{f[:2]}-0{n} | 선택 | x' for f in self.FOLDERS for n in (1, 2, 5)), '제외 | 그 밖 | 15-03 15-04 16-03 16-04')
        self.next()
        for f in self.FOLDERS:
            self.read_articles(f)
        path = f'{self.OTHER}/trends_data_2차_{RID}.json'
        data = pipeline.load(path)
        data[0]['요약정보'] = '등유는 리터당 1320원이다.'
        pipeline.dump(path, data)
        self.next()
        self.evidence(F)
        self.evidence(self.OTHER, usable=1)
        order = self.order(self.next()).split('## 1.')[0]
        self.assertEqual(order.count('1건뿐'), 1)
        self.assertRegex(order, r'16_test/결정표\.json \(쓸 수 있는 글이 1건뿐')
        self.assertEqual(self.decide(first, F), [])
        self.assertEqual(self.decide(json.loads(json.dumps(second).replace('15-0', '16-0')), self.OTHER), [])
        self.plans(*(plan(n, f) for f, n in picks))
        self.assertIn('rss-write', self.next())
        self.assertEqual([tuple(x) for x in self.run_().conf['추천']], picks)
        self.write_picks()
        out = self.next()
        self.assertEqual(out.count('보고서 PASS'), 2)
        self.assertIn('rss-total', out)

    def finish(self, *fixes, names=()):
        pipeline.dump(f'{self.work}/수정표.json', {'고칠것': list(fixes), '확인필요': []})
        pipeline.dump(f'{self.work}/종합글.json', {'추천이유': {n: '고른 이유' for n in names}, '추천없음': '', '겹침': [], '추정': '가격은 가설이다'})
        conf = pipeline.load(f'{self.work}/run.json')
        pipeline.dump(f'{self.work}/run.json', {**conf, '종합파일': self.TOTAL})
        return self.next()

    def recheck(self):
        return pipeline.call(pipeline.ts.check, os.path.abspath(self.TOTAL), os.getcwd(), pipeline.load_runs({f: RID for f in self.FOLDERS}))[1]

    def test_counts_and_tables_match_the_real_documents(self):
        second = few('NTwo', source='15-01', scores=(3, 3, 2, 2), prefix='N')
        second['비운카테고리']['Media'] = self.WRONG
        self.to_total(decision(), second, [(F, 'One'), (F, 'Four'), (self.OTHER, 'NTwo')])
        self.assertIn(f'- 비운 카테고리 Media: {self.WRONG}', pipeline.ts.read(f'{self.work}/{self.OTHER}/대조.md'))
        out = self.finish({'폴더': self.OTHER, '내용': '등유 값이 틀림', '근거글': '16-01', '원문': '등유는 리터당 1320원',
                           '고침': [{'전': self.WRONG, '후': self.RIGHT}]}, names=('One', 'Four', 'NTwo'))
        for want in ('(PASS', '고침 1건', '비운 카테고리: `Software`'):
            self.assertIn(want, out)
        self.assertIn(self.RIGHT, pipeline.ts.read(f'{self.OTHER}/{RID}_idea_Main_Summary.md'))
        text = pipeline.ts.read(self.TOTAL)
        self.assertIn('아이디어 5개 (근거 기사가 1건뿐이라 줄인 폴더: `16_test` 1개)', text)
        rest = text.split('## 3. 나머지')[1].split('## 4.')[0]
        self.assertEqual(rest.count('[짧은 문서]('), 2)
        self.assertIn('PASS', self.recheck())
        for old, new in (('아이디어 5개', '아이디어 8개'), (', 아이디어 5개', '')):
            pipeline.write(self.TOTAL, text.replace(old, new))
            self.assertIn('합계의 아이디어 수가 실제(5개)와 다름', self.recheck())
        pipeline.write(self.TOTAL, text)
        conf = pipeline.load(f'{self.work}/run.json')
        conf.pop('종합통과')
        pipeline.dump(f'{self.work}/run.json', conf)
        self.assertIn('=== 끝', self.next('--resume'))
        self.assertEqual(pipeline.ts.read(self.TOTAL), text)

    def test_fewer_ideas_than_recommendations(self):
        self.to_total(few('One', source='15-05'), few('NTwo', source='15-01', prefix='N'), [(F, 'One'), (self.OTHER, 'NTwo')])
        self.assertIn('(PASS', self.finish(names=('One', 'NTwo')))
        text = pipeline.ts.read(self.TOTAL)
        self.assertIn('아이디어 2개 (근거 기사가 1건뿐이라 줄인 폴더: `15_test` 1개, `16_test` 1개)', text)
        self.assertIn('### [2] NTwo', text)
        self.assertIn('PASS', self.recheck())


if __name__ == '__main__':
    unittest.main()
