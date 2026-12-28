"""Synthetic notices only. Exercise the two passes, grouped publication and worker boundary."""
import re
from unittest.mock import Mock

import pytest

from src.services.sanction_inspections import numbered_analysis
from src.services.sanction_inspections.client import InspectionClient, Settings
from src.services.sanction_inspections.duty_master import parse_master
from src.services.sanction_inspections.engine import analyze
from src.services.sanction_inspections.master_engine import analyze_master
from src.services.sanction_inspections.models import InspectionError, Page, TokenLimit, OrganizationMatches
from src.services.sanction_inspections.notice_sections import numbered_items
from src.services.sanction_inspections.worker import run_once
from tests.unit.test_duty_master_inspections import Client, match, payload
from tests.unit.test_organization_inspections import organization_unit, responses


def notice(first=12, second=42):
    header = f'경영유의사항 {first}건, 개선사항 {second}건\n4. 조치대상사실\n가. 경영유의사항'
    lines = [header]
    for i in range(1, first + 1):
        lines.append(f'({i}) 분리된 사례\n① 공통 제목의 거래 조사 기록 점검 {i}번\n② 후속조치 확인')
    lines.append('나. 개선사항')
    for i in range(1, second + 1):
        lines.append(f'({i}) 같은 제목\n점검 기록 누락 사유의 확인 및 절차 개선 {i}번')
    return [Page(number=1, text='\n'.join(lines[:3])),
            Page(number=2, text='위 두 번째 사례의 다음 쪽 내용입니다.\n' + '\n'.join(lines[3:]))]


class NumberedClient(Client):
    def __init__(self, edit=lambda *args: None):
        super().__init__()
        self.edit = edit

    def generate(self, instruction, data, schema):
        self.calls.append((instruction, data))
        if 'items' in data:
            result = {'findings': [
                {'id': d['id'], 'title': '승인 절차 점검', 'summary': '거래 승인 기록 관리 소홀. 보관 강화 요구.',
                 'evidence_ref': d['excerpts'][0]['ref']} for d in reversed(data['items'])]}
        else:
            template = responses()[1]['matches'][0] if schema == OrganizationMatches else match()
            result = {'matches': [dict(template, finding_id=d['id']) for d in reversed(data['findings'])],
                      'unmatched_finding_ids': []}
        self.edit(len(self.calls), data, result)
        return schema.model_validate(result)


def run(pages, client):
    return analyze_master(pages, parse_master(payload()), client, versions={'m': 1})


def test_numbered_notice_54_preserves_ordinal_evidence_and_check_in_one_draft():
    pages, client = notice(), NumberedClient()
    result = run(pages, client)
    assert result['status'] == 'needs_review' and result['unmatched_finding_ids'] == []
    assert result['prompt_version'].endswith('-numbered-v1')
    assert [f['id'] for f in result['findings']] == [f'F{i}' for i in range(1, 31)]
    expected = [f'경영유의사항 {n}' for n in range(1, 13)] + [f'개선사항 {n}' for n in range(1, 43)]
    actual = []
    for f in result['findings']:
        labels = re.findall(r'\[(.*?) · ', f['summary'])
        actual.extend(labels)
        assert len(f['evidence']) == len(labels)
        for label, e in zip(labels, f['evidence']):
            assert e['quote'].startswith(f"({label.split()[-1]})")
            assert e['quote'] in pages[e['page'] - 1].text
        rows = [m for m in result['matches'] if m['finding_id'] == f['id']]
        assert len(rows) == 1 and rows[0]['duty_ids'] == ['HQ-001']
        assert [c['question'].split(']')[0][1:] for c in rows[0]['checks']] == labels
    assert actual == expected
    assert '경영유의사항 2 · 1~2쪽' in str(result['findings'])
    assert len(client.calls) == 14
    assert [len(data['items']) for _, data in client.calls[::2]] == [8]*6 + [6]
    assert [item['label'] for _, data in client.calls[::2] for item in data['items']] == expected
    assert all('합성통제부' not in str(data) for _, data in client.calls[::2])
    assert all('candidates' in data for _, data in client.calls[1::2])
    assert '위 두 번째 사례' in str(client.calls[0][1])
    assert result == run(pages, NumberedClient())


def test_threshold_and_organization_fallback():
    assert not numbered_items(notice(12, 18))
    draft = analyze(notice(12, 19), [organization_unit()], NumberedClient(), organization=True)
    assert draft['analysis_basis'] == 'organization'
    assert sum(len(m['checks']) for m in draft['matches']) == 31
    assert all(m['department_ref'] == 'org:6' for m in draft['matches'])


@pytest.mark.parametrize('before,after', [
    ('(42)', '(41)'), ('(35)', ''), ('(30)', '(31)'), ('나. 개선사항', ''),
    ('12건, 개선사항 42건', '13건, 개선사항 41건'), ('42건', '43건'),
    ('(42)', '마지막 번호 인식 불가'), ('(1)', '1번째'),
])
def test_reject_unverifiable_source_before_model_call(before, after):
    client = NumberedClient()
    pages = [Page(number=p.number, text=p.text.replace(before, after)) for p in notice()]
    with pytest.raises(InspectionError, match='numbered_source_review'):
        run(pages, client)
    assert client.calls == []


@pytest.mark.parametrize('mark', ['({})', '{}.', '{})', '（{}）'])
def test_count_from_body_alone_and_nonconsecutive_heading(mark):
    text = '\n'.join(f'{mark.format(n)} 여신 한도 설정에 대한 점검 강화' for n in range(1, 32))
    assert len(numbered_items([Page(number=1, text=text)])) == 31
    with pytest.raises(InspectionError, match='numbered_source_review'):
        numbered_items([Page(number=1, text=text.replace(mark.format(27), mark.format(29)))])


@pytest.mark.parametrize('second', [20, 42])
def test_separate_styles_per_section_without_cover_counts(second):
    text = '4. 조치대상사실\n가. 경영유의사항\n'
    text += '\n'.join(f'{n}. 통제 업무 운영 사례' for n in range(1, 13))
    text += '\n나. 개선사항\n'
    text += '\n'.join(f'({n}) 대상 업무 개선 필요' for n in range(1, second+1))
    source = numbered_items([Page(number=1, text=text)])
    assert len(source) == 12 + second and source[12].label == '개선사항 1'
    with pytest.raises(InspectionError, match='numbered_source_review'):
        numbered_items([Page(number=1, text=text + '\n다. 지적사항\n번호 추출 불가')])


def test_cover_numbers_are_not_findings_and_numeric_titles_are_not_dates():
    text = '1. 회사명 OO\n2. 조치내역 개선사항 31건\n3. 조치사항\n가. 개선사항\n'
    text += '\n'.join(f'{i}. 절차 개선 필요' for i in range(1, 31)) + '\n31. 2차 승인절차 점검'
    items = numbered_items([Page(number=1, text=text)])
    assert len(items) == 31 and items[-1].label == '개선사항 31'
    assert not numbered_items([Page(number=1, text='4. 조치대상사실\n가. 거래가 총 302건 발견되었다.')])
    assert not numbered_items([Page(number=1, text='(1) 자료\n(2) 자료\n(3) 점검 12.\n31.까지 조사')])
    text = '가. 개선사항\n' + '\n'.join(f'{i}. 절차 개선 필요' for i in range(1, 32))
    text += '\n32. 조치사항 이행 점검 소홀'
    assert numbered_items([Page(number=1, text=text)])[-1].label == '개선사항 32'


@pytest.mark.parametrize('header', ['경영유의사항 총 12건, 개선사항 총 42건',
                                    '경영유의사항 및 개선사항 총 54건', '지적사항 총 54건'])
def test_header_totals_cannot_hide_a_missing_last_item(header):
    for second in (42, 41):
        pages = notice(12, second)
        pages[0] = Page(number=1, text=header + '\n' + pages[0].text.split('\n', 1)[1])
        if second == 42:
            assert len(numbered_items(pages)) == 54
        else:
            with pytest.raises(InspectionError, match='numbered_source_review'):
                numbered_items(pages)


def test_prefixes_cannot_hide_private_text_split_between_work_and_question():
    def edit(n, _, result):
        if n == 14:
            row = result['matches'][0]
            row['related_work'] = '고객확인 재검증 및 거래목적'
            row['checks'][0]['question'] = '자금출처 확인기준을 점검한다.'
    with pytest.raises(InspectionError, match='private_quote_review_required'):
        run(notice(), NumberedClient(edit))


def test_same_department_with_distinct_duties_keeps_exact_per_question_attribution():
    data = payload()
    data['duties'][1].update(department=data['departments'][0], basis='explicit')
    data['departments'] = data['departments'][:1]

    def alternate(n, _, result):
        for row in result.get('matches', []):
            if int(row['finding_id'][1:]) % 2 == 0:
                row['duty_ids'] = ['HQ-002']
    result = analyze_master(notice(), parse_master(data), NumberedClient(alternate), versions={'m': 1})
    labels = set()
    for row in result['matches']:
        for check in row['checks']:
            label = check['question'].split(']')[0][1:]
            labels.add(label)
            even = int(label.split()[-1]) % 2 == 0
            assert row['duty_ids'] == (['HQ-002'] if even else ['HQ-001'])
            assert row['duty_basis'] == ('explicit' if even else 'inferred')
    assert len(labels) == 54


@pytest.mark.parametrize('mode,reason', [
    ('missing', 'numbered_coverage_failed'), ('duplicate', 'numbered_coverage_failed'),
    ('cross', 'invalid_public_evidence'), ('unmatched', 'finding_coverage_failed'),
    ('bad_duty', 'invalid_duty_reference'), ('impossible', 'numbered_report_limit')])
def test_no_partial_or_silently_shortened_group(mode, reason):
    def edit(n, data, result):
        if n == 5:
            if mode == 'missing':
                result['findings'].pop()
            if mode == 'duplicate':
                result['findings'][0] = result['findings'][1]
            if mode == 'cross':
                result['findings'][0]['evidence_ref'] = data['items'][0]['excerpts'][0]['ref']
        if n == 6:
            if mode == 'unmatched':
                result['unmatched_finding_ids'].append(result['matches'].pop()['finding_id'])
            if mode == 'bad_duty':
                result['matches'][0]['duty_ids'] = ['HQ-999']
        if mode == 'impossible':
            for row in result.get('matches', []):
                row['related_work'] = '가' * 100
    with pytest.raises(InspectionError, match=reason):
        run(notice(), NumberedClient(edit))


@pytest.mark.parametrize('cutoff', [1, 4])
def test_split_only_interrupted_stage(cutoff):
    def edit(n, *_):
        if n == cutoff:
            raise TokenLimit()
    client = NumberedClient(edit)
    result = run(notice(), client)
    assert len(client.calls) == 16
    assert result == run(notice(), NumberedClient())
    key = 'items' if cutoff == 1 else 'findings'
    requests = [d[key] for _, d in client.calls[cutoff-1:cutoff+2]]
    assert requests[0] == requests[1] + requests[2]


@pytest.mark.parametrize('raw,protocol,can_split', [
    ({'choices': [{'finish_reason': 'length'}]}, 'chat_completions', True),
    ({'choices': [{'finish_reason': 'content_filter'}]}, 'chat_completions', False),
    ({'status': 'incomplete', 'incomplete_details': {'reason': 'max_output_tokens'}}, 'responses', True),
    ({'status': 'incomplete', 'incomplete_details': {'reason': 'content_filter'}}, 'responses', False),
    ({'status': 'failed'}, 'responses', False)])
def test_only_explicit_output_cutoff_is_split(raw, protocol, can_split):
    api = InspectionClient(Settings(True, True, 'test', 'fixture', protocol=protocol), lambda *_: raw)
    with pytest.raises(InspectionError, match='incomplete_response') as exc:
        api.generate('test', {}, numbered_analysis.Summaries)
    assert isinstance(exc.value, TokenLimit) == can_split


def test_responses_refusal_takes_precedence_over_length():
    raw = {'status': 'incomplete', 'incomplete_details': {'reason': 'max_output_tokens'},
           'output': [{'type': 'message', 'content': [{'type': 'refusal'}]}]}
    api = InspectionClient(Settings(True, True, 'test', 'fixture'), lambda *_: raw)
    with pytest.raises(InspectionError, match='refused'):
        api.generate('test', {}, numbered_analysis.Summaries)


def test_single_cutoff_and_deadline_terminate(monkeypatch):
    def truncate(*_):
        raise TokenLimit()
    client = NumberedClient(truncate)
    with pytest.raises(TokenLimit):
        run(notice(), client)
    assert len(client.calls) == 4
    monkeypatch.setattr(numbered_analysis, 'time', Mock(monotonic=Mock(side_effect=[0, 1, 700])))
    client = NumberedClient()
    with pytest.raises(InspectionError, match='numbered_analysis_limit'):
        run(notice(), client)
    assert len(client.calls) == 1


@pytest.mark.parametrize('failed', [False, True])
def test_one_worker_finish_and_no_publication_input_on_failure(monkeypatch, failed):
    db = Mock()
    q = db.table.return_value
    for method in ('select', 'eq', 'single'):
        getattr(q, method).return_value = q
    q.execute.return_value.data = {'agency': 'FSS_MGMT_NOTICE', 'category': 'sanction_notice',
                                   'analysis_result': {'pdf_url': 'https://www.fss.or.kr/a'}}
    job = {'id': 'job', 'article_id': 'article', 'lease_token': 'lease', 'versions': {'m': 1}}
    db.rpc.return_value.execute.return_value.data = job
    monkeypatch.setattr('src.services.sanction_inspections.worker.load_master', lambda *_: parse_master(payload()))

    def edit(n, *_):
        if failed and n == 13:
            raise InspectionError('rate_limited')
    client = NumberedClient(edit)
    parsed = {'pages': [p.model_dump() for p in notice()]}
    assert run_once(db, client, downloader=lambda _: b'%PDF', parser=lambda *a, **k: parsed)
    assert [c.args[0] for c in db.rpc.call_args_list] == ['inspection_claim', 'inspection_finish']
    saved = db.rpc.call_args.args[1]
    if failed:
        assert saved['p_result'] is None and saved['p_error'] == 'rate_limited'
        assert len(client.calls) == 13
    else:
        assert saved['p_error'] is None
        assert len(saved['p_result']['findings']) == 30
        assert saved['p_result']['document_versions'] == job['versions']
