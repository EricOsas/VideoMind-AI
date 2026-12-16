import threading
from fastapi.testclient import TestClient
from app import main as app_main

def test_youtube_download_runs_off_event_loop(monkeypatch):
    seen={}
    def fake_download(url,target):
        seen['thread']=threading.current_thread().name
        (target/'source.mp4').write_bytes(b'fake')
        return target/'source.mp4'
    monkeypatch.setattr(app_main.media,'download_youtube',fake_download)
    monkeypatch.setattr(app_main,'process_job',lambda *a,**k:None)
    client=TestClient(app_main.app)
    r=client.post('/api/analyze',data={'youtube_url':'https://youtu.be/bJTnI0tWi5k','cloud_consent':'true','start_time_seconds':'0'})
    assert r.status_code==200
    body=r.json()
    assert body['status']=='queued'
    assert seen['thread']!=threading.current_thread().name
    job=app_main.read_job(body['job_id'])
    assert job['source']=='youtube'
    assert job['status']=='queued'
    client.delete('/api/jobs/'+body['job_id'])

def test_analyze_requires_consent(monkeypatch):
    client=TestClient(app_main.app)
    r=client.post('/api/analyze',data={'youtube_url':'https://youtu.be/bJTnI0tWi5k','cloud_consent':'false'})
    assert r.status_code==400

def test_analyze_accepts_goal_and_multiple_youtube_urls(monkeypatch):
    def fake_download(url,target):
        (target/'source.mp4').write_bytes(b'fake')
        return target/'source.mp4'
    monkeypatch.setattr(app_main.media,'download_youtube',fake_download)
    monkeypatch.setattr(app_main,'process_job',lambda *a,**k:None)
    client=TestClient(app_main.app)
    r=client.post('/api/analyze',data={'youtube_url':'https://youtu.be/aaaaaaaaaaa\nhttps://youtu.be/bbbbbbbbbbb','goal':'Recreate the strategy in Python','cloud_consent':'true','start_time_seconds':'0'})
    assert r.status_code==200
    job=app_main.read_job(r.json()['job_id'])
    assert job['goal']=='Recreate the strategy in Python'
    assert len(job['sources'])==2
    assert job['sources'][0]['kind']=='youtube'
    client.delete('/api/jobs/'+r.json()['job_id'])

def test_capabilities_and_delete_job(monkeypatch):
    client=TestClient(app_main.app)
    caps=client.get('/api/capabilities')
    assert caps.status_code==200 and caps.json()['goal_driven'] is True
    job_id='testdeletejob'
    app_main.write_job(job_id,{'id':job_id,'status':'completed'})
    (app_main.JOBS/job_id).mkdir(parents=True,exist_ok=True)
    (app_main.JOBS/job_id/'result.json').write_text('{}')
    (app_main.OUTPUTS/job_id).mkdir(parents=True,exist_ok=True)
    r=client.delete('/api/jobs/'+job_id)
    assert r.status_code==200 and r.json()['deleted'] is True
    assert not (app_main.JOBS/job_id).exists() and not (app_main.OUTPUTS/job_id).exists()
