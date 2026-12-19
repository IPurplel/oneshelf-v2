from oneshelf.core.text import normalize_key


def test_hamza_forms_unified() -> None:
    assert normalize_key("أحمد") == normalize_key("احمد") == normalize_key("إحمد") == normalize_key("آحمد")
    assert normalize_key("ٱلله") == normalize_key("الله")


def test_alef_maqsura_to_ya() -> None:
    assert normalize_key("مصطفى") == normalize_key("مصطفي")


def test_tashkeel_and_tatweel_stripped() -> None:
    assert normalize_key("مُحَمَّد") == "محمد"
    assert normalize_key("محـــمد") == "محمد"


def test_digits_to_ascii() -> None:
    assert normalize_key("فصل ١٢٣") == "فصل 123"
    assert normalize_key("ch ۴۵۶") == "ch 456"


def test_casefold_nfkc_and_whitespace() -> None:
    assert normalize_key("  Fake   MANGA\t\n x ") == "fake manga x"
    assert normalize_key("ＡＢＣ") == "abc"
    assert normalize_key("Straße") == "strasse"
