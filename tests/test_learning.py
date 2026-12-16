import json
from types import SimpleNamespace
from app import analyzer
from app.pipeline import cleanup_workdir
from app.timeline import reconstruct, build_analysis_report, render_report_markdown, write_project


def _client(payload_fn):
    def factory(key):
        def create(**kwargs):
            text = payload_fn(kwargs['messages'][0]['content'][0]['text'])
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    return factory


def test_vision_returns_scene_notes_with_timestamps(tmp_path, monkeypatch):
    monkeypatch.setattr(analyzer.time, 'sleep', lambda _: None)
    image = tmp_path / 'frame.jpg'
    image.write_bytes(b'jpeg')
    frames = [{'timestamp': 5, 'label': '00:00:05', 'path': str(image), 'kind': 'scene_change'}]
    payload = json.dumps({'observations': [], 'scenes': [{'image_index': 0, 'description': 'Chart shows gold breakout', 'on_screen_text': 'XAUUSD 2650', 'concepts': ['breakout'], 'actions': ['placed order'], 'importance': 'high'}]})
    obs, scenes, _ = analyzer.extract_code_observations(frames, [], keys=['test'], cache_path=tmp_path / 'cache.json', client_factory=_client(lambda _: payload))
    assert obs == []
    assert scenes[0]['timestamp'] == 5
    assert scenes[0]['description'].startswith('Chart')
    assert scenes[0]['concepts'] == ['breakout']


def test_synthesize_learning_returns_goal_report(tmp_path):
    payload = json.dumps({'summary': 'Teaches breakout', 'what_happens': [{'start': 0, 'end': 5, 'title': 'Intro', 'detail': 'x'}], 'concepts': [{'name': 'Breakout', 'explanation': 'e', 'evidence': ['00:01']}], 'steps': ['a'], 'rules_or_parameters': [{'name': 'RR', 'value': '2', 'context': 'x'}], 'artifacts': [{'path': 'derived/strategy.py', 'purpose': 'recreation', 'language': 'python', 'content': 'print(1)'}], 'answers_to_goal': ['done'], 'open_questions': [], 'confidence': 'high'})
    calls = []
    def fn(prompt):
        calls.append(prompt)
        return payload
    learning = analyzer.synthesize_learning('Recreate strategy in Python', [{'name': 'v', 'kind': 'youtube'}], [{'start': 0, 'end': 5, 'text': 'hello'}], [{'timestamp': 1, 'description': 'chart', 'concepts': ['breakout']}], [], keys=['test'], client_factory=_client(fn), cache_path=tmp_path / 'learning.json')
    assert learning['summary'] == 'Teaches breakout'
    assert learning['artifacts'][0]['path'] == 'derived/strategy.py'
    assert 'Recreate strategy in Python' in calls[0] and 'hello' in calls[0]
    analyzer.synthesize_learning('Recreate strategy in Python', [{'name': 'v', 'kind': 'youtube'}], [{'start': 0, 'end': 5, 'text': 'hello'}], [{'timestamp': 1, 'description': 'chart', 'concepts': ['breakout']}], [], keys=['test'], client_factory=_client(fn), cache_path=tmp_path / 'learning.json')
    assert len(calls) == 1


def test_synthesize_learning_chunks_long_material():
    calls = []
    def fn(prompt):
        calls.append(prompt)
        if 'EXCERPT:' in prompt:
            return '- note from chunk'
        return json.dumps({'summary': 'merged', 'concepts': [], 'artifacts': []})
    transcript = [{'start': i, 'end': i + 1, 'text': 'x' * 80} for i in range(30)]
    learning = analyzer.synthesize_learning('goal', [{'name': 'v', 'kind': 'youtube'}], transcript, [], [], keys=['test'], client_factory=_client(fn), max_chars=400)
    assert learning['summary'] == 'merged'
    assert len(calls) > 2
    assert 'EXCERPT NOTES:' in calls[-1]


def test_report_and_archive_include_learning_and_derived_artifacts(tmp_path):
    result = reconstruct([{'timestamp': 4, 'file_path': 'main.py', 'visible_start_line': 1, 'code_lines': [{'line': 1, 'text': 'print(1)'}], 'confidence': 'high'}])
    learning = {'goal': 'recreate', 'summary': 'A summary', 'concepts': [{'name': 'C', 'explanation': 'E'}], 'what_happens': [{'start': 1, 'end': 2, 'title': 'T', 'detail': 'D'}], 'steps': ['s1'], 'rules_or_parameters': [{'name': 'N', 'value': 'V'}], 'answers_to_goal': ['A'], 'open_questions': ['Q'], 'artifacts': [{'path': 'strategy.py', 'purpose': 'p', 'content': 'print(2)'}], 'confidence': 'high'}
    metadata = {'goal': 'recreate', 'sources': [{'name': 'v', 'kind': 'youtube'}], 'learning': learning}
    report = build_analysis_report(result, metadata)
    assert report['goal'] == 'recreate'
    assert report['derived_artifacts'] == ['derived/strategy.py']
    md = render_report_markdown(report)
    assert '## Learning report' in md and 'A summary' in md and 'derived/strategy.py' in md
    archive = write_project(tmp_path, result, metadata, learning)
    import zipfile
    with zipfile.ZipFile(archive) as z:
        assert 'derived/strategy.py' in z.namelist()
        parsed = json.loads(z.read('VIDEOMIND_ANALYSIS_REPORT.json'))
        assert parsed['learning']['summary'] == 'A summary'


def test_cleanup_workdir_removes_temp_keeps_result(tmp_path):
    (tmp_path / 'source_0').mkdir()
    (tmp_path / 'source_0' / 'frame.jpg').write_bytes(b'x')
    (tmp_path / 'vision_cache_0.json').write_text('{}')
    (tmp_path / 'vision_cache_0.json.unresolved.json').write_text('{}')
    (tmp_path / 'learning_cache.json').write_text('{}')
    (tmp_path / 'result.json').write_text('{}')
    cleanup_workdir(tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == ['result.json']
