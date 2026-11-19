import copy
import hashlib
import json
import sys
import unicodedata
import pytest
from test_delivery import value
from test_hosted import case
from ops.regmail.delivery import c
from ops.regmail.pdf_policy import prefer_pdf as select_pdf
from ops.regmail.runner import Hosted


def file(name, extension, *, status='available', kind='attachment'):
    if status != 'available':
        return dict(name=name, kind=kind, status=status)
    return dict(name=name, extension=extension, status=status, kind=kind, bytes=1024,
                sha256=hashlib.sha256(name.encode()).hexdigest(), source_url='https://www.moef.go.kr/file')


def record(files):
    v=value('공개 자료');v['original']['files']=files
    return c.envelope(v)


def prefer_pdf(values, baseline, prior=None):
    return select_pdf(values, baseline, prior or {})


@pytest.mark.parametrize('extension',['hwp','hwpx'])
def test_new_same_named_variant_is_replaced_by_verified_pdf(extension):
    v=record([file('보도자료.pdf','pdf'),file('보도자료.'+extension,extension)])
    before=copy.deepcopy(v)
    result,notices=prefer_pdf([v],dict(files={}))
    assert [f['extension'] for f in result[0]['original']['files']]==['pdf']
    assert result[0]['article']==v['article'] and result[0]['original']['tree']==v['original']['tree']
    assert v==before and len(notices)==1 and 'PDF 우선 적용' in notices[0]


def test_unrelated_annex_hwp_and_images_are_not_dropped():
    files=[file('보도자료.pdf','pdf'),file('별첨1.hwpx','hwpx'),file('그림.png','png',kind='image')]
    v=record(files)
    assert prefer_pdf([v],dict(files={}))==([v],[])


def test_no_pdf_or_failed_pdf_keeps_hwp():
    for files in [[file('자료.hwpx','hwpx')],[file('자료.pdf','pdf',status='unavailable'),file('자료.hwpx','hwpx')]]:
        v=record(files)
        assert prefer_pdf([v],dict(files={}))==([v],[])


def test_already_delivered_hwp_is_preserved_even_with_pdf():
    word=file('자료.hwpx','hwpx');v=record([word,file('자료.pdf','pdf')])
    base=dict(records={v['article']['id']:c.digest(v)},files={word['sha256']:{k:word[k] for k in ('bytes','extension')}})
    assert prefer_pdf([v],base,{v['article']['id']:v})==([v],[])


def test_pdf_in_another_article_does_not_remove_word_file():
    values=[record([file('자료.pdf','pdf')]),record([file('자료.hwpx','hwpx')])]
    assert prefer_pdf(values,dict(files={}))==(values,[])


@pytest.mark.parametrize('other',['별첨자료','보도자료(수정)','보도자료_v2','보도 자료'])
def test_different_names_or_versions_are_not_assumed_to_match(other):
    v=record([file('보도자료.pdf','pdf'),file(other+'.hwpx','hwpx')])
    assert prefer_pdf([v],dict(files={}))==([v],[])


def test_unicode_composition_and_extension_case_match_conservatively():
    from ops.regmail.pdf_policy import stem
    # The transfer contract canonicalizes names before this policy is called.
    assert stem(file(unicodedata.normalize('NFD','자료')+'.PDF','pdf'))==stem(file('자료.hwpx','hwpx'))
    v=record([file('자료.pdf','pdf'),file('자료.hwpx','hwpx')])
    assert len(prefer_pdf([v],dict(files={}))[0][0]['original']['files'])==1


def test_pdf_policy_is_stable_after_delivery_and_does_not_change_old_hash():
    word=file('자료.hwpx','hwpx');pdf=file('자료.pdf','pdf');v=record([word,pdf])
    filtered=prefer_pdf([v],dict(files={}))[0][0]
    newbase=dict(records={v['article']['id']:c.digest(filtered)},files={pdf['sha256']:{k:pdf[k] for k in ('bytes','extension')}})
    prior={v['article']['id']:filtered}
    assert c.digest(prefer_pdf([v],newbase,prior)[0][0])==c.digest(filtered)
    assert prefer_pdf([filtered],newbase,prior)==([filtered],[])
    legacybase=dict(records={v['article']['id']:c.digest(v)},files={f['sha256']:{k:f[k] for k in ('bytes','extension')} for f in (word,pdf)})
    assert c.digest(prefer_pdf([v],legacybase,{v['article']['id']:v})[0][0])==c.digest(v)


def test_file_delivered_for_another_article_does_not_reappear_in_pdf_only_record():
    word=file('資料.hwpx','hwpx');pdf=file('資料.pdf','pdf');full=record([word,pdf])
    filtered=prefer_pdf([full],dict(files={}))[0][0]
    # The same HWP bytes subsequently arrived through a different article.
    base=dict(records={full['article']['id']:c.digest(filtered)},
              files={f['sha256']:{k:f[k] for k in ('bytes','extension')} for f in (word,pdf)})
    assert c.digest(prefer_pdf([full],base,{full['article']['id']:filtered})[0][0])==c.digest(filtered)


def test_unverified_prior_record_cannot_authorize_removing_old_original():
    v=record([file('자료.pdf','pdf'),file('자료.hwpx','hwpx')])
    base=dict(records={v['article']['id']:c.digest(v)},files={})
    with pytest.raises(Exception) as error:prefer_pdf([v],base)
    assert error.value.code=='delivery_guard_mismatch'


def test_absent_original_and_unavailable_word_are_unchanged():
    no_original=value('no original');no_original['original']=None
    unavailable=record([file('資料.pdf','pdf'),file('資料.hwpx','hwpx',status='unavailable')])
    assert prefer_pdf([no_original,unavailable],dict(files={}))==([no_original,unavailable],[])


def test_preview_verifies_packets_without_remote_save_send_or_advancement(case):
    store,mail,values,supplier,root=case;before=copy.deepcopy(store.value)
    result=Hosted(store,mail,root,supplier).preview()
    assert result['counts']==dict(added=1,updated=0,changed=1)
    assert result['packets'][0]['records']==1
    assert result['emails_sent']==0 and result['remote_state_changed'] is False
    assert store.value==before and store.saves==0 and store.objects=={} and mail.calls==0


def test_preview_will_not_handle_a_pending_delivery(case):
    store,mail,values,supplier,root=case
    hosted=Hosted(store,mail,root,supplier);hosted.manager.prepare(supplier)
    with pytest.raises(Exception) as error:hosted.preview()
    assert error.value.code=='preview_pending_delivery' and mail.calls==0 and store.saves==0


@pytest.mark.parametrize('mode',['scheduled','test'])
def test_recovery_hold_prevents_mail_login_source_read_and_state_writes(monkeypatch,capsys,mode):
    from ops.regmail import runner
    monkeypatch.setattr(sys,'argv',['runner','--mode',mode])
    monkeypatch.setenv('GITHUB_REF','refs/heads/main');monkeypatch.setenv('REGMAIL_ENABLED','true')
    monkeypatch.setenv('REGMAIL_RECOVERY_HOLD','a'*64)
    def forbidden(*args,**kwargs):raise AssertionError('held run must not access delivery services')
    monkeypatch.setattr(runner,'Gmail',forbidden);monkeypatch.setattr(runner,'Storage',forbidden)
    monkeypatch.setattr(runner,'business_day',forbidden)
    runner.main()
    assert json.loads(capsys.readouterr().out)==dict(status='recovery_confirmation_required',recovery_package='a'*12,emails_sent=0)
