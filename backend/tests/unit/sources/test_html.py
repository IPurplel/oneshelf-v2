from __future__ import annotations

import json

import pytest

from oneshelf.sources import html as h
from oneshelf.sources.base import SourceError

HOSTS = ("3asq.online",)
BASE = "https://3asq.online/manga/x/"


def doc(markup: str):
    return h.parse(markup)


def test_text_collapses_whitespace_including_newlines_and_nbsp():
    d = doc("<p id=a>  مرحبا \n\t  بالعالم&nbsp; </p>")
    assert h.text(d.css_first("#a")) == "مرحبا بالعالم"


def test_text_of_missing_node_is_empty():
    assert h.text(None) == ""


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://3asq.online/a.jpg", "https://3asq.online/a.jpg"),
        ("  https://3asq.online/a.jpg\n", "https://3asq.online/a.jpg"),
        ("/wp-content/uploads/a.jpg", "https://3asq.online/wp-content/uploads/a.jpg"),
        ("b.jpg", "https://3asq.online/manga/x/b.jpg"),
        ("//3asq.online/a.jpg", "https://3asq.online/a.jpg"),
        ("http://3asq.online/a.jpg", None),
        ("https://evil.test/a.jpg", None),
        ("https://3asq.online.evil.test/a.jpg", None),
        ("javascript:alert(1)", None),
        ("data:image/png;base64,AAAA", None),
        ("", None),
        ("   ", None),
    ],
)
def test_attr_url_resolves_and_filters(raw: str, expected: str | None):
    d = doc("<img id=i>")
    node = d.css_first("#i")
    node.attrs["src"] = raw
    assert h.attr_url(node, "src", BASE, HOSTS) == expected


def test_attr_url_missing_attribute_or_node():
    d = doc("<img id=i>")
    assert h.attr_url(d.css_first("#i"), "src", BASE, HOSTS) is None
    assert h.attr_url(None, "src", BASE, HOSTS) is None


def test_attr_url_wildcard_host_suffix():
    d = doc("<img id=i>")
    node = d.css_first("#i")
    node.attrs["src"] = "https://cdn.example.org/a.jpg"
    assert h.attr_url(node, "src", BASE, ("*.example.org",)) == "https://cdn.example.org/a.jpg"
    assert h.attr_url(node, "src", BASE, ("example.org",)) is None


def test_og_reads_property_content():
    d = doc('<head><meta property="og:title" content=" عنوان "><meta property="og:image" content=""></head>')
    assert h.og(d, "og:title") == "عنوان"
    assert h.og(d, "og:image") is None
    assert h.og(d, "og:description") is None


def test_json_ld_finds_type_and_ignores_invalid_blocks():
    book = {"@type": "Book", "name": "ليالي"}
    markup = (
        '<script type="application/ld+json">{not json</script>'
        '<script type="application/ld+json">[1, 2]</script>'
        f'<script type="application/ld+json">{json.dumps(book)}</script>'
    )
    assert h.json_ld(doc(markup), "Book") == book
    assert h.json_ld(doc(markup), "Movie") is None


def test_json_ld_looks_into_graph_and_lists():
    data = {"@graph": [{"@type": "WebSite"}, {"@type": "Book", "name": "x"}]}
    markup = f'<script type="application/ld+json">{json.dumps(data)}</script>'
    assert h.json_ld(doc(markup), "Book") == {"@type": "Book", "name": "x"}


def test_json_ld_oversize_block_is_ignored():
    big = json.dumps({"@type": "Book", "name": "x" * 5000})
    markup = f'<script type="application/ld+json">{big}</script>'
    assert h.json_ld(doc(markup), "Book", max_bytes=1000) is None


def test_json_ld_never_executes_script_content():
    markup = '<script type="application/ld+json">__import__("os").system("true")</script>'
    assert h.json_ld(doc(markup), "Book") is None


def test_parse_refuses_oversize_input():
    with pytest.raises(SourceError) as e:
        h.parse("<p>" + "x" * 100 + "</p>", max_bytes=50)
    assert e.value.code == "too_large"


def test_normalize_title_arabic():
    # tatweel, diacritics, alef/yaa variants, case and spacing collapse to one comparable form
    assert h.normalize_title("  الْعَاشِـــق  ") == h.normalize_title("العاشق")
    assert h.normalize_title("أحمد") == h.normalize_title("احمد")
    assert h.normalize_title("Baki-Dou ") == h.normalize_title("baki-dou")
