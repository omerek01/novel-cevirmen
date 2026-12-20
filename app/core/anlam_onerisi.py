"""Sözcüğün kitaptaki kullanım biçimleri ve anlam önerisi (tasarım
`docs/superpowers/specs/2026-12-20-sozluk-anlamlar-kosul-onerisi-design.md`).

Model kitaptan, kullanım BİÇİMİNE göre seçilmiş örneklere bakar: aynı sözcük artikelsiz bir ad
("fed them to Saint") ile "the Saint" unvanında farklı Türkçe ister. Biçim sınıflama sezgiseldir;
yanlış sınıflamanın bedeli en çok anlamsız bir örnek ya da boşa giden bir çağrıdır.
"""
from __future__ import annotations

import re
import sqlite3
from typing import Iterable

from . import cache, glossary

BICIMLER = ("yalın", "artikelli", "bileşik", "cümle başı", "küçük harf")
_BELIRTEC = (r"(?:a|an|the|this|that|these|those|every|another|any|no|each|some|such|his|her|their|its|our"
             r"|my|your|whose)")


def bicim(w: str, once: str, sonra: str, kelime: str) -> str:
    """Bir geçişin biçimi; `once`/`sonra` geçişin paragraf içindeki solu ve sağı."""
    if w[:1].islower() and kelime[:1].isupper():
        return "küçük harf"
    if re.match(r"[’']?s?\s+(?:of\s+)?[A-Z][a-z]", sonra) and not re.match(r"\s+(?:I|I'm|I’m)\b", sonra):
        return "bileşik"
    if re.search(rf"\b{_BELIRTEC}\s+(?:[a-z]+\s+)?$", once, re.IGNORECASE):
        return "artikelli"
    if re.search(r"(?:^|[.!?…:]\s+|[\"“‘’—]\s*)$", once):
        return "cümle başı"
    return "yalın"


def kapsayan_desenler(kaynaklar: Iterable[str], kelime: str) -> list[re.Pattern]:
    """`kelime`yi tam sözcük olarak içeren DAHA UZUN kayıtların desenleri, çoğuluyla birlikte
    ("Great Clans"). `translate._kayit_deseni` çoğulu tanımıyor; burada ayrıca çözülür."""
    ic = re.compile(rf"\b{re.escape(kelime)}\b", re.IGNORECASE)
    uzunlar = sorted({s for s in kaynaklar if s and s.casefold() != kelime.casefold() and ic.search(s)},
                     key=len, reverse=True)
    return [re.compile(rf"\b{re.escape(s)}(?:s|es)?\b", re.IGNORECASE) for s in uzunlar]


def gecisler(metin: str, kelime: str, kapsayan: list[re.Pattern]) -> list[tuple[str, str, int, int]]:
    """Bir bölüm metnindeki geçişler: (biçim, paragraf, baş, son). Uzun kaydın içi sayılmaz."""
    if kelime.lower() not in metin.lower():
        return []
    desen = re.compile(rf"\b{re.escape(kelime)}s?\b", re.IGNORECASE)
    out = []
    for p in metin.split("\n\n"):
        if not desen.search(p):
            continue
        kapali = [m.span() for k in kapsayan for m in k.finditer(p)]
        for m in desen.finditer(p):
            if any(a <= m.start() and m.end() <= b for a, b in kapali):
                continue
            out.append((bicim(m.group(), p[:m.start()], p[m.end():], kelime), p, m.start(), m.end()))
    return out


def cumle(p: str, i: int, n: int) -> str:
    """Geçişi taşıyan cümle; uzunsa geçişin çevresi."""
    bas = max(p.rfind(". ", 0, i), p.rfind("! ", 0, i), p.rfind("? ", 0, i), p.rfind("\n", 0, i))
    bas = 0 if bas < 0 else bas + 2
    son = min([x for x in (p.find(". ", i + n), p.find("! ", i + n), p.find("? ", i + n)) if x >= 0] or [len(p)])
    s = p[bas:son + 1].strip()
    if len(s) > 260:
        j = i - bas
        s = ("…" if j > 120 else "") + s[max(0, j - 120):j + n + 120] + "…"
    return s


def kitap_bolumleri(slug: str, son_bolum: int | None) -> list[tuple[int, str]]:
    """Önbellekteki İngilizce kaynaklar, bölüm sırasıyla; `son_bolum` okur konumu sınırıdır."""
    conn = cache._connect()
    try:
        sorgu = ("SELECT chapter_no, source_text FROM chapters WHERE book_slug = ? AND source_text IS NOT NULL "
                 "AND chapter_no IS NOT NULL")
        arg: list = [slug]
        if son_bolum is not None:
            sorgu += " AND chapter_no <= ?"
            arg.append(son_bolum)
        return [(no, metin) for no, metin in conn.execute(sorgu + " ORDER BY chapter_no", arg)]
    except sqlite3.Error:
        return []
    finally:
        conn.close()


def ornek_sec(slug: str, kaynak: str, son_bolum: int | None, adet: int = 6) -> list[dict]:
    """Biçim biçim örnek cümle: her biçimden sırayla ortanca, baştaki, sondaki, çeyrekteki geçiş."""
    kapsayan = kapsayan_desenler([r["source"] for r in glossary.get_glossary_rows(slug)], kaynak)
    kovalar: dict[str, list[tuple[int, str]]] = {}
    for no, metin in kitap_bolumleri(slug, son_bolum):
        for b, p, bas, son in gecisler(metin, kaynak, kapsayan):
            kovalar.setdefault(b, []).append((no, cumle(p, bas, son - bas)))
    secilen, gorulen = [], set()
    sira = [b for b in BICIMLER if b in kovalar]
    for tur in range(4):
        for b in sira:
            if len(secilen) >= adet:
                break
            v = kovalar[b]
            no, c = v[min([len(v) // 2, 0, len(v) - 1, len(v) // 4][tur], len(v) - 1)]
            if c in gorulen:
                continue
            gorulen.add(c)
            secilen.append({"bolum": no, "bicim": b, "metin": c})
    return secilen
