"""The benchmark loads the real dispatcher without importing the LLM client."""
from pathlib import Path

from tools.benchmark_tool_dispatch import load_dispatch


def test_extracted_dispatcher_explicit_namespace_runs_parallel_group():
    source = (Path(__file__).resolve().parents[1] / "src/llm_client.py").read_text(
        encoding="utf-8"
    )
    dispatch = load_dispatch(source)
    prepared = [
        {"name": "web_read", "arguments": {"id": i}, "result": None}
        for i in range(4)
    ]
    cancelled = dispatch(
        prepared,
        execute_tool=lambda name, args: {"id": args["id"]},
        max_parallel=2,
        parallel_safe=lambda name, args: True,
        should_cancel=None,
        mark_stop=lambda reason: None,
        parallel_key=lambda name, args: str(args["id"]),
        max_parallel_per_key=1,
    )
    assert not cancelled
    assert [row["result"] for row in prepared] == [{"id": i} for i in range(4)]
