"""Reconcile user-confirmed manual imports in the hosted single-writer workflow."""
import copy,gzip,hashlib,io,json,os
from .delivery import c,advance,compatible,guard
from .storage import Storage


def read_snapshot(store,path,digest,limit):
    data=store.get(path)
    c.require(hashlib.sha256(data).hexdigest()==digest,'reconciliation_object_corrupt',409)
    with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:raw=stream.read(limit+1)
    c.require(len(raw)<=limit,'reconciliation_object_too_large',409)
    return json.loads(raw)


def reconstruct(store,request):
    from .runner import validate
    from application.history import instant
    snapshot=request['baseline_snapshot_sha256']
    c.require(c.sha(snapshot),'reconciliation_invalid',409)
    archived=read_snapshot(store,'states/'+snapshot+'.gz',snapshot,64*1024*1024)
    validate(archived)
    c.require(archived['delivery']['pending'] is None,'reconciliation_pending',409)
    state=copy.deepcopy(archived['delivery']);values=copy.deepcopy(archived['values'])
    packets=request['packages'];c.require(isinstance(packets,list) and 0<len(packets)<=20,'reconciliation_invalid',409)
    touched=set();package_ids=set();baseline_time=instant(state['delivered']['created_at']);previous_time=baseline_time
    for packet in packets:
        manifest=packet['manifest'];ident,_=c.manifest(manifest)
        c.require(ident==packet['package_id'] and ident not in package_ids,'reconciliation_package_mismatch',409)
        package_ids.add(ident)
        stamp=instant(manifest['created_at'])
        c.require(stamp>previous_time,'reconciliation_package_order',409);previous_time=stamp
        archive=packet['archive'];name=archive['filename']
        c.require(isinstance(name,str) and name.endswith('.zip') and not any(ch in name for ch in '/\\:')
                  and len(name)<=220 and type(archive['bytes']) is int and 0<archive['bytes']<=c.MAX_PACKAGE
                  and c.sha(archive['sha256']),'reconciliation_invalid',409)
        records=packet['records'];c.require(len(records)==len(manifest['records']),'reconciliation_package_mismatch',409)
        base=state['delivered'];needed={}
        supplied={f['sha256']:{k:f[k] for k in ('bytes','extension')} for f in manifest['files']}
        c.require(not set(supplied)&set(base['files']),'reconciliation_file_mismatch',409)
        for spec,value in zip(manifest['records'],records):
            canonical=c.envelope(value);encoded=c.encoded(canonical)
            c.require(value==canonical and spec['id']==value['article']['id'] and spec['bytes']==len(encoded)
                      and spec['sha256']==hashlib.sha256(encoded).hexdigest(),'reconciliation_package_mismatch',409)
            c.require(spec['base']==base['records'].get(spec['id']),'reconciliation_base_mismatch',409)
            for item in (value['original'] or {}).get('files',[]):
                if item['status']!='available':continue
                digest=item['sha256'];meta={k:item[k] for k in ('bytes','extension')}
                c.require(digest not in needed or needed[digest]==meta,'reconciliation_file_mismatch',409)
                needed[digest]=meta
                c.require((base['files'].get(digest) or supplied.get(digest))==meta,'reconciliation_missing_file',409)
        c.require(set(supplied)<=set(needed),'reconciliation_file_mismatch',409)
        compatible(state,records)
        state['delivered']=advance(base,manifest)
        state['guards'].update({v['article']['id']:guard(v) for v in records})
        values.update({v['article']['id']:v for v in records});touched.update(v['article']['id'] for v in records)
    confirmation=request['confirmation']
    c.require(confirmation['method']=='user_message' and confirmation['through_package_id']==packets[-1]['package_id']
              and instant(confirmation['confirmed_at'])>=max(instant(confirmation['as_of']),previous_time)
              and instant(confirmation['as_of'])>=baseline_time,
              'reconciliation_confirmation_required',409)
    state['delivered']['created_at']=confirmation['as_of']
    c.require(c.digest(state['delivered'])==request['confirmed_receipt_sha256'],'reconciliation_receipt_mismatch',409)
    return state['delivered'],values,touched


def reconcile(store,request_id,hold):
    from .runner import validate
    c.require(c.sha(request_id),'reconciliation_request_missing',409)
    cloud=store.load();validate(cloud)
    prior_ack=cloud.get('reconciliations',{}).get(request_id)
    if prior_ack:return dict(status='already_reconciled',request_id=request_id[:12],emails_sent=0)
    c.require(cloud['delivery']['pending'] is None,'reconciliation_pending',409)
    request=read_snapshot(store,'reconciliations/'+request_id+'.json.gz',request_id,8*1024*1024)
    c.require(request.get('format')=='regmail-reconciliation-v1','reconciliation_invalid',409)
    c.require(c.sha(hold) and request['hold_package_id']==hold
              and request['packages'][0]['package_id']==hold,'reconciliation_hold_mismatch',409)
    c.require(request['expected_head']==json.loads(store.head),'cloud_state_changed',409)
    base,values,touched=reconstruct(store,request)
    old=cloud['delivery'];current=old['delivered']
    from application.history import instant
    c.require(instant(current['created_at'])<=instant(request['confirmation']['as_of']),
              'reconciliation_newer_delivery',409)
    c.require(base['source_project']==current['source_project'],'source_project_conflict',409)
    for receipt in (current,old['bank_confirmed']):
        c.require(set(receipt['records'])<=set(base['records'])
                  and all(base['files'].get(k)==v for k,v in receipt['files'].items()),'reconciliation_would_drop_data',409)
    c.require(all(digest==base['records'][key] or key in touched for key,digest in current['records'].items()),
              'reconciliation_uncovered_change',409)
    compatible(old,list(values.values()))
    restored=copy.deepcopy(cloud);state=restored['delivery']
    state['bank_confirmed']=copy.deepcopy(base);state['delivered']=copy.deepcopy(base)
    state['guards']={k:guard(v) for k,v in values.items()};restored['values']=values
    for packet in request['packages']:
        if any(p['package_id']==packet['package_id'] for p in state['deliveries']):continue
        archive=packet['archive']
        state['deliveries'].append(dict(package_id=packet['package_id'],filename=archive['filename'],sha256=archive['sha256'],
            message_id=None,subject='Manual bank import confirmed',sent_at=None,bank_applied=True,
            confirmation_method='user_message',confirmed_at=request['confirmation']['confirmed_at']))
    restored.setdefault('reconciliations',{})[request_id]=dict(previous_head=json.loads(store.head),
        confirmation=request['confirmation'],packages=[{k:p[k] for k in ('package_id','archive')} for p in request['packages']],
        confirmed_receipt_sha256=c.digest(base),records=len(values),files=len(base['files']),
        server_run_id=os.environ.get('GITHUB_RUN_ID'),code_sha=os.environ.get('GITHUB_SHA'),emails_sent=0)
    validate(restored)
    store.save(restored)
    return dict(status='reconciled',request_id=request_id[:12],records=len(values),files=len(base['files']),
                bank_as_of=base['created_at'],emails_sent=0)


def main():
    store=Storage();store.ensure_private()
    return reconcile(store,os.environ.get('REGMAIL_RECONCILE_REQUEST',''),os.environ.get('REGMAIL_RECOVERY_HOLD',''))
