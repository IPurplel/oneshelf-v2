"""The nine books of the pinned commit: our key, the repository folder and file, and the titles search matches."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Book:
    key: str
    folder: str
    file: str  # the CSV with tashkeel: number, hadith[, commentary]
    title: str
    latin: str
    author: str

    @property
    def path(self) -> str:
        return f"{self.folder}/{self.file}"


def _book(key: str, folder: str, stem: str, title: str, latin: str, author: str) -> Book:
    # Musnad Ahmad has no commentary column, so its file name lacks "_mufassala"
    suffix = "" if key == "ahmad" else "_mufassala"
    return Book(key, folder, f"{stem}_ahadith_mushakkala{suffix}.utf8.csv", title, latin, author)


BOOKS: tuple[Book, ...] = (
    _book("bukhari", "Sahih_Al-Bukhari", "sahih_al-bukhari", "صحيح البخاري", "Sahih al-Bukhari",
          "محمد بن إسماعيل البخاري"),
    _book("muslim", "Sahih_Muslim", "sahih_muslim", "صحيح مسلم", "Sahih Muslim", "مسلم بن الحجاج"),
    _book("abudawud", "Sunan_Abu-Dawud", "sunan_abu-dawud", "سنن أبي داود", "Sunan Abu Dawud",
          "أبو داود السجستاني"),
    _book("tirmidhi", "Sunan_Al-Tirmidhi", "sunan_al-tirmidhi", "جامع الترمذي",
          "Jami al-Tirmidhi Sunan", "أبو عيسى الترمذي"),
    _book("nasai", "Sunan_Al-Nasai", "sunan_al-nasai", "سنن النسائي", "Sunan al-Nasai", "النسائي"),
    _book("ibnmajah", "Sunan_Ibn-Maja", "sunan_ibn-maja", "سنن ابن ماجه", "Sunan Ibn Majah", "ابن ماجه"),
    _book("malik", "Maliks_Muwataa", "maliks_muwataa", "موطأ مالك", "Muwatta Malik", "مالك بن أنس"),
    _book("ahmad", "Musnad_Ahmad_Ibn-Hanbal", "musnad_ahmad_ibn-hanbal", "مسند أحمد",
          "Musnad Ahmad ibn Hanbal", "أحمد بن حنبل"),
    _book("darimi", "Sunan_Al-Darimi", "sunan_al-darimi", "سنن الدارمي", "Sunan al-Darimi", "الدارمي"),
)  # fmt: skip
BY_KEY = {b.key: b for b in BOOKS}
