"""Offline tests: a stand-in model and canned search results, no key and no network."""

import json

from app.video_pipeline import build_graph, check_scenes, parse_scenes

SOURCES = [{"title": "Source one", "url": "https://example.com/1", "snippet": "A fact."}]


def scene(**extra):
    base = {"seconds": 10, "narration": "A short line about the fact.", "visual": "A desk", "sources": [1]}
    base.update(extra)
    return base


def reply(*scenes):
    return "Here you go:\n```json\n" + json.dumps({"scenes": list(scenes)}) + "\n```"


def run(replies, tmp_path, seconds=20):
    queue = list(replies)
    prompts = []

    def llm(prompt):
        prompts.append(prompt)
        return queue.pop(0)

    graph = build_graph(llm, lambda query: SOURCES)
    result = graph.invoke({"brief": "a test video", "seconds": seconds, "out_dir": str(tmp_path / "out")})
    return result, prompts


def test_checker_names_each_problem():
    sources = [{"id": 1}]
    assert check_scenes([scene(), scene()], sources, 20) == []
    assert "unknown source" in check_scenes([scene(sources=[9]), scene()], sources, 20)[0]
    assert "words for" in check_scenes([scene(narration="word " * 40), scene()], sources, 20)[0]
    assert "total length" in check_scenes([scene()], sources, 30)[0]
    assert "cites a source" in check_scenes([scene(sources=[]), scene(sources=[])], sources, 20)[0]
    assert check_scenes([], sources, 20) == ["no scenes could be read from the reply"]


def test_unreadable_reply_gives_no_scenes():
    assert parse_scenes("I cannot help with that") == []
    assert parse_scenes("{not json}") == []


def test_bad_draft_is_sent_back_with_the_reasons(tmp_path):
    result, prompts = run([reply(scene(sources=[7]), scene()), reply(scene(), scene())], tmp_path)
    assert result["status"] == "ready" and result["drafts"] == 2
    assert "unknown source" in prompts[1]
    manifest = json.loads((tmp_path / "out" / "manifest.json").read_text(encoding="utf-8"))
    assert len(manifest["assets"]) == 2
    assert "Scene 2" in (tmp_path / "out" / "shot_list.md").read_text(encoding="utf-8")


def test_three_bad_drafts_write_nothing(tmp_path):
    result, _ = run([reply(scene(sources=[7]))] * 3, tmp_path, seconds=10)
    assert result["status"] == "rejected" and result["drafts"] == 3
    assert not (tmp_path / "out").exists()
