"""OpenAI ücretsiz günlük token kotasının YEREL sayacı (2026-12-18, kullanıcı kararı).

Veri paylaşım programı, Build seviyesi: günde 250 bin token (GPT-5.4, 5.2, 5.1 ORTAK) ve
2,5 milyon token (GPT-5.4 mini ve nano ORTAK); 00:00 UTC'de (03:00 TR) yenilenir. Kota
dolunca OpenAI HATA VERMEZ, FATURA keser: kotayı aşacak isteğin TAMAMI ücretlidir. Bu yüzden
her istekten ÖNCE en kötü durum (tahmini giriş + çıkış tavanı) bugünün sayacına ayrılır ve
sığmıyorsa istek ATILMAZ; yanıt gelince sayaç gerçek kullanıma çekilir. Sayaç yazılamazsa da
istek atılmaz: bir bölümü sıradaki modele bırakmak, ücretli bir istekten her zaman ucuzdur.

shortcut: aynı OpenAI kuruluşundan başka bir aracın harcadığı kota burada görünmez; %10 pay onu
karşılar. Başka bir araç bu kotayı düzenli kullanmaya başlarsa PAY düşürülmeli.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from . import db

# Grup -> günlük ücretsiz token (kullanıcının paneli, Build, 2026-12-18). Seviye yükselirse kota
# büyür ve buranın eski kalması yalnız temkinlidir; seviye düşerse BURASI da düşürülmeli.
KOTA = {"buyuk": 250_000, "kucuk": 2_500_000}
PAY = 0.9  # kotanın kullanılan kısmı; kalanı tahmin hatası ve görünmeyen kullanım içindir


def _baglan() -> sqlite3.Connection:
    conn = db.connect()
    conn.execute(
        "CREATE TABLE IF NOT EXISTS openai_kota ("
        " gun TEXT NOT NULL, grup TEXT NOT NULL, token INTEGER NOT NULL DEFAULT 0,"
        " PRIMARY KEY (gun, grup))"
    )
    return conn


def ayir(grup: str, token: int) -> str | None:
    """Bugünün (UTC) sayacına `token` ayırıp günü döndürür; sığmazsa ya da sayaç yazılamazsa
    None döner ve istek ATILMAZ."""
    sinir = int(KOTA[grup] * PAY)
    if token > sinir:
        return None
    gun = datetime.now(timezone.utc).date().isoformat()
    try:
        conn = _baglan()
        try:
            # Tek deyim: denetim ile ayırma bölünmez, eşzamanlı iki istek aynı boşluğu göremez.
            imlec = conn.execute(
                "INSERT INTO openai_kota (gun, grup, token) VALUES (?, ?, ?) "
                "ON CONFLICT(gun, grup) DO UPDATE SET token = token + excluded.token "
                "WHERE token + excluded.token <= ?",
                (gun, grup, token, sinir),
            )
            conn.commit()
            return gun if imlec.rowcount == 1 else None
        finally:
            conn.close()
    except sqlite3.Error:
        return None


def duzelt(gun: str, grup: str, fark: int) -> None:
    """Ayrılan payı gerçek kullanıma çeker (`fark` < 0 iadedir). Yazılamazsa sayaç ayrılan
    payda kalır; pay gerçek kullanımdan büyük tahmin edildiği için hata temkinli yöndedir."""
    try:
        conn = _baglan()
        try:
            conn.execute(
                "UPDATE openai_kota SET token = MAX(0, token + ?) WHERE gun = ? AND grup = ?",
                (fark, gun, grup),
            )
            conn.commit()
        finally:
            conn.close()
    except sqlite3.Error:
        pass
