"""Canlı veritabanının günlük yedeğini bu bilgisayara alır (kullanıcı kararı, 2026-12-23).

Windows Görev Zamanlayıcı ("Novel Cevirmen yedek") saatte bir çalıştırır. Son yedek 20 saatten
yeniyse hemen çıkar; sunucuya ulaşılamazsa (Tailscale kapalı) sonraki saatte yeniden dener.
TEK kopya tutulur, ama yenisi inip doğrulanmadan eskisi silinmez. Son denemenin sonucu
klasördeki `durum.txt` dosyasındadır. Kurulum ve geri yükleme: CLAUDE.md, "Günlük yedek".

kullanım: yedek_al.py <klasör> [--simdi]
"""
from __future__ import annotations

import ctypes
import os
import sqlite3
import subprocess
import sys
import time
from datetime import date, datetime
from pathlib import Path

SSH = r"C:\Program Files\Git\usr\bin\ssh.exe"  # Windows'un kendi ssh'i anahtar dosyasını reddediyor
SUNUCU = "OMEREK@novel-cevirmen"
# Canlı dosyayı `cp` ile kopyalamak WAL'daki son kayıtları kaçırıyor (ölçüldü); backup API kaçırmaz.
UZAK_BETIK = """set -e
cd ~/novel-cevirmen
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
nice -n 15 .venv/bin/python - "$T/y.db" <<'P'
import sqlite3, sys
kaynak = sqlite3.connect("file:cache/chapters.db?mode=ro", uri=True)
hedef = sqlite3.connect(sys.argv[1])
kaynak.backup(hedef)
hedef.close()
P
cat "$T/y.db"
"""
YENI_SAYILIR_SN = 20 * 3600
UYARI_GUN = 3
PENCERESIZ = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def sunucudan_al(hedef: Path) -> None:
    ev = Path.home() / ".ssh"
    with open(hedef, "wb") as f:
        sonuc = subprocess.run(
            [SSH, "-T", "-C", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
             "-o", f"UserKnownHostsFile={(ev / 'known_hosts').as_posix()}", "-o", "ConnectTimeout=12",
             "-o", "ServerAliveInterval=15", "-i", (ev / "novellink_aws").as_posix(), SUNUCU, "bash -s"],
            input=UZAK_BETIK.encode(), stdout=f, stderr=subprocess.PIPE, timeout=600, creationflags=PENCERESIZ)
    if sonuc.returncode:
        raise OSError(sonuc.stderr.decode("utf-8", "replace").strip()[-300:] or f"ssh çıkış {sonuc.returncode}")


def say(yol: Path) -> dict[str, int]:
    """Dosya sağlam bir kütüphaneyse satır sayıları; değilse sqlite3.Error."""
    c = sqlite3.connect(f"file:{yol.as_posix()}?immutable=1", uri=True)
    try:
        sonuc = c.execute("PRAGMA integrity_check").fetchone()[0]
        if sonuc != "ok":
            raise sqlite3.DatabaseError(sonuc)
        return {"bölüm": c.execute("SELECT COUNT(*) FROM chapters").fetchone()[0],
                "terim": c.execute("SELECT COUNT(*) FROM glossary").fetchone()[0]}
    finally:
        c.close()


def _son_yedek(klasor: Path) -> Path | None:
    return max(klasor.glob("chapters-????-??-??.db"), default=None)


def yedekle(klasor: Path, getir, bugun: date) -> str:
    """Yeni yedeği indir, doğrula, eskisinin yerine koy. Hata fırlatırsa eski yedek olduğu gibi durur."""
    onceki = _son_yedek(klasor)
    yeni = klasor / "iniyor.tmp"
    try:
        getir(yeni)
        with open(yeni, "rb+") as f:
            os.fsync(f.fileno())  # eskisi silinmeden diske insin: elektrik kesilirse ikisi birden gitmesin
        sayi = say(yeni)
        notu = ""
        if onceki:
            try:
                eski_sayi = say(onceki)
            except sqlite3.Error:
                eski_sayi = {}  # eskisi bozulmuş: sağlam olan yerine geçer
            if any(sayi[k] < n * 0.9 for k, n in eski_sayi.items()):
                # Tek kopya var: sunucuda veri kaybolduysa kayıplı hâl sağlam yedeği silmesin.
                saklanan = onceki.with_name(f"{onceki.stem}-saklandi.db")
                if not saklanan.exists():  # aynı gün ikinci küçülme ilk sağlam kopyayı ezmesin
                    onceki.replace(saklanan)
                notu = f" DİKKAT: önceki yedekten belirgin küçük ({eski_sayi}); eskisi {saklanan.name} adıyla saklandı."
        hedef = klasor / f"chapters-{bugun.isoformat()}.db"
        yeni.replace(hedef)
    finally:
        yeni.unlink(missing_ok=True)
    for p in klasor.glob("chapters-????-??-??.db"):
        if p != hedef:
            p.unlink()
    return f"{sayi['bölüm']} bölüm, {sayi['terim']} terim, {hedef.stat().st_size / 1048576:.0f} MB." + notu


def bildir(metin: str) -> None:
    """Uyarı penceresi, okur kapatana dek durur. Windows bildirimi DEĞİL: bu bilgisayarda bildirimler
    kapalı ve uyarı hiç görünmüyordu (ölçüldü, 2026-12-23)."""
    ctypes.windll.user32.MessageBoxW(None, metin, "Novel Çevirmen yedeği", 0x30 | 0x40000)  # uyarı, en üstte


def main(klasor: Path, simdi: bool = False) -> int:
    klasor.mkdir(parents=True, exist_ok=True)
    (klasor / ".gitignore").write_text("*\n")  # roman metni depoya girmesin
    son = _son_yedek(klasor)
    yas = time.time() - son.stat().st_mtime if son else None
    kod, uyarilar = 0, []
    if simdi or yas is None or not 0 <= yas < YENI_SAYILIR_SN:  # eksi yaş: saat ileriyken alınmış
        try:
            sonuc = "Alındı: " + yedekle(klasor, sunucudan_al, date.today())
        except (OSError, sqlite3.Error, subprocess.SubprocessError) as exc:
            sonuc, kod = f"ALINAMADI: {exc}", 1
            if yas is None:
                uyarilar.append("Henüz hiç yedek alınamadı. Tailscale açık mı?")
            elif yas >= UYARI_GUN * 86400:
                uyarilar.append(f"Son yedek {yas / 86400:.0f} gün önce alındı. Tailscale açık mı?")
        (klasor / "durum.txt").write_text(f"{datetime.now():%Y-%m-%d %H:%M} {sonuc}\n", encoding="utf-8")
    # Dosya durdukça hatırlatılır: pencere görev süresi dolunca okunmadan kapanabilir.
    uyarilar += [f"Sunucudaki kitaplık önceki yedeğe göre belirgin küçüldü. Sağlam eski yedek saklandı:\n{p}\n"
                 "Kitapları bilerek sildiysen bu dosyayı sil." for p in klasor.glob("*-saklandi.db")]
    uyarildi = klasor / "uyari.txt"  # pencere kapatılınca yazılır: aynı uyarı günde bir
    imza = f"{date.today()} " + " | ".join(uyarilar)
    if uyarilar and not (uyarildi.exists() and uyarildi.read_text(encoding="utf-8") == imza):
        bildir("\n\n".join(uyarilar))
        uyarildi.write_text(imza, encoding="utf-8")
    return kod


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sys.exit(main(Path(sys.argv[1]), "--simdi" in sys.argv[2:]))
