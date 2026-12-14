"""Türkçe yazım şüphesi: hunspell + tr_TR sözlüğünde bulunmayan sözcükler (2026-12-14).

Ölçüm (shadow-slave, 12 bölüm, 8619 sözcük): 62 bilinmeyen sözcüğün yalnız 6-8'i gerçek hata
("ovdı", "sandukağa", "hiçbirleri"); kalanı sözlüğün tanımadığı doğru sözcükler ("gündönümü",
"olağandışı"). Bu yüzden sonuç doğrudan işaretlenmez: kalite denetçisine ve eski/yeni
karşılaştırmasına İPUCU olarak gider, kararı model verir.

Sistemde `hunspell` ve `hunspell-tr` paketi yoksa denetim sessizce kapalıdır.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess

SOZLUK = os.getenv("YAZIM_SOZLUGU", "/usr/share/hunspell/tr_TR")
_SAPKA = str.maketrans("âîûÂÎÛ", "aiuAIU")  # sözlük şapkalı yazımları tanımıyor
_EK = re.compile(r"['’][^\W\d_]+")          # "Sunny'nin" -> ek parçası ayrı sözcük sayılmasın
_SOZCUK = re.compile(r"[^\W\d_]+")


def acik() -> bool:
    return bool(shutil.which("hunspell")) and os.path.exists(SOZLUK + ".dic")


def supheler(paragraflar: list[str], kaynaklar: list[str], sozluk: dict | None = None) -> list[list[str]]:
    """Her paragraf için sözlükte bulunmayan sözcükler (kaynakta ve sözlük karşılıklarında geçenler hariç)."""
    bos = [[] for _ in paragraflar]
    if not paragraflar or not acik():
        return bos
    metinler = [_EK.sub("", p.translate(_SAPKA)) for p in paragraflar]
    try:
        cikti = subprocess.run(["hunspell", "-i", "utf-8", "-d", SOZLUK, "-l"],
                               input="\n".join(m.replace("\n", " ") for m in metinler),
                               capture_output=True, text=True, encoding="utf-8", timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return bos
    bilinmeyen = set(cikti.split())
    haric = {w.lower() for metin in list(kaynaklar) + list((sozluk or {}).values())
             for w in _SOZCUK.findall(metin)}
    return [sorted({w for w in _SOZCUK.findall(m) if w in bilinmeyen and w.lower() not in haric})
            for m in metinler]
