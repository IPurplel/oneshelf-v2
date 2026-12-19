from __future__ import annotations

from oneshelf.reader import prefetch
from oneshelf.reader.fetcher import UnitRef
from oneshelf.reader.prefetch import Job
from oneshelf.settings import defaults
from oneshelf.sources.base import PageDescriptor, Priority

U = UnitRef("u1", "fake", "fm-1", "orig")
V = UnitRef("u2", "fake", "fm-2a", "orig")
PDF = UnitRef("p1", "fake", "fp-1", "pdf", page_source="pdf")


def desc(n: int) -> PageDescriptor:
    return PageDescriptor("fm-1", "v1", "orig", tuple(f"p{i}" for i in range(n)), "now")


def pages(jobs: list[Job], prio: Priority, unit: UnitRef = U) -> list[int]:
    return [j.index for j in jobs if j.kind == "page" and j.priority == prio and j.unit == unit]  # type: ignore[misc]


def test_on_context_pages_and_epub() -> None:
    jobs = prefetch.on_context(U, "pages")
    assert [(j.kind, j.index, j.priority, j.then_pages) for j in jobs] == [
        ("descriptor", None, Priority.PREFETCH, tuple(range(defaults.CONTEXT_WARM_PAGES))),
    ]  # one descriptor job carries the warm pages (review M2)
    assert [(j.kind, j.index) for j in prefetch.on_context(U, "epub")] == [("book", 0)]
    assert prefetch.on_context(U, "external") == []
    assert [(j.kind, j.index) for j in prefetch.on_context(PDF, "pdf")] == [("book", None)]


def test_on_page_list_rest_of_chapter_ahead_then_next_unit() -> None:
    jobs = prefetch.on_page_list(U, desc(8), {0, 3}, V)
    assert pages(jobs, Priority.AHEAD) == [1, 2, 4, 5, 6, 7]  # reading order, cached pages skipped
    nxt = [j for j in jobs if j.unit == V]
    assert nxt[0].kind == "descriptor" and nxt[0].priority == Priority.PREFETCH
    assert pages(jobs, Priority.PREFETCH, V) == []  # the warm pages ride on the descriptor job
    assert nxt[0].then_pages == tuple(range(defaults.NEXT_UNIT_WARM_PAGES))
    assert all(j.origin == "u1" for j in jobs)


def test_on_page_list_without_next_unit_and_pdf_limit() -> None:
    assert all(j.unit == U for j in prefetch.on_page_list(U, desc(3), set(), None))
    long_pdf = PageDescriptor("fp-1", "v", "pdf1600", tuple(str(i) for i in range(100)), "now")
    jobs = prefetch.on_page_list(PDF, long_pdf, set(), None)
    assert pages(jobs, Priority.AHEAD, PDF) == list(range(defaults.PDF_AHEAD_PAGES))


def test_on_view_raises_neighbours_and_reorders_ahead() -> None:
    jobs = prefetch.on_view(U, desc(12), 5, set())
    assert pages(jobs, Priority.NEAR) == [6, 7, 8, 4]
    ahead = pages(jobs, Priority.AHEAD)
    assert ahead == [9, 10, 11, 0, 1, 2, 3]  # continue from k, the earlier pages last
    jobs = prefetch.on_view(U, desc(12), 5, {4, 6, 9})
    assert pages(jobs, Priority.NEAR) == [7, 8]
    assert 9 not in pages(jobs, Priority.AHEAD)


def test_on_view_edges() -> None:
    assert pages(prefetch.on_view(U, desc(4), 0, set()), Priority.NEAR) == [1, 2, 3]
    assert pages(prefetch.on_view(U, desc(4), 3, set()), Priority.NEAR) == [2]


def test_on_spine() -> None:
    assert [j.index for j in prefetch.on_spine(U, 0, 3)] == [1]
    assert [j.index for j in prefetch.on_spine(U, 2, 3)] == [1]
    assert sorted(j.index for j in prefetch.on_spine(U, 1, 5)) == [0, 2]  # type: ignore[type-var]
    assert all(j.priority == Priority.PREFETCH and j.kind == "spine" for j in prefetch.on_spine(U, 1, 5))
