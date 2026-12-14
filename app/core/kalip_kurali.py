"""Kalıp kuralları: kaynakta bir kalıp geçince çeviride olması/olmaması gereken (deterministik).

Neden var (2026-12-14, kullanıcı kararı): bazı hatalar her bölümde aynı kalıpla dönüyor
("shook his head" -> "başını salladı", Türkçede onay okunur; shadow-slave 2165'te üç kez).
Model denetçisi bunları bir çalıştırmada bulup ötekinde kaçırıyordu. Kural iki yerde çalışır:
  * çeviri istemine, kalıp o bölümde geçiyorsa not olarak girer (hatayı baştan önler),
  * kalite katmanında ihlal eden paragraf doğrudan onarıma gider; onarım kurala uymazsa reddedilir.

Kural sayımı: kaynakta kalıp n kez geçiyorsa çeviride `gerekli` desenlerinden toplam en az
n eşleşme olmalı; `yasak` desenlerinden hiçbiri geçmemeli. Desenler büyük/küçük harf duyarsız.
`book_slug` NULL olan kural bütün kitaplarda geçerlidir.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time

from . import db

# İlk kurallar: canlıda ölçülen tekrarlayan hatalar (shadow-slave 2165, 2169).
BASLANGIC_KURALLARI = (
    {"desen": r"\b(?:shook|shakes|shake|shaking)\s+(?:his|her|their|my|your|its|one's)\s+heads?\b",
     "gerekli": [r"iki yana", r"sağa sola", r"hayır anlamında", r"olumsuz"],
     "yasak": [],
     "aciklama": "'shake one's head' başı İKİ YANA sallamaktır (hayır, olumsuzluk); yalın "
                 "'başını salladı' Türkçede onay okunur. Örnek: 'He shook his head.' -> "
                 "'Başını iki yana salladı.'"},
    {"desen": r"\bswallow(?:ed|s|ing)?\s+(?:a|his|her|their|the)\s+(?:laugh|chuckle|giggle)",
     "gerekli": [r"gül(?!ümse)", r"kahkaha", r"kıkır"],
     "yasak": [r"gülümse"],
     "aciklama": "'swallow a laugh' gülmesini/kahkahasını bastırmaktır; gülümseme (smile) değildir."},
    {"desen": r"\bout of nowhere\b",
     "gerekli": [],
     "yasak": [r"hiçbir yerden"],
     "aciklama": "'out of nowhere' = birdenbire, hiç yoktan, ansızın; 'hiçbir yerden' birebir çeviridir."},
)


def _kucuk(metin: str) -> str:
    return metin.replace("I", "ı").replace("İ", "i").lower()


def _connect() -> sqlite3.Connection:
    conn = db.connect()
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS kalip_kurali (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            book_slug TEXT, tur TEXT NOT NULL DEFAULT 'kural',
            desen TEXT NOT NULL, gerekli TEXT NOT NULL DEFAULT '[]', yasak TEXT NOT NULL DEFAULT '[]',
            aciklama TEXT NOT NULL DEFAULT '', ceviri TEXT, zaman REAL NOT NULL,
            etkin INTEGER NOT NULL DEFAULT 1
        )
        """
    )
    if not conn.execute("SELECT 1 FROM kalip_kurali LIMIT 1").fetchone():
        with conn:
            for k in BASLANGIC_KURALLARI:
                conn.execute(
                    "INSERT INTO kalip_kurali (book_slug, tur, desen, gerekli, yasak, aciklama, zaman)"
                    " VALUES (NULL, 'kural', ?, ?, ?, ?, ?)",
                    (k["desen"], json.dumps(k["gerekli"], ensure_ascii=False),
                     json.dumps(k["yasak"], ensure_ascii=False), k["aciklama"], time.time()))
    return conn


def kurallar(book_slug: str | None) -> list[dict]:
    """Kitapta geçerli etkin kurallar (genel + kitaba özel). Okuma hatası çeviriyi düşürmez."""
    try:
        conn = _connect()
    except sqlite3.Error:
        return []
    try:
        satirlar = conn.execute(
            "SELECT id, desen, gerekli, yasak, aciklama FROM kalip_kurali"
            " WHERE tur = 'kural' AND etkin = 1 AND (book_slug IS NULL OR book_slug = ?) ORDER BY id",
            (book_slug,)).fetchall()
    except sqlite3.Error:
        return []
    finally:
        conn.close()
    sonuc = []
    for i, desen, gerekli, yasak, aciklama in satirlar:
        try:
            sonuc.append({"id": i, "desen": re.compile(desen, re.IGNORECASE),
                          "gerekli": [re.compile(g, re.IGNORECASE) for g in json.loads(gerekli)],
                          "yasak": [re.compile(y, re.IGNORECASE) for y in json.loads(yasak)],
                          "aciklama": aciklama})
        except (re.error, ValueError):
            continue  # bozuk kural tek başına düşer, ötekiler çalışır
    return sonuc


def ihlaller(en: str, tr: str, kurallar_: list[dict]) -> list[str]:
    """Bu paragrafta çiğnenen kuralların açıklamaları (boşsa uyumlu)."""
    sorun = []
    tr_k = _kucuk(tr)
    for k in kurallar_:
        n = len(k["desen"].findall(en))
        if not n:
            continue
        eksik = k["gerekli"] and sum(len(g.findall(tr_k)) for g in k["gerekli"]) < n
        if eksik or any(y.search(tr_k) for y in k["yasak"]):
            sorun.append(k["aciklama"])
    return sorun


def istem_notu(en_paras: list[str], kurallar_: list[dict]) -> str:
    """Bu metinde geçen kalıpların çeviri talimatı; hiçbiri geçmiyorsa boş (istem değişmez)."""
    metin = "\n".join(en_paras)
    gecen = [k["aciklama"] for k in kurallar_ if k["desen"].search(metin)]
    if not gecen:
        return ""
    return "KALIP KURALLARI — bu metinde geçen kalıpları şöyle çevir:\n" + "\n".join(f"- {a}" for a in gecen)
