"""Run-local research notebook: early evidence survives a long run, and it stays bounded."""
from __future__ import annotations

from src.web.research_notebook import ResearchNotebook, view_size

ROUND_ONE_BODY = ("多版本并发控制通过保留旧版本行来实现一致性：因为每个事务读取自己的快照，"
                  "读操作不会阻塞写操作。") * 4


def test_notebook_view_is_bounded_and_marks_rule_verification_honestly():
    notebook = ResearchNotebook()
    for index in range(12):
        notebook.record(f"https://example.org/{index}", f"https://example.org/{index}",
                        ("正文" * 900) + f" goal{index}", [f"goal{index}"])
    goals = {f"goal{i}": ("goal",) for i in range(6)}
    state = {f"goal{i}": {"status": "supported" if i % 2 == 0 else "explored"}
             for i in range(6)}
    evidence = {f"goal{i}": [{"url": f"https://example.org/{i}", "host": "example.org",
                              "status": "supported" if i % 2 == 0 else "explored",
                              "excerpt": "x" * 400}] for i in range(6)}
    view = notebook.build_view(goals=goals, goal_state=state, goal_evidence=evidence,
                               refused=[{"target": f"u{i}"} for i in range(9)],
                               next_action={"tool": "search", "target": "cost"})
    assert view_size(view) < 6_000
    assert len(view["read_sources"]) <= 6
    assert len(view["invalid_actions"]) <= 4
    verified = [row for goal in view["goals"] for row in goal["evidence"]
                if row["status"] == "supported"]
    assert verified and all("not semantic proof" in row["verification"] for row in verified)
    assert "verbatim" in view["rules"]


def test_cached_excerpt_is_verbatim_and_locatable():
    notebook = ResearchNotebook()
    text = "开头。" + ROUND_ONE_BODY + "结尾。"
    notebook.record("https://example.org/a", "https://example.org/a", text, ["g"])
    excerpt = notebook.excerpt("https://example.org/a", ("快照",))
    assert excerpt and "快照" in excerpt
    assert excerpt.replace("\n", " ") in text.replace("\n", " ")


def test_eviction_keeps_adopted_evidence_digest_and_marks_it():
    """Late evidence survives full-text eviction: the adopted record keeps its digest."""
    notebook = ResearchNotebook()
    first = notebook.record("https://example.org/first", "https://example.org/first",
                            ROUND_ONE_BODY, ["g1"])
    assert first is not None
    adopted = {"url": "https://example.org/first", "host": "example.org",
               "digest": first.digest, "excerpt": "早读到的机制片段", "status": "explored"}
    for index in range(12):                       # push the first body out of the cache
        notebook.record(f"https://example.org/late{index}",
                        f"https://example.org/late{index}", "无关正文" * 400, ["g1"])
    assert "https://example.org/first" not in notebook.bodies        # evicted
    view = notebook.build_view(goals={"g1": ("机制",)}, goal_state={"g1": {"status": "explored"}},
                               goal_evidence={"g1": [adopted]}, refused=[], next_action=None)
    row = view["goals"][0]["evidence"][0]
    assert row["digest"] == first.digest            # audit trail intact
    assert row["excerpt"] == "早读到的机制片段"
    assert row["full_text_cached"] is False         # honest: full text is gone


def test_same_page_for_two_goals_keeps_one_cache_entry():
    notebook = ResearchNotebook()
    notebook.record("https://example.org/a", "https://example.org/a", ROUND_ONE_BODY, ["g1"])
    notebook.record("https://example.org/a", "https://example.org/a", ROUND_ONE_BODY, ["g2"])
    assert len(notebook.bodies) == 1
    assert notebook.bodies["https://example.org/a"].goals == ["g1", "g2"]
