import copy
import uuid
import pytest
from ops.regmail.delivery import c, compatible, package
from test_delivery import seeded, supplier, proof


def published(values):
    value=values[1]
    value['publication']=dict(inspection_id=str(uuid.uuid4()),article_id=value['article']['id'],status='published',
        published_at='2026-12-08T00:00:00Z',publication_source='manual',report={'items':[
        dict(finding_id='F1',title='공개 제재 분석',summary='공개 결과',departments=['준법'],related_work='내부 통제',
            source_pages=[1],checks=[dict(question='점검했습니까?',evidence_to_request='점검 기록')])]})
    values[1]=c.envelope(value)


def deliver(manager,values):
    packets=manager.prepare(supplier(values))['run']['packets']
    assert len(packets)==1
    p=packets[0];manager.begin_send(p['package_id'])
    manager.confirm(p['package_id'],proof(p['subject'],p['attachments']))
    return p


def test_explicit_withdrawal_is_blocked_until_bank_upgrade_and_then_delivered(seeded,monkeypatch):
    monkeypatch.delenv('REGMAIL_BANK_WITHDRAWALS',raising=False)
    manager,values,_=seeded;published(values);deliver(manager,values)
    before=manager.path.read_bytes();old_hash=c.digest(values[1])
    values[1]['publication'].update(status='withdrawn',report=None)
    with pytest.raises(Exception) as err:manager.prepare(supplier(values))
    assert err.value.code=='withdrawal_requires_bank_upgrade'
    assert manager.path.read_bytes()==before and manager.load()['pending'] is None
    monkeypatch.setenv('REGMAIL_BANK_WITHDRAWALS','true')
    state=manager.load();packet=deliver(manager,values)
    m,records,_=package(packet['attachments'][0]['path'],state['delivered'])
    assert len(records)==1 and m['records'][0]['base']==old_hash
    assert records[0]['publication']['status']=='withdrawn' and records[0]['publication']['report'] is None
    assert manager.prepare(supplier(values))['status']=='no_changes'
    values[1]['article']['title']='철회 후 제목 수정';deliver(manager,values)
    assert manager.load()['guards'][values[1]['article']['id']]['publication']['status']=='withdrawn'


def test_disabling_capability_after_prepare_blocks_send_without_advancing_state(seeded,monkeypatch):
    manager,values,_=seeded;published(values);deliver(manager,values)
    values[1]['publication'].update(status='withdrawn',report=None)
    monkeypatch.setenv('REGMAIL_BANK_WITHDRAWALS','true')
    p=manager.prepare(supplier(values))['run']['packets'][0];before=manager.path.read_bytes()
    monkeypatch.delenv('REGMAIL_BANK_WITHDRAWALS')
    with pytest.raises(Exception) as err:manager.begin_send(p['package_id'])
    assert err.value.code=='withdrawal_requires_bank_upgrade' and manager.path.read_bytes()==before


@pytest.mark.parametrize('change,code',[('missing','report_removal'),('identity','report_identity_changed'),('body','body_unavailable')])
def test_withdrawal_permission_does_not_relax_other_protection(seeded,change,code):
    manager,values,_=seeded;published(values);deliver(manager,values)
    state=manager.load();before=manager.path.read_bytes()
    values[1]['publication'].update(status='withdrawn',report=None)
    if change=='missing':values[1]['publication']=None
    if change=='identity':values[1]['publication']['inspection_id']=str(uuid.uuid4())
    if change=='body':values[1]['original']=None
    with pytest.raises(Exception) as err:compatible(state,values,allow_withdrawals=True)
    assert err.value.code==code and manager.path.read_bytes()==before
