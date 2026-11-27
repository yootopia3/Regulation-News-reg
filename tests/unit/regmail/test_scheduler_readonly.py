import copy,json,pytest
from ops.regmail import scheduler


class ReadOnlyCron:
    def __init__(self,count=1):self.count=count;self.calls=[]
    def call(self,path,method='GET',value=None):
        assert method=='GET' and value is None
        self.calls.append(path)
        if path=='/jobs':return dict(someFailed=False,jobs=[dict(jobId=n+1,url=scheduler.TARGET) for n in range(self.count)])
        return dict(jobDetails=dict(url=scheduler.TARGET,requestMethod=1,enabled=True,nextExecution=100,
            schedule=copy.deepcopy(scheduler.SCHEDULE),extendedData=dict(body=scheduler.BODY,headers={'Authorization':'private-value'})))


def test_inspection_only_reads_existing_job_without_dispatch(monkeypatch):
    cron=ReadOnlyCron()
    def forbidden(*args,**kwargs):raise AssertionError('No dispatch during read-only inspection')
    monkeypatch.setattr(scheduler,'verify_dispatch',forbidden)
    result=scheduler.inspect(cron)
    assert result['enabled'] is True and result['read_only'] is True
    assert cron.calls==['/jobs','/jobs/1'] and 'private-value' not in json.dumps(result)


@pytest.mark.parametrize('count',[0,2])
def test_missing_or_duplicate_jobs_are_never_created_or_changed(count):
    cron=ReadOnlyCron(count)
    with pytest.raises(Exception) as error:scheduler.inspect(cron)
    assert error.value.code=='scheduler_existing_job_required' and cron.calls==['/jobs']
