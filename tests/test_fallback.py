import json
from types import SimpleNamespace
from app import analyzer

def test_key_fallback_and_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(analyzer.time, 'sleep', lambda _: None)
    image = tmp_path / 'frame.jpg'
    image.write_bytes(b'jpeg')
    calls = []
    def factory(key):
        def create(**kwargs):
            calls.append(key)
            if key == 'empty':
                raise RuntimeError('429 insufficient_quota')
            content = json.dumps({'observations':[{'image_index':0,'file_path':'x.mq5','visible_start_line':1,'code_lines':[{'line':1,'text':'void OnTick() {}'}]}]})
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    frames = [{'timestamp':1,'label':'00:00:01','path':str(image),'kind':'scene_change'}]
    cache = tmp_path / 'batches.json'
    observations, scenes, model = analyzer.extract_code_observations(frames, [], keys=['empty','good'], cache_path=cache, client_factory=factory)
    assert calls == ['empty','good']
    assert observations[0]['timestamp'] == 1
    assert scenes == []
    assert model == 'gemini-3-8-flash'
    analyzer.extract_code_observations(frames, [], keys=['good'], cache_path=cache, client_factory=factory)
    assert calls == ['empty','good']
    try:
        analyzer._json('not JSON')
    except ValueError:
        pass
    else:
        raise AssertionError('Invalid JSON silently discarded')
