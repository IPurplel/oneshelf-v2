"""O-12: Tapas ``read`` is not built until the owner chooses it (ARCHITECTURE 7.4). Deliberately no fixture that
enables ``tapas._READ_BUILT``: these tests run against the shipped default."""

from __future__ import annotations

import pytest

from oneshelf.sources import tapas
from oneshelf.sources.base import PageDescriptor, Priority, SourceError, Ticket
from tests.unit.sources.test_tapas import KEY, catalog_routes, make


def test_read_is_not_built_by_default():
    assert tapas._READ_BUILT is False


def test_read_is_not_advertised():
    a, _ = make("catalog")
    assert a.info.access_levels == ("link", "catalog")
    a2, _ = make("read")  # a stored "read" must not break startup; it behaves like catalog
    assert "pages" not in a2.info.capabilities
    assert a2.info.progressive_catalog is True


def test_read_level_fetches_no_pages_until_built():
    a, http = make("read", catalog_routes())
    units = a.list_units(KEY, "en").units
    assert units and {u.availability for u in units} == {"external"}
    n = len(http.calls)
    with pytest.raises(SourceError) as e:
        a.page_descriptor("3477", ticket=Ticket(Priority.VIEW))
    assert e.value.code == "capability"
    desc = PageDescriptor(unit_key="3477", version="v", quality="orig", items=("/c/x.jpg",), fetched_at="x")
    with pytest.raises(SourceError) as e:
        a.fetch_page("3477", desc, 0, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "capability"
    assert len(http.calls) == n
    assert all("/episode/" not in c.url for c in http.calls)
