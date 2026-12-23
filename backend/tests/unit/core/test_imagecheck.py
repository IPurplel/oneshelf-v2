import statistics
import time
from pathlib import Path

import pytest
from PIL import Image

from oneshelf.core.imagecheck import check_image, full_decode_ok
from oneshelf.sources.base import SourceError

FX = Path(__file__).parents[2] / "fixtures" / "images"
MAX = 25 * 1024 * 1024


def rd(name: str) -> bytes:
    return (FX / name).read_bytes()


@pytest.mark.parametrize(
    ("name", "media"),
    [
        ("valid.jpg", "image/jpeg"),
        ("valid.png", "image/png"),
        ("valid.gif", "image/gif"),
        ("valid.webp", "image/webp"),
    ],
)
def test_accepts_known_formats_with_size(name: str, media: str) -> None:
    info = check_image(rd(name), max_bytes=MAX)
    assert info.media_type == media and (info.width, info.height) == (60, 90)


@pytest.mark.parametrize("name", ["sample.svg", "page.html", "sample.xml", "mismatch.png"])
def test_rejects_non_images_as_parse_error(name: str) -> None:
    with pytest.raises(SourceError) as e:
        check_image(rd(name), max_bytes=MAX)
    assert e.value.code == "parse_error"


def test_rejects_empty() -> None:
    with pytest.raises(SourceError) as e:
        check_image(b"", max_bytes=MAX)
    assert e.value.code == "parse_error"


@pytest.mark.parametrize("name", ["truncated.jpg", "truncated.png"])
def test_rejects_truncated(name: str) -> None:
    with pytest.raises(SourceError) as e:
        check_image(rd(name), max_bytes=MAX)
    assert e.value.code == "parse_error"


def test_rejects_truncated_webp_and_gif() -> None:
    for name in ("valid.webp", "valid.gif"):
        data = rd(name)
        with pytest.raises(SourceError) as e:
            check_image(data[:-3], max_bytes=MAX)
        assert e.value.code == "parse_error"


@pytest.mark.parametrize("name", ["bomb.png", "wide.png"])
def test_rejects_huge_declared_size(name: str) -> None:
    data = rd(name)
    assert len(data) < 200
    with pytest.raises(SourceError) as e:
        check_image(data, max_bytes=MAX)
    assert e.value.code == "too_large"


def test_rejects_over_max_bytes() -> None:
    with pytest.raises(SourceError) as e:
        check_image(rd("valid.png"), max_bytes=10)
    assert e.value.code == "too_large"


def test_never_decodes_or_verifies(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*a: object, **k: object) -> None:
        raise AssertionError("full decode on hot path")

    monkeypatch.setattr(Image.Image, "load", boom)
    monkeypatch.setattr(Image.Image, "verify", boom)
    check_image(rd("valid.jpg"), max_bytes=MAX)
    check_image(rd("valid.png"), max_bytes=MAX)


def test_big_jpeg_checks_fast() -> None:
    data = rd("big.jpg")
    info = check_image(data, max_bytes=MAX)
    assert (info.width, info.height) == (4000, 6000)
    samples = []
    for _ in range(20):
        t0 = time.perf_counter()
        check_image(data, max_bytes=MAX)
        samples.append(time.perf_counter() - t0)
    assert statistics.median(samples) < 0.005


def test_full_decode_ok_off_hot_path(tmp_path: Path) -> None:
    assert full_decode_ok(FX / "valid.png")
    assert not full_decode_ok(FX / "truncated.jpg")
    assert not full_decode_ok(tmp_path / "missing")


def test_check_image_does_not_touch_global_warning_state(monkeypatch: pytest.MonkeyPatch) -> None:
    """warnings.catch_warnings is not thread-safe; the hot path must not use it."""
    import types

    from oneshelf.core import imagecheck

    # the module sees a `warnings` with no catch_warnings: any use raises AttributeError
    monkeypatch.setattr(imagecheck, "warnings", types.SimpleNamespace())
    assert check_image(rd("valid.png"), max_bytes=MAX).media_type == "image/png"
    with pytest.raises(SourceError) as e:
        check_image(rd("bomb.png"), max_bytes=MAX)
    assert e.value.code == "too_large"


@pytest.mark.parametrize(
    ("width", "height"),
    [
        (1080, 40277),  # 3asq, Lookism ch. 618 (measured live 2026-12-22, 44 MP)
        (1080, 63461),  # 3asq, UnOrdinary (measured live 2026-12-22, 69 MP)
    ],
)
def test_accepts_long_webtoon_strips(width: int, height: int) -> None:
    import sys

    sys.path.insert(0, str(FX))
    from make_fixtures import crafted_png

    info = check_image(crafted_png(width, height), max_bytes=MAX)
    assert (info.width, info.height) == (width, height)


def test_cover_cap_admits_large_source_covers() -> None:
    # live 2026-12-23: a 3asq cover (6400x9188 JPEG, 5,874,369 bytes) was refused with 502 at the 5 MiB cap
    from oneshelf.settings import defaults

    assert defaults.COVER_MAX_BYTES >= 5_874_369
    data = rd("valid.jpg")
    padded = data[:-2] + b"\x00" * (5_874_369 - len(data)) + data[-2:]  # same header and trailer, real size
    assert check_image(padded, max_bytes=defaults.COVER_MAX_BYTES).media_type == "image/jpeg"
