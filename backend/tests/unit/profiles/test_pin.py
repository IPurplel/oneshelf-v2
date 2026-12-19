import hmac

import pytest

from oneshelf.profiles import pin
from oneshelf.settings import defaults


@pytest.fixture(autouse=True)
def _fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "PIN_SCRYPT_LOG2_N", 10)


@pytest.mark.parametrize("raw", ["1234", "12345678", "0000", "٠١٢٣", "۱۲۳۴۵۶", "١٢٣٤٥٦٧٨"])
def test_normalize_accepts(raw: str) -> None:
    out = pin.normalize_pin(raw)
    assert out.isascii() and out.isdigit() and 4 <= len(out) <= 8


def test_arabic_and_persian_digits_map_to_ascii() -> None:
    assert pin.normalize_pin("١٢٣٤") == "1234"
    assert pin.normalize_pin("۱۲۳۴۵۶") == "123456"


@pytest.mark.parametrize("raw", ["123", "123456789", "12a4", "12 34", " 1234", "", "١٢٣", "12٣4x"])
def test_normalize_rejects_and_never_echoes(raw: str) -> None:
    with pytest.raises(ValueError) as e:
        pin.normalize_pin(raw)
    assert raw.strip() == "" or raw not in str(e.value)


def test_hash_format_and_salt() -> None:
    h = pin.hash_pin("4821")
    parts = h.split("$")
    assert parts[0] == "scrypt" and parts[1:4] == ["10", "8", "1"] and len(parts) == 6
    assert h != pin.hash_pin("4821")  # salted


def test_default_params_are_the_production_ones(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.undo()
    assert pin.hash_pin("4821").startswith("scrypt$15$8$1$")


def test_verify_true_false_and_garbage() -> None:
    h = pin.hash_pin("4821")
    assert pin.verify_pin("4821", h)
    assert not pin.verify_pin("4822", h)
    assert not pin.verify_pin("4821", "garbage")
    assert not pin.verify_pin("4821", "scrypt$x$y")


def test_verify_uses_compare_digest(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []
    real = hmac.compare_digest

    def spy(a: bytes, b: bytes) -> bool:
        calls.append(1)
        return real(a, b)

    monkeypatch.setattr(pin.hmac, "compare_digest", spy)
    pin.verify_pin("4821", pin.hash_pin("4821"))
    assert calls


def test_needs_rehash_after_parameter_change(monkeypatch: pytest.MonkeyPatch) -> None:
    h = pin.hash_pin("4821")
    assert not pin.needs_rehash(h)
    monkeypatch.setattr(defaults, "PIN_SCRYPT_LOG2_N", 11)
    assert pin.needs_rehash(h)
    assert pin.needs_rehash("garbage")
