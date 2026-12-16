import json
from types import SimpleNamespace
from app import analyzer

def test_malformed_batch_splits_without_losing_images(tmp_path, monkeypatch):
    monkeypatch.setattr(analyzer.time, 'sleep', lambda _: None)
    frames=[]
    for i in range(2):
        p=tmp_path/f'{i}.jpg'
        p.write_bytes(b'jpeg')
        frames.append({'timestamp':i,'label':str(i),'path':str(p),'kind':'scene_change'})
    calls=[]
    def factory(key):
        def create(**kwargs):
            content=kwargs['messages'][0]['content']
            indices=[int(x['text'].split(';')[0].split('=')[1]) for x in content if x.get('text','').startswith('IMAGE_INDEX=')]
            calls.append(indices)
            text='{"observations":[' if len(indices)>1 else json.dumps({'observations':[{'image_index':indices[0],'file_path':'x.mq5','visible_start_line':1,'code_lines':[]}]})
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    obs,scenes,_=analyzer.extract_code_observations(frames,[],keys=['test'],cache_path=tmp_path/'cache.json',client_factory=factory)
    assert calls==[[0,1],[0],[1]]
    assert [x['timestamp'] for x in obs]==[0,1]
    assert scenes==[]
