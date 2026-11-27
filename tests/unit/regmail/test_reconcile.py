import copy,gzip,hashlib,json,sys
import pytest
from test_hosted import case,envelope,MemoryStore
from ops.regmail.delivery import c,advance,guard
from ops.regmail.reconcile import reconcile,read_snapshot


class Store(MemoryStore):
    def __init__(self,value):
        super().__init__(value)
        self.head=c.encoded(dict(revision=23,sha256=c.digest(value)))
    def save(self,value):
        super().save(value)
        self.head=c.encoded(dict(revision=json.loads(self.head)['revision']+1,sha256=c.digest(value)))


def stage(store,request):
    packed=gzip.compress(c.encoded(request),mtime=0);digest=hashlib.sha256(packed).hexdigest()
    store.objects['reconciliations/'+digest+'.json.gz']=packed
    return digest


@pytest.fixture
def recovery(case):
    old,mail,values,supplier,root=case
    store=Store(old.value)
    store.value['sent_proofs']={'previous':{'message_id':'old-verified-message'}}
    store.value['delivery']['deliveries']=[dict(package_id=c.digest('previous'),filename='previous.zip',
        message_id='old-verified-message',bank_applied=False)]
    base=store.value['delivery']['delivered']
    archived=gzip.compress(c.encoded(store.value),mtime=0);snapshot=hashlib.sha256(archived).hexdigest()
    store.objects['states/'+snapshot+'.gz']=archived
    new=values[-1];raw=c.encoded(new)
    manifest=dict(format='regulation-delta-v1',source_project=base['source_project'],
        created_at='2026-11-26T06:00:00+00:00',
        records=[dict(id=new['article']['id'],base=None,sha256=c.digest(new),bytes=len(raw))],files=[])
    ident,_=c.manifest(manifest)
    after=advance(base,manifest);after['created_at']='2026-11-26T15:19:26+09:00'
    request=dict(format='regmail-reconciliation-v1',expected_head=json.loads(store.head),
        hold_package_id=ident,baseline_snapshot_sha256=snapshot,
        packages=[dict(package_id=ident,manifest=manifest,records=[new],
                       archive=dict(filename='manual.zip',bytes=len(raw),sha256=c.digest(raw.hex())))],
        confirmation=dict(method='user_message',confirmed_at='2026-11-27T09:00:00+09:00',
            as_of=after['created_at'],through_package_id=ident,statement='Confirmed successful bank import.'),
        confirmed_receipt_sha256=c.digest(after))
    return store,request,ident,after


def test_reconcile_records_manual_ack_without_fabricating_sent_proof(recovery):
    store,request,hold,after=recovery;before=copy.deepcopy(store.value)
    result=reconcile(store,stage(store,request),hold)
    assert result['status']=='reconciled' and result['emails_sent']==0 and store.saves==1
    assert store.value['delivery']['delivered']==store.value['delivery']['bank_confirmed']==after
    assert store.value['sent_proofs']==before['sent_proofs']
    assert store.value['delivery']['deliveries'][:-1]==before['delivery']['deliveries']
    manual=store.value['delivery']['deliveries'][-1]
    assert manual['filename']=='manual.zip' and manual['message_id'] is None and manual['sent_at'] is None
    assert manual['bank_applied'] and manual['confirmation_method']=='user_message'


def test_replay_after_later_delivery_does_not_restore_old_cursor(recovery):
    store,request,hold,after=recovery;ident=stage(store,request);reconcile(store,ident,hold)
    later=envelope('later delivery');key=later['article']['id']
    store.value['values'][key]=later
    store.value['delivery']['delivered']['records'][key]=c.digest(later)
    store.value['delivery']['guards'][key]=guard(later)
    store.value['delivery']['delivered']['created_at']='2026-11-28T00:00:00Z'
    before=copy.deepcopy(store.value)
    assert reconcile(store,ident,'')['status']=='already_reconciled'
    assert store.saves==1 and store.value==before


def test_collection_cutoff_may_precede_archive_packaging_time(recovery):
    store,request,hold,after=recovery;packet=request['packages'][0]
    # The actual snapshot was collected at 15:19 and packaged at 15:20.
    packet['manifest']['created_at']='2026-11-26T06:20:27+00:00'
    packet['package_id'],_=c.manifest(packet['manifest'])
    hold=packet['package_id'];request['hold_package_id']=hold
    request['confirmation']['through_package_id']=hold
    assert reconcile(store,stage(store,request),hold)['status']=='reconciled'


@pytest.mark.parametrize('mutation,code',[
    ('head','cloud_state_changed'),('hold','reconciliation_hold_mismatch'),
    ('record','reconciliation_package_mismatch'),('receipt','reconciliation_receipt_mismatch'),
    ('confirmation','reconciliation_confirmation_required'),('archive_path','reconciliation_invalid'),
])
def test_invalid_request_never_advances_state(recovery,mutation,code):
    store,request,hold,after=recovery;before=copy.deepcopy(store.value)
    if mutation=='head':request['expected_head']['revision']+=1
    if mutation=='hold':hold='b'*64
    if mutation=='record':request['packages'][0]['records'][0]['article']['title']='changed outside manifest'
    if mutation=='receipt':request['confirmed_receipt_sha256']='b'*64
    if mutation=='confirmation':request['confirmation']['through_package_id']='b'*64
    if mutation=='archive_path':request['packages'][0]['archive']['filename']='../manual.zip'
    with pytest.raises(Exception) as error:reconcile(store,stage(store,request),hold)
    assert error.value.code==code and store.saves==0 and store.value==before


def test_pending_delivery_must_be_resolved_before_reconciliation(recovery):
    store,request,hold,after=recovery;store.value['delivery']['pending']={'packets':[]}
    with pytest.raises(Exception) as error:reconcile(store,stage(store,request),hold)
    assert error.value.code=='reconciliation_pending' and store.saves==0


def test_newer_delivered_cursor_cannot_be_rolled_back_even_with_matching_head(recovery):
    store,request,hold,after=recovery
    store.value['delivery']['delivered']['created_at']='2026-11-27T00:00:00Z'
    with pytest.raises(Exception) as error:reconcile(store,stage(store,request),hold)
    assert error.value.code=='reconciliation_newer_delivery' and store.saves==0


def test_existing_record_cannot_disappear_from_confirmed_state(recovery):
    store,request,hold,after=recovery;extra=envelope('delivered after baseline');key=extra['article']['id']
    store.value['values'][key]=extra
    store.value['delivery']['delivered']['records'][key]=c.digest(extra)
    store.value['delivery']['guards'][key]=guard(extra)
    with pytest.raises(Exception) as error:reconcile(store,stage(store,request),hold)
    assert error.value.code=='reconciliation_would_drop_data' and store.saves==0


def test_uncovered_current_edit_is_not_overwritten(recovery):
    store,request,hold,after=recovery;key=next(iter(store.value['values']))
    store.value['values'][key]['article']['title']='a later unrelated change'
    value=store.value['values'][key]
    store.value['delivery']['delivered']['records'][key]=c.digest(value)
    store.value['delivery']['guards'][key]=guard(value)
    with pytest.raises(Exception) as error:reconcile(store,stage(store,request),hold)
    assert error.value.code=='reconciliation_uncovered_change' and store.saves==0


def test_confirmed_packet_cannot_reference_missing_file_bytes(recovery):
    store,request,hold,after=recovery;packet=request['packages'][0];value=packet['records'][0]
    value['original']['files']=[dict(name='new.pdf',extension='pdf',sha256='a'*64,bytes=20,
                                   kind='attachment',status='available',source_url='https://www.fsc.go.kr/file.pdf')]
    value=c.envelope(value);packet['records']=[value];spec=packet['manifest']['records'][0]
    spec.update(sha256=c.digest(value),bytes=len(c.encoded(value)))
    packet['package_id'],_=c.manifest(packet['manifest']);hold=packet['package_id'];request['hold_package_id']=hold
    request['confirmation']['through_package_id']=hold
    with pytest.raises(Exception) as error:reconcile(store,stage(store,request),hold)
    assert error.value.code=='reconciliation_missing_file' and store.saves==0


def test_corrupted_or_oversized_compressed_input_is_rejected(recovery):
    store,request,hold,after=recovery;ident=stage(store,request)
    store.objects['reconciliations/'+ident+'.json.gz']+=b'corrupt'
    with pytest.raises(Exception) as error:reconcile(store,ident,hold)
    assert error.value.code=='reconciliation_object_corrupt' and store.saves==0
    data=gzip.compress(b'x'*4097);digest=hashlib.sha256(data).hexdigest();store.objects['large']=data
    with pytest.raises(Exception) as error:read_snapshot(store,'large',digest,4096)
    assert error.value.code=='reconciliation_object_too_large'


def test_remote_save_failure_does_not_mutate_existing_snapshot(recovery):
    store,request,hold,after=recovery;store.fail_at=1;before=copy.deepcopy(store.value)
    with pytest.raises(RuntimeError):reconcile(store,stage(store,request),hold)
    assert store.value==before


def test_reconcile_mode_never_authenticates_or_sends_mail(monkeypatch,capsys):
    from ops.regmail import runner,reconcile as module
    monkeypatch.setattr(sys,'argv',['runner','--mode','reconcile'])
    monkeypatch.setenv('GITHUB_REF','refs/heads/main')
    monkeypatch.setattr(module,'main',lambda:dict(status='reconciled',emails_sent=0))
    def forbidden(*args,**kwargs):raise AssertionError('reconciliation must not use Gmail/calendar')
    monkeypatch.setattr(runner,'Gmail',forbidden);monkeypatch.setattr(runner,'business_day',forbidden)
    runner.main()
    assert json.loads(capsys.readouterr().out)==dict(status='reconciled',emails_sent=0)
