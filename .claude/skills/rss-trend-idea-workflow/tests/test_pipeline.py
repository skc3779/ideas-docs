"""판단 단계, 중간 결과 검사, 진행 순서 시험. 네트워크와 모델을 쓰지 않는다.

실행: python -m unittest discover -s .claude/skills/rss-trend-idea-workflow/tests
"""
import contextlib
import copy
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import check_outputs  # noqa: E402
import pipeline  # noqa: E402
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


def decision():
    def idea(cat, name, score):
        return {
            '카테고리': cat, '이름': name, '한줄설명': f'{name} 설명', '세부카테고리': '생활', '직전관계': '신규', '문제': '문제',
            '누가언제얼마나': '매일', '지금해결법': '없음(추정)', '핵심기능': [{'기능': 'a', '설명': 'b', '차별점': 'c'}],
            'MVP': {'만들것': 'a', '만들지않을것': 'b', '기술': 'c'}, '확장': 'x', '수익모델': '월 이용료(가설)', '첫고객': 'x',
            '위험': [{'위험': 'a', '영향': 'b', '대응': 'c'}],
            '기준': {c: {'판정': '충족', '이유': 'x'} for c in check_outputs.CRITERIA} | {'수익': {'판정': '부분', '이유': 'x'}},
            '지출근거': [], '점수': score, '점수근거': {k: 'x' for k in pipeline.SCORE_LINES},
            '근거': [{'글': '15-01', '연결': 'x'}]}
    return {'테마': [{'이름': 'a', '설명': 'b', '근거': ['15-01']}], '데이터한계': '없음', '직전대비': '없음',
            '아이디어': [idea('Software', 'One', 3), idea('DataAI', 'Two', 3), idea('ITServices', 'Three', 2), idea('Media', 'Four', 3)]}


def report(i, url, title):
    grades = '\n'.join(f'- **{n}. {c}**: `{i["기준"][c]["판정"]}` — x' for n, c in enumerate(check_outputs.CRITERIA, 1))
    return (f'실행시간 : {RID}\n\n# {i["이름"]}: {i["한줄설명"]}\n\n## 9. 실현 가능성 점수: **{i["점수"]} / 5**\n\n'
            f'### 생활 유익성\n{grades}\n\n## 10. 참고 RSS FEED\n### {title}\n- **링크**: {url}\n')


class Workspace(unittest.TestCase):
    """임시 작업 공간. 모델 자리에는 정해 둔 결과를 넣는다."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(tmp.name)
        os.mkdir(F)
        pipeline.dump(f'{F}/rss-feeds.json', {'피드': 'https://a.com/rss'})
        _, out = quiet(pipeline.main, ['start', F])
        self.work = out.split('작업 폴더: ')[1].splitlines()[0]

    def next(self, *extra):
        return quiet(pipeline.main, ['next', '-w', self.work, *extra])[1]

    def put_list(self, count=4):
        path = f'{F}/trends_data_1차_2027-01-02_095900.json'
        pipeline.dump(path, [item(n) for n in range(1, count + 1)])
        pipeline.write(f'{self.work}/{F}/1차.txt', path)
        return path

    def judge(self, rows):
        pipeline.write(f'{self.work}/판단.txt', '\n'.join(' | '.join(r) for r in rows))

    def to_decision(self):
        path = self.put_list()
        self.next()
        self.judge([('15-01', '선택', 'a'), ('15-02', '선택', 'b'), ('15-03', '보류', 'c'), ('15-04', '제외', '인사 소식')])
        self.assertIn('step2.py', self.next())
        data = pipeline.load(path)
        for it, state in zip(data, ('성공', '실패', '보류', '제외')):
            it['수집상태'], it['요약정보'] = state, f'{state} 내용'
        pipeline.dump(f'{F}/trends_data_2차_{RID}.json', data)
        pipeline.write(f'{self.work}/{F}/2차.txt', f'{F}/trends_data_2차_{RID}.json')
        self.assertIn('rss-analyze', self.next())
        self.evidence(글성격='보도')
        self.assertIn('rss-idea', self.next())

    def evidence(self, **extra):
        pipeline.dump(f'{self.work}/{F}/근거표.json', [{
            '글ID': '15-01', '본문확인': '일치', '실제불편': 'x', '크기': 'x', '지출신호': '없음', '기존해결법': '없음',
            '쓸수있음': True, '이유': 'x', **extra}])

    def decide(self, d):
        pipeline.dump(f'{self.work}/{F}/결정표.json', d)
        return pipeline.check_decision(pipeline.Run(self.work), F)

    def write_reports(self, d):
        rows = []
        for i in d['아이디어']:
            pipeline.write(f'{F}/{RID}_idea_{i["카테고리"]}_{i["이름"]}.md', report(i, 'https://a.com/news/1', item(1)['title']))
            rows.append(f'| {i["이름"]} | x | **{i["점수"]} / 5** | x | [a](https://a.com/news/1) |')
        line = check_outputs.count_line(pipeline.load(f'{F}/trends_data_2차_{RID}.json'))
        pipeline.write(f'{F}/{RID}_idea_Main_Summary.md', f'실행시간 : {RID}\n\n- {line}\n\n' + '\n'.join(rows))


class Flow(Workspace):
    def test_whole_run_and_material_has_only_read_articles(self):
        self.to_decision()
        material = pipeline.ts.read(f'{self.work}/{F}/자료.md')
        self.assertIn('https://a.com/news/1', material)
        for n in (2, 3, 4):
            self.assertNotIn(f'https://a.com/news/{n}', material)
        self.assertIn('목록 4건 / 선택 2건 / 보류에서 더 연 글 0건 / 본문 성공 1건 / 실패 1건 / 제외 1건 / 보류 1건', material)
        d = decision()
        self.assertEqual(self.decide(d), [])
        self.assertIn('rss-write', self.next())
        self.write_reports(d)
        out = self.next()
        self.assertIn('보고서 PASS', out)
        self.assertIn('=== 끝', out)

    def test_missing_verdict_is_retried_once_then_folder_stops(self):
        self.put_list()
        self.next()
        self.judge([('15-01', '선택', 'a')])
        out = self.next()
        self.assertIn('재시도', out)
        self.assertIn('15-02', out)
        self.assertIn('중단', self.next())

    def test_resume_counts_tries_again(self):
        self.next()
        self.next()
        self.assertIn('rss-collect', self.next('--resume'))

    def test_too_many_chosen_fails(self):
        self.put_list(pipeline.SELECT_MAX + 1)
        self.next()
        self.judge([(f'15-{n:02d}', '선택', 'x') for n in range(1, pipeline.SELECT_MAX + 2)])
        self.assertIn('상한', self.next())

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
        self.assertNotIn('15-01 |', pipeline.ts.read(f'{self.work}/목록.md'))

    def test_hard_to_read_site_is_marked(self):
        old = [item(n, 수집상태='실패') for n in (90, 91, 92)] + [item(93, 수집상태='제외')]
        pipeline.dump(f'{F}/trends_data_2차_2027-01-01_100000.json', old)
        self.put_list()
        self.next()
        self.assertIn('[최근 본문 0/3건만 읽힌 사이트]', pipeline.ts.read(f'{self.work}/목록.md'))

    def test_score_caps_and_profit_rule(self):
        self.to_decision()
        d = decision()
        d['아이디어'][0]['점수'] = 4
        self.assertIn('상한은 3점', ' '.join(self.decide(d)))
        d['아이디어'][0]['기준']['수익']['판정'] = '충족'
        self.assertIn('지출근거', ' '.join(self.decide(d)))
        d['아이디어'][0]['지출근거'] = ['15-01']
        self.evidence(글성격='자사발표·홍보', 지출신호='회사 발표: 2,400만 명 이용')
        self.assertIn('자사 발표', ' '.join(self.decide(d)))
        self.evidence(글성격='보도', 지출신호='월 5만 원을 냄')
        self.assertEqual(self.decide(d), [])

    def test_odd_shape_is_reported_not_raised(self):
        self.to_decision()
        d = decision()
        d['아이디어'][0]['기준'] = '모두 충족'
        self.assertIn('모양이 예시와 다름', ' '.join(self.decide(d)))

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

    def test_changed_report_fails(self):
        self.to_decision()
        d = decision()
        self.decide(d)
        path = f'{F}/{RID}_idea_Software_One.md'
        for old, new, want in [('**3 / 5**', '**4 / 5**', '점수가 결정표'), ('`부분`', '`충족`', '수익'),
                               ('One 설명', '다른 설명', '제목이 결정표'),
                               ('https://a.com/news/1\n', 'https://a.com/news/1\nhttps://a.com/news/4\n', '제외·보류')]:
            self.write_reports(d)
            text = pipeline.ts.read(path)
            self.assertIn(old, text)
            pipeline.write(path, text.replace(old, new))
            errs, _ = pipeline.check_report(pipeline.Run(self.work), F)
            self.assertIn(want, ' '.join(errs))

    def test_wrong_counts_fail(self):
        self.to_decision()
        d = decision()
        self.decide(d)
        self.write_reports(copy.deepcopy(d))
        path = f'{F}/{RID}_idea_Main_Summary.md'
        pipeline.write(path, pipeline.ts.read(path).replace('목록 4건', '목록 2건'))
        self.assertIn('수집 건수', ' '.join(pipeline.check_report(pipeline.Run(self.work), F)[0]))

    def test_three_at_a_time_and_failed_folder_does_not_block_others(self):
        names = [f'{n}_x' for n in range(20, 25)]
        for f in names:
            os.mkdir(f)
            pipeline.dump(f'{f}/rss-feeds.json', {'피드': 'https://a.com/rss'})
        _, out = quiet(pipeline.main, ['start', *names, '없는폴더'])
        self.assertIn('[WARN] 없는폴더', out)
        self.work = out.split('작업 폴더: ')[1].splitlines()[0]
        self.assertEqual(self.next().count('=== 부를 에이전트'), pipeline.MAX_PARALLEL)

        def collected(f, n):
            path = f'{f}/trends_data_1차_2027-01-02_095900.json'
            pipeline.dump(path, [item(n)])
            pipeline.write(f'{self.work}/{f}/1차.txt', path)
        for n, f in enumerate(names[1:3]):      # 첫 폴더는 실패
            collected(f, n)
        out = self.next()
        self.assertEqual(out.count('=== 부를 에이전트'), 3)
        self.assertIn('20_x, 재시도', out)
        for n, f in enumerate(names[3:], 3):
            collected(f, n)
        out = self.next()
        self.assertIn('20_x: 수집 단계를 두 번 실패함', out)
        out += self.next()
        self.assertIn('rss-judge', out)
        self.assertIn('판단할 글 1건', out)


class Corrections(Workspace):
    """종합 단계가 찾은 오류를 폴더 보고서에 반영한다."""
    SOURCE = '수도권에 5㎜ 안팎의 비나 1~7㎝의 눈이 내린다. 경기도는 비상 1단계를 가동했다.'
    WRONG, RIGHT = '수도권에 1~7㎝의 눈이나 비가 온다', '수도권에 5㎜ 안팎의 비나 1~7㎝의 눈이 온다'

    def setUp(self):
        super().setUp()
        conf = pipeline.load(f'{self.work}/run.json')
        pipeline.dump(f'{self.work}/run.json', {**conf, 'all': True})
        self.to_decision()
        data = pipeline.load(f'{F}/trends_data_2차_{RID}.json')
        data[0]['요약정보'] = self.SOURCE
        pipeline.dump(f'{F}/trends_data_2차_{RID}.json', data)
        quiet(pipeline.make_material, pipeline.Run(self.work), F)
        d = decision()
        d['아이디어'][0]['문제'] = self.WRONG + '.'
        self.decide(d)
        self.write_reports(d)
        self.one, self.main = f'{F}/{RID}_idea_Software_One.md', f'{F}/{RID}_idea_Main_Summary.md'
        self.add(self.one, f'- **문제 정의**: {self.WRONG}.\r\n- 비상 1단계를 가동했다.')
        self.add(self.one, '- **수요 신호**: 강함')
        self.add(self.main, f'- {self.WRONG}. {self.WRONG}.')
        self.old = f'{F}/2027-01-01_100000_idea_Software_Old.md'
        pipeline.write(self.old, self.WRONG)
        self.before = self.reports()

    def add(self, path, text):
        pipeline.fix.write_raw(path, pipeline.fix.read_raw(path) + '\n' + text + '\n')

    def reports(self):
        return {n: pipeline.fix.read_raw(f'{F}/{n}') for n in sorted(os.listdir(F)) if n.endswith('.md')}

    def fix(self, *edits, **extra):
        return {'폴더': F, '내용': 'One: 눈과 비의 양을 합침', '근거글': '15-01', '원문': '5㎜ 안팎의 비나 1~7㎝의 눈',
                '고침': [{'전': a, '후': b} for a, b in edits or [(self.WRONG, self.RIGHT)]], **extra}

    def total(self, *fixes, asks=(), scores=(3, 3, 2, 3), plan=True):
        """종합 담당 대신 종합 파일과 수정표를 쓴다."""
        conf = pipeline.load(f'{self.work}/run.json')
        path = conf['종합파일'] = '99_idea-total-summary/2027-01-02_110000_idea_Total_Summary.md'     # RUN_ID보다 늦은 시각
        pipeline.dump(f'{self.work}/run.json', conf)
        ideas = decision()['아이디어']
        n = pipeline.load(f'{F}/trends_data_2차_{RID}.json')
        rows = [f'| {i["이름"]} | {i["한줄설명"]} | `{F}` | {i["카테고리"]} | **{s} / 5** | '
                f'[상세 보고서](../{F}/{RID}_idea_{i["카테고리"]}_{i["이름"]}.md) | [a](https://a.com/news/1) |'
                for i, s in zip(ideas, scores)]
        pipeline.write(path, '\n'.join([
            f'실행시간 : {os.path.basename(path)[:17]}', '', '## 1. 실행 개요', '',
            '| 폴더 | RUN_ID | 수집 | 선택 | 요약 성공 | 제외 | 검증 결과 | Main Summary |', '|---|---|---|---|---|---|---|---|',
            f'| `{F}` | `{RID}` | {len(n)} | 2 | 1 | 1 | PASS (WARN 0) | [Main Summary](../{F}/{RID}_idea_Main_Summary.md) |', '',
            '## 2. 먼저 볼 만한 아이디어', '', '추천 없음. 뛰어난 것이 없다.', '', '## 3. 나머지 아이디어', '',
            '| 아이디어 | 한 줄 설명 | 폴더 | 카테고리 | 점수 | 상세 보고서 | 대표 근거 기사 |', '|---|---|---|---|---|---|---|', *rows, '',
            '## 4. 폴더끼리 겹치는 아이디어와 불편', '- 없음', '', '## 5. 참고할 점', '- **데이터 한계**: 없음', '',
            '### 바로잡은 내용', '', '{비움}', '', '### 확인 필요', '', '{비움}', '']))
        if plan:
            pipeline.dump(f'{self.work}/수정표.json', {'고칠것': list(fixes), '확인필요': list(asks)})
        return path

    def test_fixes_every_place_of_this_run_only(self):
        self.assertIn('수정표.json', self.next())
        path = self.total(self.fix())
        out = self.next()
        self.assertIn('=== 끝', out)
        self.assertIn('바로잡은 오류 1건', out)
        after = self.reports()
        for name, text in self.before.items():      # 맞는 문장과 줄바꿈 방식, 지난 보고서는 그대로다
            want = text if name == os.path.basename(self.old) else text.replace(self.WRONG, self.RIGHT)
            self.assertEqual(after[name], want)
        self.assertIn(self.RIGHT, pipeline.ts.read(f'{self.work}/{F}/결정표.json'))
        log = pipeline.ts.read(path).split('### 바로잡은 내용')[1]
        for want in (self.WRONG, self.RIGHT, 'Software_One.md` 1곳', 'Main_Summary.md` 2곳', '(https://a.com/news/1)', '### 확인 필요\n\n- 없음'):
            self.assertIn(want, log)
        self.assertNotIn('비움', log)

    def test_resume_does_not_apply_twice(self):
        # 고친 말 안에 틀린 말이 들어 있으면 두 번 적용할 때 글이 망가진다
        self.add(self.main, '- 다른 도는 비상 1단계를 가동했다.')
        self.before = self.reports()
        self.next()
        path = self.total(self.fix(('다른 도는 비상 1단계를', '경기도는 비상 1단계를'), (self.WRONG, self.WRONG + '. ' + self.RIGHT)))
        self.next()
        once, log = self.reports(), pipeline.ts.read(path)
        self.assertEqual(once[os.path.basename(self.one)].count(self.WRONG), 1)
        conf = pipeline.load(f'{self.work}/run.json')
        conf.pop('종합통과')        # 통과를 적기 전에 끊긴 경우
        pipeline.dump(f'{self.work}/run.json', conf)
        pipeline.write(self.one, self.before[os.path.basename(self.one)])      # 일부만 고치고 끊긴 경우
        self.next('--resume')
        self.assertEqual(self.reports(), once)
        self.assertEqual(pipeline.ts.read(path), log)
        self.next('--resume')
        self.assertEqual(self.reports(), once)

    def test_unconfirmed_fix_is_refused_and_logged(self):
        bad = [self.fix(원문='눈 9㎝가 내린다'), self.fix(근거글='15-02'), self.fix((self.WRONG, '수도권에 9㎝의 눈이 온다')),
               self.fix(('비상 1단계를 가동했다', '비상 단계를 가동했다')), self.fix(('비가 온다', '눈이 온다')),
               self.fix(('보고서에 없는 문장이다', '바꾼 문장이다')), self.fix((self.WRONG, '[a](https://a.com/news/4) 수도권'))]
        bad.append({**self.fix(), '폴더': '11_other'})
        self.next()
        self.total(*bad, asks=[{'폴더': F, '문장': '겨울에 몇 차례다', '이유': '근거 글(15-01)에 없음'}])
        out = self.next()
        self.assertIn('재시도', out)
        self.assertEqual(self.reports(), self.before)
        path = self.total(*bad, asks=[{'폴더': F, '문장': '겨울에 몇 차례다', '이유': '근거 글(15-01)에 없음'}])
        self.assertIn('고치지 못한 오류 8건, 확인 필요 1건', self.next())
        self.assertEqual(self.reports(), self.before)
        log = pipeline.ts.read(path).split('### 바로잡은 내용')[1]
        self.assertIn('"겨울에 몇 차례다" — 근거 글에 없음', log)
        self.assertEqual(log.count('고치지 못해'), 8)

    def test_fix_that_breaks_check_is_rolled_back_alone(self):
        self.next()
        broken = self.fix((f'# One: One 설명\n\n## 9. 실현 가능성 점수: **3 / 5**', '# One: One 설명'))
        for _ in range(2):
            self.total(self.fix(), broken)
            out = self.next()
        self.assertIn('바로잡은 오류 1건, 고치지 못한 오류 1건', out)
        text = pipeline.fix.read_raw(self.one)
        self.assertIn(self.RIGHT, text)
        self.assertIn('**3 / 5**', text)

    def test_score_changes_in_all_places(self):
        change = {'아이디어': 'One', '점수': 2, '기준': {'수익': {'판정': '미충족', '이유': '낼 사람이 없다'}}, '점수근거': {'수요 신호': '약함'}}
        self.next()
        path = self.total(self.fix(점수변경=change), scores=(2, 3, 2, 3))
        self.assertIn('=== 끝', self.next())
        text = pipeline.ts.read(self.one)
        for want in ('점수: **2 / 5**', '- **3. 수익**: `미충족` — 낼 사람이 없다', '- **수요 신호**: 약함'):
            self.assertIn(want, text)
        self.assertIn('| One | x | **2 / 5**', pipeline.ts.read(self.main))
        self.assertIn('| Two | x | **3 / 5**', pipeline.ts.read(self.main))
        self.assertIn('점수: One 3점 → 2점', pipeline.ts.read(path))

    def test_score_cannot_rise_or_break_cap(self):
        self.next()
        up = self.fix(점수변경={'아이디어': 'One', '점수': 4})
        over = self.fix(점수변경={'아이디어': 'One', '점수': 3, '기준': {'수익': {'판정': '미충족', '이유': 'x'}}})
        for c, want in ((up, '올릴 수는 없음'), (over, '상한은 2점')):
            self.total(c)
            self.assertIn(want, self.next('--resume'))
            self.assertEqual(self.reports(), self.before)

    def test_total_failing_twice_restores_reports(self):
        self.next()
        for _ in range(2):
            path = self.total(self.fix(), scores=(1, 3, 2, 3))
            out = self.next()
        self.assertIn('고치기 전으로 되돌린다', out)
        self.assertEqual(self.reports(), self.before)
        self.assertNotIn(self.RIGHT, pipeline.ts.read(f'{self.work}/{F}/결정표.json'))
        self.assertIn('되돌림', pipeline.ts.read(path))

    def test_missing_or_odd_plan_is_asked_again_then_noted(self):
        self.next()
        self.total(plan=False)
        self.assertIn('수정표.json이 없음', self.next())
        pipeline.write(f'{self.work}/수정표.json', '{"고칠것": ["x"], "확인필요": []}')
        path = self.total(plan=False)
        self.assertIn('=== 끝', self.next())
        self.assertIn('아무것도 고치지 않았다', pipeline.ts.read(path))

    def test_nothing_to_fix(self):
        self.next()
        path = self.total()
        self.assertIn('바로잡은 오류 0건', self.next())
        self.assertEqual(self.reports(), self.before)
        self.assertIn('### 바로잡은 내용\n\n- 없음\n\n### 확인 필요\n\n- 없음', pipeline.ts.read(path))


if __name__ == '__main__':
    unittest.main()
