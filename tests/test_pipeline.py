import json, zipfile
from app import pipeline


def test_run_pipeline_multi_source_learning_and_cleanup(tmp_path, monkeypatch):
    videos = []
    for name in ('a.mp4', 'b.mp4'):
        p = tmp_path / name
        p.write_bytes(b'x')
        videos.append(p)
    monkeypatch.setattr(pipeline.media, 'require_ffmpeg', lambda: None)
    monkeypatch.setattr(pipeline.media, 'probe', lambda p: {'duration': 10.0, 'width': 100, 'height': 100})
    monkeypatch.setattr(pipeline.media, 'extract_frames', lambda video, out, interval, start, end: [{'timestamp': start, 'label': '00:00:00', 'path': str(out / 'f.jpg'), 'kind': 'sample'}])
    monkeypatch.setattr(pipeline.media, 'extract_scene_frames', lambda video, out, threshold, start, end: [{'timestamp': 1.0, 'label': '00:00:01', 'path': str(out / 's.jpg'), 'kind': 'scene_change'}])
    monkeypatch.setattr(pipeline.media, 'select_changed_frames', lambda frames, threshold: frames)
    monkeypatch.setattr(pipeline.media, 'run_local_ocr', lambda frames: [{'timestamp': 0, 'text': 'hello'}])
    monkeypatch.setattr(pipeline.media, 'extract_audio', lambda video, out, start, end: out)
    monkeypatch.setattr(pipeline.media, 'transcribe_audio', lambda wav, model: [{'start': 0.0, 'end': 1.0, 'text': 'spoken words'}])
    calls = []
    def fake_vision(frames, transcript, ocr, **kwargs):
        calls.append(len(transcript))
        return ([{'file_path': 'x.py', 'visible_start_line': 1, 'code_lines': [{'line': 1, 'text': 'print(1)'}], 'confidence': 'high'}], [{'timestamp': 1.0, 'description': 'scene', 'concepts': ['c']}], 'gemini-3-8-flash')
    monkeypatch.setattr(pipeline.analyzer, 'extract_code_observations', fake_vision)
    def fake_synth(goal, sources, transcript, scenes, observations, **kwargs):
        assert goal == 'build it'
        assert len(sources) == 2 and len(transcript) == 2 and len(scenes) == 2
        return {'goal': goal, 'summary': 'learned', 'concepts': [], 'what_happens': [], 'steps': [], 'rules_or_parameters': [], 'artifacts': [{'path': 'strategy.py', 'purpose': 'recreation', 'content': 'print(2)'}], 'answers_to_goal': [], 'open_questions': [], 'confidence': 'high'}
    monkeypatch.setattr(pipeline.analyzer, 'synthesize_learning', fake_synth)
    work = tmp_path / 'work'; out = tmp_path / 'out'
    summary = pipeline.run_pipeline(work, out, [{'kind': 'file', 'path': str(videos[0]), 'name': 'a'}, {'kind': 'file', 'path': str(videos[1]), 'name': 'b'}], goal='build it')
    assert calls == [1, 1]
    assert summary['file_count'] == 1
    assert summary['derived_artifacts'] == ['strategy.py']
    assert summary['learning_summary'] == 'learned'
    assert sorted(p.name for p in work.iterdir()) == ['result.json']
    with zipfile.ZipFile(out / 'reconstructed-project.zip') as z:
        assert 'derived/strategy.py' in z.namelist()
        assert 'x.py' in z.namelist()
        report = json.loads(z.read('VIDEOMIND_ANALYSIS_REPORT.json'))
        assert report['learning']['summary'] == 'learned'
        assert report['sources'][0]['name'] == 'a'
