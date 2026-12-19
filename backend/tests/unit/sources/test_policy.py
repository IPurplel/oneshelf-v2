from __future__ import annotations

import pytest

from oneshelf.sources.base import SourceError
from oneshelf.sources.policy import EgressPolicy

HOSTS = ("api.mangadex.org", "*.mangadex.network")


def policy(**kw: object) -> EgressPolicy:
    return EgressPolicy(HOSTS, **kw)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "url",
    [
        "http://api.mangadex.org/manga",
        "https://127.0.0.1/x",
        "https://[::1]/x",
        "https://user:pw@api.mangadex.org/x",
        "https://api.mangadex.org.evil.test/x",
        "https://evilapi.mangadex.org/x",
        "https://mangadex.network/x",  # apex is not matched by *.suffix
        "ftp://api.mangadex.org/x",
        "https://api.mangadex.org:8443/x",  # LATER 8: only the default https port
        "https://api.mangadex.org:80/x",
        "not a url",
    ],
)
def test_check_url_rejects(url: str) -> None:
    with pytest.raises(SourceError) as e:
        policy().check_url(url)
    assert e.value.code == "forbidden_host"


@pytest.mark.parametrize(
    "url",
    [
        "https://api.mangadex.org/manga?x=1",
        "https://abc.mangadex.network/data/x/1.png",
    ],
)
def test_check_url_accepts(url: str) -> None:
    assert str(policy().check_url(url)) == url


def test_host_allowed() -> None:
    p = policy()
    assert p.host_allowed("a.mangadex.network")
    assert not p.host_allowed("mangadex.network")


def resolver(*addrs: str, calls: list[str] | None = None):  # type: ignore[no-untyped-def]
    def fn(host: str, port: object, **kw: object) -> list[tuple[object, ...]]:
        if calls is not None:
            calls.append(host)
        return [(2, 1, 6, "", (a, 443)) for a in addrs]

    return fn


@pytest.mark.parametrize(
    "addr",
    ["10.0.0.5", "127.0.0.1", "169.254.169.254", "100.64.0.1", "192.168.1.1", "::1", "fe80::1", "fc00::1"],
)
def test_non_global_dns_answer_rejected(addr: str) -> None:
    with pytest.raises(SourceError) as e:
        policy(resolver=resolver("93.184.216.34", addr)).check_resolved("api.mangadex.org")
    assert e.value.code == "forbidden_host"


def test_public_answer_cached_for_ttl() -> None:
    calls: list[str] = []
    now = [0.0]
    p = policy(resolver=resolver("93.184.216.34", calls=calls), clock=lambda: now[0], dns_ttl_s=60)
    p.check_resolved("api.mangadex.org")
    p.check_resolved("api.mangadex.org")
    assert calls == ["api.mangadex.org"]
    now[0] = 61
    p.check_resolved("api.mangadex.org")
    assert len(calls) == 2


def test_failures_not_cached() -> None:
    calls: list[str] = []
    p = policy(resolver=resolver("10.0.0.1", calls=calls))
    for _ in range(2):
        with pytest.raises(SourceError):
            p.check_resolved("api.mangadex.org")
    assert len(calls) == 2


def test_resolution_error_is_unavailable() -> None:
    def boom(host: str, port: object, **kw: object) -> list[object]:
        raise OSError("nxdomain")

    with pytest.raises(SourceError) as e:
        policy(resolver=boom).check_resolved("api.mangadex.org")
    assert e.value.code == "unavailable"


def test_explicit_default_port_is_accepted() -> None:
    assert policy().check_url("https://api.mangadex.org:443/manga").host == "api.mangadex.org"
