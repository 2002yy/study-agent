"""Observable dependence hints are not independent-source or truth claims."""
from src.tools.research_source_dependence import source_dependence_summary


def _read(index, body, *, url=None, links=(), **extra):
    url = url or f"https://example{index}.org/report"
    return {
        "name": "web_read",
        "arguments": {"url": url},
        "result": {"ok": True, "url": url, "read_id": f"R{index:02d}",
                   "read_usable": True, "content": body,
                   "links": [{"url": link} for link in links], **extra},
    }


def test_identical_reposts_and_same_document_windows_are_distinct_observations():
    body = "The instrument measured the physical quantity under controlled conditions. " * 20
    first = _read(1, body)
    second = _read(2, body.replace(" ", "  "))
    third = _read(3, body, url=first["result"]["url"])
    summary = source_dependence_summary([first, second, third])
    assert "3 reads, 2 document URLs, 2 hostnames" in summary
    assert "R01 / R02: identical stored bodies" in summary
    assert "R01 / R03:" not in summary
    assert "Counts do not measure independent sources" in summary


def test_substantial_shared_passages_and_mutual_links_are_hints():
    shared = "\n".join(
        f"Measurement {i}: " + "We independently observed this pattern under specified conditions with a carefully calibrated instrument and a separate control group."
        for i in range(5)
    )
    a = _read(1, shared + "\nFirst publisher adds an introduction.", links=["https://example2.org/report"])
    b = _read(2, shared + "\nSecond publisher supplies a different conclusion.", links=["https://example1.org/report"])
    summary = source_dependence_summary([a, b])
    assert "substantial shared long passages" in summary
    assert "observed links in both directions" in summary
    assert "check whether support is circular" in summary


def test_short_quotes_and_unrelated_sources_do_not_prove_independence():
    first = _read(1, "The same short quotation.")
    second = _read(2, "The same short quotation.")
    bad = _read(3, "x" * 1000, read_usable=False)
    cross = {**_read(4, "x" * 1000), "cross_task": True}
    candidate = {"name": "web_search", "result": {"results": [{"url": "https://example5.org"}]}}
    summary = source_dependence_summary([first, second, bad, cross, candidate])
    assert "2 reads, 2 document URLs" in summary
    assert "identical stored bodies" not in summary
    assert "independence is still unknown" in summary
    assert source_dependence_summary([first, bad, candidate]) == ""


def test_single_direction_link_and_bounded_review():
    first = _read(1, "An original account of the event.", links=["https://example2.org/report"])
    second = _read(2, "A separate description of the event.")
    third = _read(3, "A later account.")
    summary = source_dependence_summary([first, second, third], max_reads=2)
    assert "first read links to second" in summary
    assert "Review is bounded" in summary
    assert "R03" not in summary
