from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from src.services.sanction_inspections.batch import config, run_batch


def test_batch_is_bounded_and_continues_after_publication_transport_failure():
    db, client = Mock(), Mock()
    query = db.table.return_value
    for method in ('select', 'eq', 'order', 'limit'):
        getattr(query, method).return_value = query
    query.execute.return_value = SimpleNamespace(data=[{'id':'one'}, {'id':'two'}])
    worker = Mock(return_value=True)
    publisher = Mock(side_effect=[RuntimeError('PRIVATE_CANARY'), 'published'])
    counts=run_batch(db,client,2,'2026-09-17T00:00:00Z','https://example.test/api','token',worker,publisher)
    assert worker.call_count == 2
    assert counts['published'] == 1 and counts['publication_errors'] == 1
    assert 'PRIVATE_CANARY' not in str(counts)
    assert db.rpc.call_args.args[0] == 'inspection_auto_enqueue'


def test_long_first_job_publishes_before_another_claim(monkeypatch):
    db, client = Mock(), Mock()
    q = db.table.return_value
    for method in ('select', 'eq', 'order', 'limit'):
        getattr(q, method).return_value = q
    q.execute.return_value.data = [{'id': 'one'}]
    monkeypatch.setattr('src.services.sanction_inspections.batch.time',
                        Mock(monotonic=Mock(side_effect=[0, 1, 400])))
    worker = Mock(return_value=True)
    publisher = Mock(return_value='published')
    counts = run_batch(db, client, 3, 'since', 'endpoint', 'token', worker, publisher)
    worker.assert_called_once_with(db, client)
    publisher.assert_called_once_with('endpoint', 'token', 'one')
    assert counts['processed'] == counts['published'] == 1


def test_disabled_batch_rejects_before_database_access(monkeypatch):
    monkeypatch.delenv('SANCTION_AUTOMATION_ENABLED',raising=False)
    with pytest.raises(ValueError,match='disabled'): config()


@pytest.mark.parametrize('site',['http://example.test','https://user:password@example.test','https://example.test/other'])
def test_endpoint_must_be_https_origin(monkeypatch,site):
    monkeypatch.setenv('SANCTION_AUTOMATION_ENABLED','true')
    monkeypatch.setenv('SANCTION_AUTOMATION_SINCE','2026-09-17T00:00:00Z')
    monkeypatch.setenv('SANCTION_WEB_URL',site)
    monkeypatch.setenv('SANCTION_AUTOMATION_TOKEN','x'*32)
    with pytest.raises(ValueError,match='invalid_endpoint'): config()


def configure(monkeypatch, token):
    monkeypatch.setenv('SANCTION_AUTOMATION_ENABLED','true')
    monkeypatch.setenv('SANCTION_AUTOMATION_SINCE','2026-09-17T00:00:00Z')
    monkeypatch.setenv('SANCTION_WEB_URL','https://example.test')
    monkeypatch.setenv('SANCTION_AUTOMATION_TOKEN',token)


def test_token_boundary_whitespace_is_trimmed_before_header_construction(monkeypatch):
    from requests.utils import check_header_validity
    token='fixture-token-'.replace('-','_')*4
    configure(monkeypatch,' \r\n'+token+'\r\n\t')
    result=config()
    assert result[3]==token
    check_header_validity(('Authorization','Bearer '+result[3]))


@pytest.mark.parametrize('token', ['x'*16+'\n'+'y'*16, 'x'*16+' '+'y'*16, '한'*32, 'x'*31, ' '*40])
def test_invalid_token_is_rejected_without_disclosing_it(monkeypatch,token):
    configure(monkeypatch,token)
    with pytest.raises(ValueError,match='^invalid_automation_token$'):
        config()
