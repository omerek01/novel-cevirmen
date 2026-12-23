"""İsim-koruyan İngilizce -> Türkçe çeviri.

Gemini + paragraf bazlı parçalama (chunk) + parçalar arası bağlam taşıma +
sözlük (glossary) ile tutarlı özel isim koruması.

Dayanıklılık: her parça için model yedek zinciri denenir; bir model geçici
olarak meşgulse (429/500/503) üstel geri-çekilmeyle birkaç kez denenir, sonra
sıradaki modele düşülür.
"""
from __future__ import annotations

import contextlib
import json
from types import SimpleNamespace
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError as _SureDoldu
from contextvars import ContextVar, copy_context
import uuid

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover — tzdata yoksa sabit UTC-8'e düşülür
    ZoneInfo = None  # type: ignore[assignment]

import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from . import api_durum, ceviri_asamalari, kalip_kurali, kullanim, openai_kota, yazim_denetimi
from . import settings as _ayarlar
from .glossary import fold_term
from .ceviri_dili import ROMAN_DILI

# Çeviri modeli zinciri — TEK MOTOR: GEMINI (2026-09-02, kullanıcı kararı).
#
# GEMINI DIŞI SAĞLAYICILAR ZİNCİRDEN ÇIKARILDI. Bir dönem OpenAI-uyumlu üç sağlayıcı
# (OpenRouter/minimax, Mistral, Groq/Cerebras kod desteği) zincirde duruyordu; gerekçe
# KOTAydı, kalite değil. Ölçüm tersini söyledi:
#   - minimax (2026-09-02): UZUNLUK ORANI medyanı 22 bölümde 0,949 ve 22'sinin 22'si
#     de 0,98'in ALTINDA — yani metni sistematik olarak KISALTIYOR. Hizalama ve
#     `sozluk_ihlalleri` ikilisi bunu göstermiyordu: onlar "terimi doğru yazdın mı"
#     diye sorar, "cümleyi eksiksiz kurdun mu" diye SORMAZ.
#   - mistral-medium (2026-08-30): gerçek bölümlerde cümle akıcılığı beklentiyi
#     karşılamadı; uzunluk oranı 0,914 ile ölçülenlerin en kötüsü.
#   - Groq: ücretsiz TPM 8.000, bu projenin girdisi tek başına 5.061 token → hepsi 413.
#   - Cerebras: ücretsiz bağlam 8.192 token → aynı duvar.
# Bakımı da bedavaya gelmiyordu: ikinci bir düşme kuralı, `:free` sonekinin sessizce
# paraya dönme riski (gerçek vaka: kıyas turları hesapta 0,05 $ yaktı) ve sağlayıcıya
# özel token tavanları. Kalite kazancı yoksa bu yükü taşımanın anlamı yok.
#
# Kotanın yerine gelen çözüm ANAHTAR HAVUZU (aşağıda): aynı zincir, birden çok Gemini
# anahtarı. Kota dolunca başka bir SAĞLAYICIYA değil, başka bir ANAHTARA geçilir —
# yani kaliteden ödün verilmeden kota genişler.
#
# Ölçüm geçmişi (gerçek bölüm metinleriyle):
#   gemini-3.6-flash       akıcılık EN İYİ; önbellekteki 76 bölümde uzunluk oranı
#                          medyanı 0,972 (ölçülenlerin en iyisi). Ücretsiz kotası dar.
#   gemini-3.5-flash       akıcılık iyi, kota geniş; 503'e meyilli → orta halka
#   gemini-3.5-flash-lite  EN HIZLI ve en dayanıklı ama SÖZLÜK KURALINA %24 oranında
#                          UYMUYOR (3.6-flash %0,7) → yalnız son çare
#   gemini-3.1-pro-preview / gemini-pro-latest  429 — ücretsiz katmanda YOK
#
# Not: ücretsiz katmanın model-başına RPD tablosu Google tarafından artık
# yayınlanmıyor (AI Studio > Rate limits'ten bakılır). Bu yüzden kotaya göre değil,
# 429'a DAYANIKLI tasarıma güveniyoruz: bir halka tükenirse önce sıradaki ANAHTAR,
# o da tükenirse sıradaki MODEL denenir.
#
# PARÇALAMA KALİTEYİ İYİLEŞTİRMİYOR (ölçüldü 2026-09-02): "bölümü 3'e bölsek model
# daha az atlar mı" hipotezi sınandı. Aynı model, aynı bölüm, üç parça: oran 0,922 →
# 0,912 (DÜŞTÜ), süre 51 → 76 sn, token ~1,8 kat (prompt'un %41-48'i sabit yük —
# sistem talimatı + sözlük her parçada YENİDEN gider). Parçalama yalnız dar bağlam
# pencerelerine sığmak için bir araçtır, kalite aracı değil.
#
# `gemini-3.5-flash-lite` ZİNCİRDEN ÇIKARILDI (2026-09-09, kullanıcı kararı).
# Ölçüm: sözlük kuralına uyumu zincirin EN KÖTÜsüydü — Shadow Slave'in
# önbelleğinde 3.6-flash 60 bölümde 5 ihlal, 3.5-flash 45 bölümde 1, lite ise
# 4 bölümde 30. Somut vaka: 109. bölümü lite çevirdi, `Saint -> Aziz` kaynakta
# 12 kez geçti ve 12'si de İngilizce kaldı. Son halka olması bunu daha da kötü
# yapıyordu: üst halkalar 429/503 ile elendiğinde okuma sessizce ORAYA iniyor,
# çeviri kalıcı önbelleğe yazılıyor ve bir daha denetlenmiyordu.
#
# Zincir bu yüzden bir dönem İKİ halkaydı. Daralan kapasitenin karşılığı anahtar
# tarafında ödendi: 503 ve 404 artık sıradaki ANAHTARI deniyor (eskiden modeli
# atlıyorlardı) ve istekler anahtarlar arasında DÖNÜŞÜMLÜ dağıtılıyor.
#
# ÜÇÜNCÜ HALKA `gemini-2.5-flash` (2026-09-15, kullanıcı kararı + arıza). Zincirin
# iki halkası da 3.x AİLESİNDENDİ ve o aile kullanıcının anahtarlarına 404 dönmeye
# başlayınca ayakta kalan hiçbir halka kalmadı — çeviri TÜMDEN durdu. 2.5 o gün
# çalışan tek modeldi ama YALNIZ seçilebilir listedeydi, yani ancak ayarı açıp elle
# seçen kullanıcı çeviri yapabildi.
#
# Ders: zincirin dayanıklılığı halka SAYISINDAN değil, halkaların BİRLİKTE
# ölmemesinden gelir. Aynı ailenin iki sürümü ortak bir kaderi paylaşıyor (aynı
# erişim politikası, yakın kota havuzları); farklı nesilden bir halka bunu kırar.
# 2.5 SONA konur, başa değil: ölçümde 3.6-flash hâlâ daha iyi (oran 0,972 / 0,932)
# ve 2.5'e ancak üst halkalar elendiğinde inilir, yani 3.x çalışırken davranış
# birebir eskisi gibi kalır. Künye rozeti fiilen çevireni yazdığı için inildiği
# gizlenmez. Kotası 3.x'ten AYRI olduğu için o gün de gerçek bir yedektir.
#
# Bu, zincire ÖLÇÜLMEMİŞ model koymama kuralının istisnası DEĞİL: 2.5 ölçüldü
# (2026-09-06, 3 gerçek bölüm — oran 0,932, hizalama 3/3, 3 bölümde 1 sözlük
# ihlali, ölçülenlerin en hızlısı). Ölçülmemiş olsaydı yine listede kalırdı.
#
# Bir dönem DÖRDÜNCÜ ve SON halka `z-ai/glm-5.3` vardı — GOOGLE DIŞI, NVIDIA
# üzerinden (2026-09-26). NVIDIA modeli 2026-10-28'de kaldırdı (istek 410 "end of
# life"); halka o günden beri sessizce atlanıyordu. 2026-12-11'de kullanıcı kararıyla
# çıkarıldı, yerine bir şey konmadı: zincir yine tek sağlayıcıya (Google) bağlı.
# Google dışı bir halka eklenecekse önce ÖLÇÜLÜR (bkz. NVIDIA bölümü).
#
# AÇIK YAPILANDIRMA (Faz 1I, 2026-10-07): birincil model ve yedekler ADIYLA durur;
# model adları çeviri mantığına dağılmaz. `DEFAULT_MODELS` adı geriye uyumluluk için
# korunur ve bu ikisinden TÜRER. Varsayılanı değiştirmek = yalnız
# `PRIMARY_TRANSLATION_MODEL` satırını değiştirmek (ölçüm ve kullanıcı kararıyla).
# Kullanıcının ayardaki seçimi (`zincir_kur`) birincilin ÖNÜNE geçer, yerini almaz.
PRIMARY_TRANSLATION_MODEL = "gemini-3.6-flash"
FALLBACK_TRANSLATION_MODELS = (
    "gemini-3.5-flash",
    "gemini-2.5-flash",
)
DEFAULT_MODELS = (PRIMARY_TRANSLATION_MODEL, *FALLBACK_TRANSLATION_MODELS)

# ---------------------------------------------------------------------------
# SEÇİLEBİLİR MODEL — okuyucudaki ayardan gelir (2026-09-02, kullanıcı isteği)
# ---------------------------------------------------------------------------
# Seçim zincirin YERİNİ ALMAZ, BAŞINA geçer (`zincir_kur`). Sebep dayanıklılık:
# ölçüldü ki 3.7 ve 3.8 bu projenin uzunluktaki isteklerini sık sık 503 ile
# reddediyor. Seçim "yalnız bunu kullan" diye yorumlansaydı, o modeli seçen
# kullanıcının okuması modelin kapasitesi daraldığı anda TÜMDEN dururdu. Seçim bir
# TERCİHTİR, kilit değil: tercih edilen model çeviremezse okuma alt halkalardan
# devam eder ve künye rozeti FİİLEN çevirenin adını yazar — yani "3.8 seçtim ama
# 3.6 çevirmiş" durumu kullanıcıdan gizlenmez.
#
# `etiket` okuyucuya çıkar, `not` ise ölçüm özetidir: kullanıcı seçerken neyin
# bedelini ödediğini görmeli. Ölçüm 2026-09-02, `scratch/gemini_kiyas.py`.
# ---------------------------------------------------------------------------
# CLAUDE — ÜCRETLİ ve YALNIZ AÇIKÇA SEÇİLİNCE (2026-09-02, kullanıcı kararı)
# ---------------------------------------------------------------------------
# Zincirin bugüne kadarki bütün halkaları ÜCRETSİZ. Claude ücretli, ve bu tek fark
# tasarımı belirliyor: Claude ASLA yedek halka olamaz. Sebep, bu projede bir kez
# ödenmiş bir ders — OpenRouter'ın `:free` soneki düştüğünde istek 200 dönüyor,
# çeviri çalışıyor, hiçbir hata görünmüyor, yalnız FATURA işliyordu. Sessizce paraya
# dönen bir arıza, gürültülü bir arızadan tehlikelidir.
#
# Bu yüzden `zincir_kur` Claude seçilince TEK HALKALI bir zincir kurar: Gemini'ye
# sessizce düşülmez (hangi modelin çevirdiği belirsiz kalmaz) ve tersi de olmaz —
# Gemini seçiliyken kota dolsa bile Claude'a ASLA inilmez, yani beklenmedik harcama
# yapısal olarak imkânsız.
#
# Fiyat ve ölçüm (`scratch/claude_maliyet.py`, gerçek prompt + gerçek bölümler):
# ortalama bölüm 8.284 giriş + 4.952 çıkış token. Çıkış tokenı girişin 5 katı
# fiyatta olduğu için maliyetin ~%75'i ÇIKIŞTAN gelir — prompt önbelleklemesi
# (girişin %58'i sabit yük) bu iş yükünde yalnız ~%13 kazandırır, o yüzden
# kurulmadı. Ölçmeden önce tam tersi bekleniyordu.
CLAUDE_ANAHTAR_ENVLERI = ("CLAUDE_API_KEY", "ANTHROPIC_API_KEY")
# `dusunme`: Claude'un "extended thinking" ayarı. KAPALI tutulur çünkü düşünme
# çıktısı da ÇIKIŞ tokenı olarak faturalanır ($5-10/M) ve çeviri mekanik bir iş —
# kazancı belirsiz, maliyeti düzenli. Sonnet 5'te `thinking` HİÇ verilmezse adaptif
# düşünme AÇIK gelir (varsayılan), yani açıkça kapatmak şart. Haiku 4.5 eski nesil:
# orada `disabled` göndermek yerine parametreyi hiç vermemek doğru yol.
CLAUDE_MODELLER = {
    "claude-haiku-4-5": {
        "etiket": "Haiku 4.5",
        "not": "ÜCRETLİ ~$0,033/bölüm. Hızlı ve ucuz Claude. Kalitesi ölçülmedi.",
        "dusunme": None,  # eski nesil: parametre verilmez
    },
    "claude-sonnet-5": {
        "etiket": "Sonnet 5",
        "not": "ÜCRETLİ ~$0,066/bölüm. Haiku'nun iki katı. Kalitesi ölçülmedi.",
        "dusunme": {"type": "disabled"},
    },
    # SONNET 5.6 (2026-12-22, kullanıcı isteği). Token fiyatı Sonnet 5 ile aynı ama düşünme
    # kapatılamaz (`disabled` 400 verir): Fable gibi `thinking` verilmez, efor en düşük.
    "claude-sonnet-5-6": {
        "etiket": "Sonnet 5.6",
        "not": "ÜCRETLİ ~$0,066+/bölüm (Sonnet 5 fiyatı, düşünme hariç). Kalitesi ölçülmedi.",
        "dusunme": None,
        "efor": "low",
    },
    # FABLE 5.2 (2026-11-21, kullanıcı isteği). Düşünme HEP AÇIK: `thinking`
    # verilmez (`disabled` 400). Derinliği yalnız `efor` belirler; düşünme de
    # $40/M çıkış tokenı, o yüzden en düşük düzey. Fiyat 8/40 $ (Sonnet 5'in 4 katı).
    "claude-fable-5-2": {
        "etiket": "Fable 5.2",
        "not": "ÜCRETLİ ~$0,26+/bölüm (Sonnet 5'in ~4 katı, düşünme hariç). "
               "Anthropic'in en yetenekli modeli. Kalitesi ölçülmedi.",
        "dusunme": None,
        "efor": "low",
    },
    # Yalnız KALİTE DENETİMİ seçimi (2026-12-14, kullanıcı isteği): aynı Sonnet 5, AWS
    # kredisinden, Bedrock'un Anthropic Messages ucundan. Çeviri listesinde yer almaz.
    "bedrock/anthropic.claude-sonnet-5": {
        "etiket": "Sonnet 5 (Bedrock)",
        "not": "ÜCRETLİ, AWS kredisinden 2/10 $ (1M token). Bedrock hesabında Anthropic "
               "erişimi açık olmalı.",
        "dusunme": {"type": "disabled"},
        "yalniz_kalite": True,
    },
    # ABONELİK (2026-12-22, kullanıcı isteği): API yerine sunucudaki Claude Code, kullanıcının
    # kendi Claude aboneliğiyle. API ücreti yok, planın kullanım limitinden düşer. Claude
    # kuralları aynen geçerli: yalnız seçilince çalışır, yedeği yoktur.
    "abonelik/claude-opus-5-6": {
        "etiket": "Opus 5.6 (abonelik)",
        "kisa": "Opus 5.6",
        "not": "API ücreti yok, Claude limitinden harcar. 3 bölüm okundu (kör değil): Gemma'dan "
               "belirgin iyi, Sonnet 5.6'ya yakın.",
        "abonelik": True,
    },
    "abonelik/claude-sonnet-5-6": {
        "etiket": "Sonnet 5.6 (abonelik)",
        "kisa": "Sonnet 5.6",
        "not": "API ücreti yok, Claude limitinden harcar.",
        "abonelik": True,
    },
    # Google AI Pro, sunucudaki Antigravity CLI (`agy`) ile (2026-12-22, kullanıcı isteği). Zincir
    # kuralı Claude aboneliğiyle aynı olduğu için bu tabloda. `agy`: `agy models` listesindeki ad.
    "abonelik/gemini-4-neon": {
        "etiket": "Gemini 4 Neon (abonelik)",
        "kisa": "Gemini 4 Neon",
        "not": "API ücreti yok, Google AI Pro kotasından harcar. Bir bölümde 72 sn sürdü.",
        "abonelik": True,
        "agy": "gemini-4-neon-medium",
    },
    "abonelik/gemini-helium": {
        "etiket": "Gemini Helium (abonelik)",
        "kisa": "Gemini Helium",
        "not": "API ücreti yok, Google AI Pro kotasından harcar. Bir bölümde 30 sn sürdü.",
        "abonelik": True,
        "agy": "gemini-helium-medium",
    },
}
ABONELIK_ONEKI = "abonelik/"
# `claude setup-token` çıktısı; adı Claude Code belirler. Bir yıl geçerli.
ABONELIK_ANAHTAR_ENVI = "CLAUDE_CODE_OAUTH_TOKEN"
ABONELIK_SURE_SN = 540


def abonelik_anahtari() -> str:
    return (os.getenv(ABONELIK_ANAHTAR_ENVI) or "").strip()


def _claude_modeli(model: str | None) -> bool:
    return bool(model) and model in CLAUDE_MODELLER


def claude_anahtari() -> str:
    """Claude anahtarı. İki ad da kabul edilir: `CLAUDE_API_KEY` kullanıcının bu
    projede yazdığı ad, `ANTHROPIC_API_KEY` ise SDK'nın kanonik adı — birini
    dayatmak, diğerini yazan kurulumu sessizce anahtarsız gösterirdi."""
    for ad in CLAUDE_ANAHTAR_ENVLERI:
        deger = (os.getenv(ad) or "").strip()
        if deger:
            return deger
    return ""


# ---------------------------------------------------------------------------
# NVIDIA (build.nvidia.com) — ÜCRETSİZ, GOOGLE DIŞI (2026-09-26)
# ---------------------------------------------------------------------------
# 2026-12-11'den beri zincirde DEĞİL, yalnız seçilince (Kimi): son halka glm-5.3'tü,
# NVIDIA onu 2026-10-28'de kaldırdı. Aşağıdaki ölçüm ve kurallar o halkanın kaydıdır.
# Kullanıcı kararı. 2026-09-02'de Gemini dışı sağlayıcılar KOTA gerekçesiyle
# girip KALİTE ölçümüyle çıkmıştı; bu halka tersine önce ölçüldü
# (`scratch/nvidia_kiyas.py`, 3 gerçek bölüm, tek geçiş, onarımsız):
#
#   model                  oran (medyan)  hizalama  ihlal  süre (medyan)
#   3.6-flash (önbellek)   0,996          3/3       0      ~40-60 sn
#   z-ai/glm-5.3           0,966          3/3       0      138 sn
#   moonshotai/kimi-k3     0,957          3/3       1      179 sn
#   nemotron-3-ultra       0,933          3/3       1      201 sn (düşünmeyi kısmıyor)
#
# deepseek-v4.1-flash 150 sn'de içerik üretmedi, gpt-oss-20b zaman aşımı,
# glm-5.3-flash 3 bölümün yalnız birini 300 sn'de çevirdi.
#
# Kazanç DAYANIKLILIK: zincirin öteki halkaları tek sağlayıcının (Google)
# kaderini paylaşıyor. Bedel HIZ — bölüm başına 2-3 dk; okumanın gövdesi
# prefetch'ten geldiği için çoğunlukla görünmez.
#
# Sürpriz fatura riski YAPISAL olarak yok: NVIDIA'nın ücretsiz katmanı kredi
# kartı bağlanmamış hesaptır ve sınır aşılınca 429 döner, ücrete dönmez
# (OpenRouter `:free` dersinin tersine). Kullanım şartı "geliştirme/test/
# değerlendirme"dir; kişisel kullanım, ama 7/24 trafik bu tanımın sınırında.
#
# Üç özel kural:
#   * Anahtar döngüsü YOK (tek anahtar) ve tekrar YOK: başarısız bir deneme
#     dakikalar sürebiliyor; toplu çeviri kendi tekrarını zaten yapıyor.
#   * `api_durum` kaydına GİRMEZ: kayıt Gemini ANAHTAR x model tablosudur,
#     NVIDIA çağrısı orada Gemini anahtarı #1'in satırına yazılırdı.
#   * Akışlı (stream) istek: akışsızda sunucu üretim boyunca tek bayt yollamıyor,
#     okuma zaman aşımı "yavaş üretim"i "kuyrukta bekleme"den ayıramıyordu.
NVIDIA_ANAHTAR_ENVLERI = ("NVIDIA_API_KEY",)
NVIDIA_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
# İki parça arasındaki en uzun sessizlik (düşünme / kuyruk) ve toplam tavan.
# Ölçümde en uzun başarılı bölüm 300 sn sürdü (glm-5.3-flash).
NVIDIA_OKUMA_ZAMAN_ASIMI_SN = 180.0
NVIDIA_TOPLAM_SURE_SN = 480.0
# `z-ai/glm-5.3` 2026-12-11'de çıkarıldı: NVIDIA 2026-10-28'de kaldırdı (410).
NVIDIA_MODELLER = {
    # Kullanıcı isteği (Wayfinder denemesi, 2026-12-08). Kısa yoklamada `low` kabul edildi
    # (69 düşünme tokeni); yoğun saatte NVIDIA 15 sn kuyrukta 503 veriyor.
    "moonshotai/kimi-k3.1-pro": {
        "etiket": "Kimi K3.1 Pro (NVIDIA)",
        "kisa": "Kimi K3.1 Pro",
        "not": "Ücretsiz, Google dışı, yavaş. Çeviri kalitesi ölçülmedi.",
        "dusunme": "low",
    },
    # Kullanıcı kararı (2026-12-17, ücretsiz model araştırması): NVIDIA'nın ücretsiz kataloğundaki
    # öteki büyük sohbet modelleri, aynı anahtarla. Yalnız seçilince; zincire girmez. Düşünme ayarı
    # 2026-12-17 tek cümle yoklamasıyla seçildi (her biri üç ayarla denendi, hepsi doğru çevirdi).
    "nvidia/nemotron-3-ultra-550b-a55b": {
        "etiket": "Nemotron 3 Ultra 550B (NVIDIA)",
        "kisa": "Nemotron 3 Ultra",
        "not": "Ücretsiz, NVIDIA'nın en büyük açık modeli (550B, MoE), yavaş. 2026-09 ölçümünde 3 bölümün "
               "3'ü hizalı, uzunluk oranı 0,933, bölüm ~200 sn. Düşünme kapalı. Çeviri kalitesi ölçülmedi.",
        # Varsayılanda 150 sn'de yanıt vermedi; `enable_thinking: false` 0 düşünme tokeni.
        "ek_govde": {"chat_template_kwargs": {"enable_thinking": False}},
    },
    "z-ai/glm-5.3-flash": {
        "etiket": "GLM-5.3 Flash (NVIDIA)",
        "kisa": "GLM-5.3 Flash",
        "not": "Ücretsiz, Z.ai'nin hızlı modeli. 2026-09 ölçümünde 3 bölümün yalnız 1'ini 300 sn'de "
               "çevirdi. Düşünme kapalı; yoğun saatte yavaş. Çeviri kalitesi ölçülmedi.",
        # `low` 0 düşünme tokeni verdi; `enable_thinking: false` etkisizdi (123 token).
        "dusunme": "low",
    },
    "stepfun-ai/step-5-preview": {
        "etiket": "Step 5 Preview (NVIDIA)",
        "kisa": "Step 5 Preview",
        # Düşünme kapatılamıyor: üç ayarda da tek cümleye ~150 düşünme tokeni.
        "not": "Ücretsiz, StepFun'un önizleme modeli, düşünmesi kapatılamıyor. Çeviri kalitesi ölçülmedi.",
    },
    "qwen/qwen4-35b-a3b": {
        "etiket": "Qwen4 35B A3B (NVIDIA)",
        "kisa": "Qwen4 35B",
        "not": "Ücretsiz, Alibaba'nın hızlı (MoE) modeli; OpenRouter'daki ücretli sürümün aynısı, "
               "düşünme kapalı. Çeviri kalitesi ölçülmedi.",
        "ek_govde": {"chat_template_kwargs": {"enable_thinking": False}},  # yoklamada 0 düşünme tokeni
    },
    "thinkingmachines/inkling-2-small": {
        "etiket": "Inkling 2 Small (NVIDIA)",
        "kisa": "Inkling 2 Small",
        # Düşünme kapatılamıyor: üç ayarda da tek cümleye ~80 düşünme tokeni.
        "not": "Ücretsiz, Thinking Machines'in küçük modeli, düşünmesi kapatılamıyor. Çeviri kalitesi ölçülmedi.",
    },
}


def _nvidia_modeli(model: str | None) -> bool:
    return bool(model) and model in NVIDIA_MODELLER


# ---------------------------------------------------------------------------
# SANDBASE (sandbase.ai) — ÜCRETSİZ, GOOGLE DIŞI, YALNIZ SEÇİLİNCE (2026-12-07)
# ---------------------------------------------------------------------------
# Kullanıcı isteği. OpenAI uyumlu toplayıcı; NVIDIA ile AYNI yoldan geçer
# (`_akisli_uret`): akışlı, tek anahtar, TEK deneme, `api_durum` kaydına
# girmez. `:free` modelin kartında fiyat 0/0 (2026-12-07). Seçim adındaki
# `sandbase/` öneki NVIDIA'daki aynı adlı modellerden ayırır; API'ye öneksiz gider.
# Çeviri kalitesi ÖLÇÜLMEDİ. Düşünme KAPALI (`thinking: disabled`, ölçümle): açıkken
# 2 cümlelik yoklama ~250 düşünme tokeni yaktı ve gerçek bölümün analiz adımı 480 sn
# tavanını aştı; NVIDIA üzerinden aynı model de 2026-09'da 150 sn'de içerik üretmemişti.
# `reasoning_effort`, `reasoning.enabled=false` ve `chat_template_kwargs` etkisizdi.
SANDBASE_ANAHTAR_ENVLERI = ("SANDBASE_API_KEY",)
SANDBASE_URL = "https://api.sandbase.ai/v1/chat/completions"
SANDBASE_ONEKI = "sandbase/"
SANDBASE_MODELLER = {
    "sandbase/deepseek/deepseek-v4.1-flash:free": {
        "etiket": "DeepSeek V4.1 Flash (SandBase)",
        "kisa": "DeepSeek 4.1 Flash",
        "not": "Ücretsiz, Google dışı. Çeviri kalitesi ölçülmedi.",
        "ek_govde": {"thinking": {"type": "disabled"}},
    },
}


def _sandbase_modeli(model: str | None) -> bool:
    return bool(model) and model in SANDBASE_MODELLER


# ---------------------------------------------------------------------------
# ORCAROUTER (orcarouter.ai) — ÜCRETSİZ, GOOGLE DIŞI, YALNIZ SEÇİLİNCE (2026-12-08)
# ---------------------------------------------------------------------------
# Kullanıcı isteği (kendisi deneyecek). SandBase gibi OpenAI uyumlu toplayıcı, aynı yol
# (`_akisli_uret`): akışlı, tek anahtar, TEK deneme. Kimlikler ve 0 fiyat OrcaRouter'ın
# açık `/v1/models` listesinden (2026-12-08). Akıl yürütme `none` (ölçümle): `low` ile tek
# paragraf ~3 dk sürdü (canlı, 2026-12-08), `none` ile kısa cümle 2,5 sn ve 0 düşünme tokeni.
# `reasoning: {effort}` biçimi yok sayılıyor, yalnız `reasoning_effort` işliyor. Ücretsiz
# katman: hesap GitHub bağlı olmalı; ödemesiz hesapta dakikada 10 / günde 50 istek (Hy4
# preview 50 / 250) ve açıklanmayan bir istem boyutu tavanı var. Kalite ÖLÇÜLMEDİ.
ORCA_ANAHTAR_ENVLERI = ("ORCAROUTER_API_KEY", "ORCA_API_KEY")
ORCA_URL = "https://api.orcarouter.ai/v1/chat/completions"
ORCA_ONEKI = "orca/"
ORCA_MODELLER = {
    "orca/tencent/hy4-preview-free": {
        "etiket": "Hy4 Preview (OrcaRouter)",
        "kisa": "Hy4 Preview",
        "not": "Ücretsiz, Google dışı, Tencent. Çeviri kalitesi ölçülmedi.",
        "dusunme": "none",
    },
    "orca/tencent/hy3-free": {
        "etiket": "Hy3 (OrcaRouter)",
        "kisa": "Hy3",
        "not": "Ücretsiz, Google dışı, Tencent. Çeviri kalitesi ölçülmedi.",
        "dusunme": "none",
    },
}


def _orca_modeli(model: str | None) -> bool:
    return bool(model) and model in ORCA_MODELLER


# ---------------------------------------------------------------------------
# COHERE (cohere.com) — ÜCRETSİZ DENEME ANAHTARI, GOOGLE DIŞI, YALNIZ SEÇİLİNCE (2026-12-08)
# ---------------------------------------------------------------------------
# Kullanıcı isteği (Wayfinder denemesi). Command A Translate çeviriye özel, Türkçe dahil 23 dil.
# Deneme anahtarı: ayda 1.000 çağrı, dakikada 20 (docs.cohere.com/docs/rate-limits). OpenAI
# uyumluluk ucu, aynı akışlı yol. Bağlam 8K giriş + 8K çıkış: çıkış tavanı 8000'e kısılır;
# giriş taşarsa 4xx gelir ve sıradaki modele düşülür. Çeviri kalitesi ÖLÇÜLMEDİ.
COHERE_ANAHTAR_ENVLERI = ("COHERE_API_KEY", "CO_API_KEY")
COHERE_URL = "https://api.cohere.ai/compatibility/v1/chat/completions"
COHERE_ONEKI = "cohere/"
COHERE_MODELLER = {
    "cohere/command-a-translate-08-2025": {
        "etiket": "Command A Translate (Cohere)",
        "kisa": "Command A Translate",
        "not": "Ücretsiz deneme anahtarı (ayda 1.000 çağrı), çeviriye özel. Çeviri kalitesi ölçülmedi.",
        "ek_govde": {"max_tokens": 8000},
    },
    # Kullanıcı isteği (2026-12-08). Genel model (218B MoE, 48 dil, 128K/64K); deneme anahtarında
    # Translate ile aynı aylık 1.000 çağrıyı paylaşır. `reasoning_effort: none` bu modelde 422
    # veriyor (yoklama 2026-12-08); alansız istek düşünmeden doğrudan yanıt döndü.
    "cohere/command-a-plus-05-2026": {
        "etiket": "Command A+ (Cohere)",
        "kisa": "Command A+",
        "not": "Ücretsiz deneme anahtarı (Translate ile ortak ayda 1.000 çağrı), genel model. Çeviri kalitesi ölçülmedi.",
    },
}


def _cohere_modeli(model: str | None) -> bool:
    return bool(model) and model in COHERE_MODELLER


# ---------------------------------------------------------------------------
# EXPERIENTIAL LABS (experientiallabs.ai) — ÜCRETSİZ PLAN, GOOGLE DIŞI, YALNIZ SEÇİLİNCE (2026-12-08)
# ---------------------------------------------------------------------------
# Kullanıcı kararı (Wayfinder adayı). Ücretsiz plan: günde 1M token (GPT-6 Luna ve DeepSeek V4.1
# Flash ortak), dakikada 10 istek, 00:00 UTC'de sıfırlanır, aşınca 429. Kart doğrulaması ister.
# BEDELİ VERİ: ücretsiz planda istem ve çıktı saklanır, kimliksizleştirilip eğitimde kullanılır
# ve üçüncü kişilere lisanslanabilir (experientiallabs.ai/privacy); kullanıcı bunu kabul etti.
# Ağ geçidi OpenAI uyumlu, aynı akışlı yol. Düşünme sağlayıcı varsayılanında: geçit
# reasoning_effort ve örnekleme ayarlarını henüz iletmiyor. Çeviri kalitesi ÖLÇÜLMEDİ.
EXPLABS_ANAHTAR_ENVLERI = ("EXPLABS_API_KEY", "XPL_API_KEY")
EXPLABS_URL = "https://api.experientiallabs.ai/v1/chat/completions"
EXPLABS_ONEKI = "explabs/"
EXPLABS_MODELLER = {
    # `:free` sonekli adlar ücretsiz plandakilerdir; soneksiz `gpt-6-luna` ($0,10/$0,50) ve
    # `deepseek-v4.1-flash` ($0,30/$1,20) ÜCRETLİ kayıtlardır (/v1/models, 2026-12-08).
    "explabs/gpt-6-luna:free": {
        "etiket": "GPT-6 Luna (Experiential Labs)",
        "kisa": "GPT-6 Luna",
        "not": "Ücretsiz plan (günde 1M token), OpenAI'ın verimli modeli; veriler eğitimde kullanılır. "
               "Çeviri kalitesi ölçülmedi.",
    },
    # Aynı ücretsiz kota. Tarihli 1017 ve 1214'ün ücretsiz sürümleri bu hesaba KAPALI (2026-12-18
    # yoklaması: 403 "offered to a selected audience that doesn't include your organization");
    # 1017 bu yüzden kaldırıldı. Açık olan 1214'ün sansürsüz kopyası (kullanıcı kararı): yoklamada
    # 200, `reasoning_effort: none` ile 0 düşünme tokeni, `cost` 0.
    "explabs/deepseek-v4.1-flash-1214-uncensored:free": {
        "etiket": "DeepSeek V4.1 Flash 1214 sansürsüz (Experiential Labs)",
        "kisa": "DeepSeek V4.1 Flash 1214 sansürsüz",
        "not": "Ücretsiz plan (Luna ile ortak günde 1M token), düşünme kapalı; 1214'ün sansürsüz "
               "kopyası. Çeviri kalitesi ölçülmedi.",
        "dusunme": "none",
    },
}


def _explabs_modeli(model: str | None) -> bool:
    return bool(model) and model in EXPLABS_MODELLER


# ---------------------------------------------------------------------------
# CLOUDFLARE WORKERS AI — ÜCRETSİZ GÜNLÜK KOTA, GOOGLE DIŞI, YALNIZ SEÇİLİNCE (2026-12-17)
# ---------------------------------------------------------------------------
# Kullanıcı kararı. Ücretsiz plan: günde 10.000 Neuron, bütün modellerde ORTAK, 00:00 UTC'de
# (03:00 TR) sıfırlanır; metin üretiminde dakikada 300 istek. Neuron = girdi + çıktı tokeni x
# modelin milyon token fiyatı (1.000 Neuron = 0,011 $). Kota bitince 429 + iç kod 3036 döner ve
# ücrete DÖNMEZ (ücretsiz planda fatura yok); 429 + 3040 ise geçici kapasite. Ücretli plan
# isteyen modeller (Kimi, GLM-5.x, DeepSeek V4) ücretsiz hesapta 403 verir: listeye girmezler.
# Workers AI içeriği eğitimde kullanmaz, standart istekte saklamaz (platform/data-usage).
# Uç hesaba özgüdür: hesap kimliği URL'dedir. Çeviri kalitesi ÖLÇÜLMEDİ.
# Yoklama (2026-12-17, tek cümle): akış + JSON kipi + `include_usage` çalışıyor, kullanımda
# `neurons` alanı geliyor. İki model de varsayılanda düşünüyor; `reasoning_effort` kapatmıyor
# (Qwen "none"a 400, Gemma yok sayıyor), `enable_thinking: false` kapatıyor: çıktı 105 -> 22
# token, Neuron ~4 kat az. Düşünmesiz gönderilir. `@cf/cloudflare/clef-2` sohbet modeli
# DEĞİL ("model, state, questions" ister, 400): çeviriye konmaz.
CLOUDFLARE_ANAHTAR_ENVLERI = ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_API_KEY", "CF_API_TOKEN")
CLOUDFLARE_HESAP_ENVLERI = ("CLOUDFLARE_ACCOUNT_ID", "CF_ACCOUNT_ID")
CLOUDFLARE_URL = "https://api.cloudflare.com/client/v4/accounts/{hesap}/ai/v1/chat/completions"
CLOUDFLARE_ONEKI = "cloudflare/"
_CLOUDFLARE_DUSUNMESIZ = {"chat_template_kwargs": {"enable_thinking": False}}
CLOUDFLARE_MODELLER = {
    "cloudflare/qwen3.8-27b": {
        "api_model": "@cf/qwen/qwen3.8-27b",
        "etiket": "Qwen 3.8 27B (Cloudflare)",
        "kisa": "Qwen 3.8 27B",
        "not": "Ücretsiz günlük kota, düşünme kapalı; çıktısı pahalı, kota tek başına ~11 bölüme "
               "yeter. Çeviri kalitesi ölçülmedi.",
        "ek_govde": _CLOUDFLARE_DUSUNMESIZ,
    },
    "cloudflare/gemma-4-26b-a4b-it": {
        "api_model": "@cf/google/gemma-4-26b-a4b-it",
        "etiket": "Gemma 4 26B (Cloudflare)",
        "kisa": "Gemma 4 26B",
        "not": "Ücretsiz günlük kota (~88 bölüm), düşünme kapalı; Google ve OpenRouter'dan ayrı "
               "havuz. Çeviri kalitesi ölçülmedi.",
        "ek_govde": _CLOUDFLARE_DUSUNMESIZ,
    },
}


def _cloudflare_modeli(model: str | None) -> bool:
    return bool(model) and model in CLOUDFLARE_MODELLER


# ---------------------------------------------------------------------------
# OPENAI — VERİ PAYLAŞIMI KARŞILIĞI ÜCRETSİZ GÜNLÜK TOKEN, YALNIZ SEÇİLİNCE (2026-12-18)
# ---------------------------------------------------------------------------
# Kullanıcı kararı. Hesap veri paylaşımına kayıtlı (Build): GPT-5.4/5.2/5.1 günde 250 bin,
# GPT-5.4 mini/nano günde 2,5 milyon token, grup içinde ORTAK, 00:00 UTC'de yenilenir. Liste
# kullanıcının panelinden: yardım makalesindeki gpt-6.x/5.6/5.5 panelde YOK, ücretli sayılır;
# panelde olup kapanmış modeller (gpt-5, o1, o3...) ve Ocak 2027'de kapanan gpt-4.1/4o girmedi.
# ÜCRETE DÜŞMEMEK İÇİN: (1) yalnız bu sözlükteki adlar OpenAI'ye gider; (2) kota dolunca OpenAI
# hata vermez, fatura keser: her istekten önce `openai_kota` en kötü durumu ayırır, sığmıyorsa
# istek atılmaz ve sıradaki (ücretsiz) modele düşülür; (3) `service_tier` "default" (standart
# işlem; priority/flex'in ücretsiz kapsamı belirsiz); (4) araç (tool) gönderilmez, programın
# dışındadır. Düşünme "none" (beşinde de varsayılan): düşünme tokenı yok, kota daha çok bölüme
# yeter. Anahtar adı bilerek `OPENAI_API_KEY` DEĞİL: kabukta başka bir aracın ücretli anahtarı
# durabilir ve sessizce o kullanılırdı. Çeviri kalitesi ÖLÇÜLMEDİ.
OPENAI_ANAHTAR_ENVLERI = ("NOVELLINK_OPENAI_API_KEY",)
OPENAI_URL = "https://api.openai.com/v1/chat/completions"
OPENAI_ONEKI = "openai/"
_OPENAI_KOTA_NOTU = {
    "buyuk": "Ücretsiz günlük kota: 250 bin token, GPT-5.4, 5.2 ve 5.1 ortak (~25 bölüm)",
    "kucuk": "Ücretsiz günlük kota: 2,5 milyon token, GPT-5.4 mini ve nano ortak (~250 bölüm)",
}
OPENAI_MODELLER = {
    f"openai/{api}": {
        "etiket": f"{kisa} (OpenAI)",
        "kisa": kisa,
        "kota": kota,
        "dusunme": "none",
        "ek_govde": {"service_tier": "default"},
        "not": f"{_OPENAI_KOTA_NOTU[kota]}; düşünme kapalı. Kota dolmadan durur, ücrete düşmez."
               + (f" {kapanis} kapanıyor." if kapanis else "") + " Çeviri kalitesi ölçülmedi.",
    }
    for api, kisa, kota, kapanis in (
        ("gpt-5.4", "GPT-5.4", "buyuk", ""),
        ("gpt-5.2", "GPT-5.2", "buyuk", ""),
        ("gpt-5.1", "GPT-5.1", "buyuk", "1 Nisan 2027'de"),
        ("gpt-5.4-mini", "GPT-5.4 mini", "kucuk", ""),
        ("gpt-5.4-nano", "GPT-5.4 nano", "kucuk", "1 Nisan 2027'de"),
    )
}


def _openai_modeli(model: str | None) -> bool:
    return bool(model) and model in OPENAI_MODELLER


# ---------------------------------------------------------------------------
# OPENROUTER — YALNIZ `:free` MODELLER, GOOGLE DIŞI GEÇİT, YALNIZ SEÇİLİNCE (2026-12-11)
# ---------------------------------------------------------------------------
# Kullanıcı isteği: Gemma 4 31B'nin OpenRouter üzerinden ücretsiz sürümü (Gemini API'deki
# `gemma-4-31b-it`ten ayrı kota). 2026-09-02'de OpenRouter, `:free` soneki düşünce isteğin
# 200 dönüp sessizce FATURA işlemesi yüzünden kaldırılmıştı; geri dönüşte iki yapısal kilit:
# (1) `:free` ile bitmeyen model adı istek ATILMADAN reddedilir (`_akisli_uret`), (2) her
# isteğe `provider.max_price` 0 konur: OpenRouter ücretli bir sağlayıcıya yönlendirmez.
# Düşünme kullanıcı kararıyla KAPALI (`reasoning.enabled: false`). Ücretsiz sınır: dakikada
# 20, kredisiz hesapta günde 50 istek. Çeviri kalitesi ÖLÇÜLMEDİ.
OPENROUTER_ANAHTAR_ENVLERI = ("OPENROUTER_API_KEY",)
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
OPENROUTER_ONEKI = "openrouter/"
OPENROUTER_MODELLER = {
    "openrouter/google/gemma-4-31b-it:free": {
        "etiket": "Gemma 4 31B (OpenRouter)",
        "kisa": "Gemma 4 31B",
        "not": "Ücretsiz (günde 50 istek), Google'ın açık modeli, düşünme kapalı. Çeviri kalitesi ölçülmedi.",
        # Ücretsiz Gemma'yı yalnız Google AI Studio sunuyor ve sık "temporarily rate-limited
        # upstream" (429) diyor; 2155 aynı dakikalarda çevrildi. Kısa aralıklı 3 deneme.
        "tekrar": 3,
        "ek_govde": {
            "reasoning": {"enabled": False, "exclude": True},
            "provider": {"max_price": {"prompt": 0, "completion": 0}},
        },
    },
    # Gemma 4 26B A4B (2026-12-11, kullanıcı isteği): 26B parametre, adım başına 4B çalışır
    # (MoE) — 31B'den hızlı beklenir. Aynı ücretsiz kilitler, düşünme kapalı.
    "openrouter/google/gemma-4-26b-a4b-it:free": {
        "etiket": "Gemma 4 26B (OpenRouter)",
        "kisa": "Gemma 4 26B",
        "not": "Ücretsiz, Google'ın açık modelinin hızlı (MoE) sürümü, düşünme kapalı. Çeviri kalitesi ölçülmedi.",
        "tekrar": 3,
        "ek_govde": {
            "reasoning": {"enabled": False, "exclude": True},
            "provider": {"max_price": {"prompt": 0, "completion": 0}},
        },
    },
    # Muse Ember 1.1 (Meta, 2026-12-15, kullanıcı isteği). Düşünme bu uçta KAPATILAMIYOR
    # ("Reasoning is mandatory", 400); `low` ile kısa cümle 3,9 sn (`minimal` 1,4 sn, daha
    # kaba karşılık). Meta kendi API'sinde ücretsizliği 15 Aralık'ta bitiriyor; OpenRouter
    # `:free` için bitiş tarihi yazmıyor. `max_price` 0: ücretli olursa istek reddedilir.
    "openrouter/meta/muse-ember-1.1:free": {
        "etiket": "Muse Ember 1.1 (OpenRouter)",
        "kisa": "Muse Ember 1.1",
        "not": "Ücretsiz (süresi belirsiz), Meta'nın hızlı modeli, düşünme düşük. Çeviri kalitesi ölçülmedi.",
        "tekrar": 3,
        "ek_govde": {
            "reasoning": {"effort": "low", "exclude": True},
            "provider": {"max_price": {"prompt": 0, "completion": 0}},
        },
    },
    # GLM-5.3 (Z.ai, 2026-12-15, kullanıcı isteği: kalite denetimi için). 2026-09 ölçümünde
    # (NVIDIA üzerinden, 3 bölüm) sıfır ihlal ve kalıntı, hizalama 3/3, bölüm ~138 sn. Düşünme
    # kapatılamıyor (400), `low`. Eklendiği gün ücretsiz sürümün tek sağlayıcısı (Decart) 5 yoklamanın
    # 4'ünde 429 "rate-limited upstream" verdi: denetimde düşerse sıradaki halka (çeviri zinciri) sürer.
    "openrouter/z-ai/glm-5.3:free": {
        "etiket": "GLM-5.3 (OpenRouter)",
        "kisa": "GLM-5.3",
        "not": "Ücretsiz, Z.ai'nin büyük düşünen modeli, yavaş; ücretsiz havuzu sık meşgul (429). "
               "Kalite denetiminde ölçülmedi.",
        "tekrar": 3,
        "ek_govde": {
            "reasoning": {"effort": "low", "exclude": True},
            "provider": {"max_price": {"prompt": 0, "completion": 0}},
        },
    },
    # Nemotron 3 Ultra (2026-12-17, kullanıcı kararı): NVIDIA kaydındakinden ayrı ücretsiz kota.
    "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free": {
        "etiket": "Nemotron 3 Ultra 550B (OpenRouter)",
        "kisa": "Nemotron 3 Ultra",
        "not": "Ücretsiz (günde 50 istek), NVIDIA'nın en büyük açık modeli, düşünme kapalı. "
               "Çeviri kalitesi ölçülmedi.",
        "tekrar": 3,
        "ek_govde": {
            # 2026-12-17 yoklaması: kapalıyken 0 düşünme tokeni, 1,4 sn.
            "reasoning": {"enabled": False, "exclude": True},
            "provider": {"max_price": {"prompt": 0, "completion": 0}},
        },
    },
    # INTELLECT-4 (Prime Intellect, 2026-12-19, kullanıcı isteği). Ücretsiz sürümün tek sağlayıcısı
    # Prime Intellect (mxfp8). Düşünme kapatılamıyor (400); `minimal` kısa cümlede 3 düşünme tokeni,
    # 1,6 sn. İlk yoklama 429 "rate-limited upstream" aldı, bir dakika sonra geçti.
    "openrouter/prime-intellect/intellect-4:free": {
        "etiket": "INTELLECT-4 (OpenRouter)",
        "kisa": "INTELLECT-4",
        "not": "Ücretsiz (günde 50 istek), Prime Intellect'in modeli, düşünme en düşük (minimal); "
               "ücretsiz havuzu zaman zaman meşgul (429). Çeviri kalitesi ölçülmedi.",
        "tekrar": 3,
        "ek_govde": {
            "reasoning": {"effort": "minimal", "exclude": True},
            "provider": {"max_price": {"prompt": 0, "completion": 0}},
        },
    },
}

# ÜCRETLİ, KİLİTLİ OpenRouter kayıtları (2026-12-15, kullanıcı isteği; 5 $ kredi yükledi).
# Bedrock hesabı AWS doğrulamasında kapalıyken Gemma 4 31B'nin tam hassasiyetli (bf16) sürümü
# (OpenInference dolunca fp8 sağlayıcılar; aşağıdaki `provider` notu).
# OpenRouter'da bf16 olduğu KESİN tek sağlayıcı OpenInference (veri saklamıyor, eğitmiyor);
# öteki sağlayıcılar fp8/fp4 ya da hassasiyetini açıklamıyor. `:free` kilidinin yerini üç
# yapısal kilit tutar (içe aktarmada denetlenir): yalnız tek sağlayıcı, yedeğe düşme yok, fiyat
# tavanı ($/1M token). OpenInference JSON kipini desteklemiyor: `response_format` yok sayılır,
# çit (```json) `_parse_response`ta temizlenir. Bağlam 65K (bizim istekler bunun çok altında).
OPENROUTER_UCRETLI_MODELLER = {
    "openrouter/google/gemma-4-31b-it": {
        "etiket": "Gemma 4 31B bf16 (OpenRouter)",
        "kisa": "Gemma 4 31B bf16",
        "not": "ÜCRETLİ, OpenRouter kredisinden ~0,01 $/bölüm; önce OpenInference (bf16, tam "
               "hassasiyet), doluysa DeepInfra/Parasail (fp8), düşünme orta. Çeviri kalitesi ölçülmedi.",
        "tekrar": 2,
        "ek_govde": {
            # Bedrock Gemma'sıyla aynı düşünme düzeyi; düşünce yanıta karışmasın.
            "reasoning": {"effort": "medium", "exclude": True},
            # Sıra yük tutar: OpenInference 2026-12-15'te ortak kapasitesi dolup 429 verdi (9
            # istekten 8'i); kullanıcı kararı: o doluyken fp8'e in, Gemini Flash'a değil. fp4 ve
            # listede olmayan sağlayıcı hiç kullanılmaz; tavan fp8'lerin en ucuzlarını kapsar
            # (DeepInfra 0,16/0,32, Parasail 0,15/0,40), pahalı DeepInfra uçlarını dışarıda bırakır.
            "provider": {
                "order": ["open-inference", "deepinfra", "parasail"],
                "only": ["open-inference", "deepinfra", "parasail"],
                "quantizations": ["bf16", "fp8"],
                "allow_fallbacks": False,
                "max_price": {"prompt": 0.16, "completion": 0.40},
            },
        },
    },
}
# Kullanıcı isteği (2026-12-15). Gemma'daki kararın aynısı: önce bf16 (Featherless), doluysa
# fp8; fp4/int4 ve hassasiyeti açıklanmayan (Alibaba) sağlayıcı yok. Tavan fp8'lerin
# 0,06/0,36'sı, pahalı "fast" uç dışarıda. Featherless çıkışı 32K'da keser, bölüme yeter.
_QWEN4_SAGLAYICILAR = ["featherless", "primeintellect", "modal", "akashml", "venice", "io-net"]
OPENROUTER_UCRETLI_MODELLER["openrouter/qwen/qwen4-35b-a3b"] = {
    "etiket": "Qwen4 35B A3B (OpenRouter)",
    "kisa": "Qwen4 35B",
    "not": "ÜCRETLİ, OpenRouter kredisinden ~0,005 $/bölüm; önce Featherless (bf16), doluysa fp8 "
           "sağlayıcılar, düşünme orta. Çeviri kalitesi ölçülmedi.",
    "tekrar": 2,
    "ek_govde": {
        "reasoning": {"effort": "medium", "exclude": True},
        "provider": {
            "order": _QWEN4_SAGLAYICILAR,
            "only": _QWEN4_SAGLAYICILAR,
            "quantizations": ["bf16", "fp8"],
            "allow_fallbacks": False,
            "max_price": {"prompt": 0.06, "completion": 0.36},
        },
    },
}
# DeepSeek V4.1 Flash'ın iki tarihli sürümü (2026-12-16, kullanıcı isteği): 1017 (17 Ekim) ve
# 1214 (14 Aralık). İkisinin de `:free`i ve bf16 sağlayıcısı yok; yalnız fp8 sağlayıcılar, tavan
# o fp8'lerin en ucuzlarını kapsar (0,10/0,30 $/1M), fp4 ve hassasiyetini açıklamayanlar dışarıda.
for _surum, _saglayicilar in (("1017", ["tenstorrent", "cohere", "stepfun", "deepinfra"]),
                              ("1214", ["tenstorrent", "stepfun", "pareto-inference", "deepinfra"])):
    OPENROUTER_UCRETLI_MODELLER[f"openrouter/deepseek/deepseek-v4.1-flash-{_surum}"] = {
        "etiket": f"DeepSeek V4.1 Flash {_surum} (OpenRouter)",
        "kisa": f"DeepSeek 4.1 Flash {_surum}",
        "not": "ÜCRETLİ, OpenRouter kredisinden ~0,005 $/bölüm; yalnız fp8 sağlayıcılar, "
               "düşünme kapalı. Çeviri kalitesi ölçülmedi.",
        "tekrar": 2,
        "ek_govde": {
            "reasoning": {"enabled": False, "exclude": True},
            "provider": {
                "order": _saglayicilar,
                "only": _saglayicilar,
                "quantizations": ["fp8"],
                "allow_fallbacks": False,
                "max_price": {"prompt": 0.10, "completion": 0.30},
            },
        },
    }
# Gemini 4 Helium (2026-12-19, kullanıcı isteği: düşünmesiz). `:free` sürümü yok; yalnız Google'ın
# kendi uçları sunuyor (Vertex, AI Studio). Düşünme kapatılamıyor ("Reasoning is mandatory", 400);
# `minimal` yoklamada 0 düşünme tokeni verdi (0,0003 $). Tavan standart fiyat (1,50/7,50 $/1M):
# öncelikli (priority) uçlar dışarıda. Önce Vertex, sonra AI Studio.
_GOOGLE_UCLARI = ["google-vertex", "google-ai-studio"]
OPENROUTER_UCRETLI_MODELLER["openrouter/google/gemini-helium"] = {
    "etiket": "Gemini 4 Helium (OpenRouter)",
    "kisa": "Gemini 4 Helium",
    "not": "ÜCRETLİ, OpenRouter kredisinden ~0,09 $/bölüm; yalnız Google'ın kendi uçları, "
           "düşünme en düşük (minimal). Çeviri kalitesi ölçülmedi.",
    "tekrar": 2,
    "ek_govde": {
        "reasoning": {"effort": "minimal", "exclude": True},
        "provider": {
            "order": _GOOGLE_UCLARI,
            "only": _GOOGLE_UCLARI,
            "allow_fallbacks": False,
            "max_price": {"prompt": 1.5, "completion": 7.5},
        },
    },
}
# Gemini 4 Neon (2026-12-19, kullanıcı isteği): `vertex/gemini-4-neon` kaydındaki modelin OpenRouter
# kredisinden yolu, yalnız Google'ın kendi uçları. Düşünme kapatılamıyor (400); OpenRouter `minimal`i
# kabul ediyor ama Neon'un kendi en düşük düzeyi LOW: kısa cümlede 592 düşünme tokeni, 9 sn, 0,01 $.
# Tavan standart fiyat (3/15 $/1M): öncelikli (priority) uçlar dışarıda.
OPENROUTER_UCRETLI_MODELLER["openrouter/google/gemini-4-neon"] = {
    "etiket": "Gemini 4 Neon (OpenRouter)",
    "kisa": "Gemini 4 Neon",
    "not": "ÜCRETLİ, OpenRouter kredisinden ~0,25 $/bölüm; yalnız Google'ın kendi uçları, "
           "düşünme en düşük (kapatılamıyor). Çeviri kalitesi ölçülmedi.",
    "tekrar": 2,
    "ek_govde": {
        "reasoning": {"effort": "minimal", "exclude": True},
        "provider": {
            "order": _GOOGLE_UCLARI,
            "only": _GOOGLE_UCLARI,
            "allow_fallbacks": False,
            "max_price": {"prompt": 3, "completion": 15},
        },
    },
}
# Mistral 5 Flash (2026-12-19, kullanıcı isteği). Yalnız Mistral'in kendi API'si sunuyor; iki ucu var
# (0,084/0,24 ve veri saklamayan "zdr" 0,105/0,30 $/1M), tavan ikisini de kapsar. Düşünme
# kapatılamıyor (400); `minimal` kısa cümlede 66 düşünme tokeni, 0,9 sn.
OPENROUTER_UCRETLI_MODELLER["openrouter/mistralai/mistral-5-flash"] = {
    "etiket": "Mistral 5 Flash (OpenRouter)",
    "kisa": "Mistral 5 Flash",
    "not": "ÜCRETLİ, OpenRouter kredisinden ~0,005 $/bölüm; yalnız Mistral'in kendi API'si, "
           "düşünme en düşük (minimal). Çeviri kalitesi ölçülmedi.",
    "tekrar": 2,
    "ek_govde": {
        "reasoning": {"effort": "minimal", "exclude": True},
        "provider": {
            "order": ["mistral"],
            "only": ["mistral"],
            "allow_fallbacks": False,
            "max_price": {"prompt": 0.105, "completion": 0.30},
        },
    },
}
# Kullanıcı kararı (2026-12-15): ücretli yolda yalnız bf16/fp8. Kural açık modeli sunan üçüncü taraflar
# içindi; modelin sahibi (Google, Mistral) kendi ucunda nicemlemeyi açıklamıyor ("unknown"), süzgeç
# onun bütün uçlarını düşürürdü.
_SAHIBININ_UCLARI = {*_GOOGLE_UCLARI, "mistral"}
for _ad, _bilgi in OPENROUTER_UCRETLI_MODELLER.items():
    _p = _bilgi["ek_govde"]["provider"]
    assert _p.get("only") and _p.get("allow_fallbacks") is False and _p.get("max_price"), _ad
    if not set(_p["only"]) <= _SAHIBININ_UCLARI:
        assert set(_p.get("quantizations", [])) <= {"bf16", "fp8"} and _p.get("quantizations"), _ad


def _openrouter_modeli(model: str | None) -> bool:
    return bool(model) and (model in OPENROUTER_MODELLER or model in OPENROUTER_UCRETLI_MODELLER)


# ---------------------------------------------------------------------------
# AMAZON BEDROCK — GEMMA 4, AWS KREDİSİNDEN (ÜCRETLİ), YALNIZ SEÇİLİNCE (2026-12-12)
# ---------------------------------------------------------------------------
# Kullanıcı isteği: AWS hesabındaki 200 $ krediyle Gemma 4'ün üç boyu. Gemma 4 klasik
# Bedrock listesinde YOK, yalnız OpenAI uyumlu `bedrock-mantle` ucunda (AWS blogu,
# 2026-06). Kimlik: Bedrock API anahtarı (Bearer). Bölge `us-east-1`: hesapta Stockholm'ün
# model sınırları 0, us-east-1 çalışıyor (2026-12-10). Fiyat (1M token, giriş/çıkış):
# 31B 0,14/0,40 $, 26B 0,13/0,40 $ — bölüm başına ~0,003 $ (tahmin). Gemini API'den farkı:
# düşünme düzeyi `low`/`medium`/`high` seçilebiliyor; kullanıcı Gemini'de `minimal`i zayıf
# buldu, burada `medium`. E2B'de AWS `high` öneriyor (az düşünürse düşüncesi cevaba sızıyor).
# Dakikalık istek sınırı yok, yoğunlukta 503: kısa aralıklı 2 deneme. Kalite ÖLÇÜLMEDİ.
BEDROCK_ANAHTAR_ENVLERI = ("BEDROCK_API_KEY", "AWS_BEARER_TOKEN_BEDROCK")
BEDROCK_URL = "https://bedrock-mantle.us-east-1.api.aws/openai/v1/chat/completions"
# Qwen ve gpt-oss yalnız bu yolda; Gemma ve Grok 4.3 yalnız üstteki yolda ("isn't supported on this
# route", 2026-12-13 ve 2026-12-20).
BEDROCK_URL_V1 = "https://bedrock-mantle.us-east-1.api.aws/v1/chat/completions"
BEDROCK_ONEKI = "bedrock/"
ONARIM_YEDEK_MODELI = "bedrock/moonshotai.kimi-k2.5"
BEDROCK_MODELLER = {
    "bedrock/google.gemma-4-31b": {
        "etiket": "Gemma 4 31B (Bedrock)",
        "kisa": "Gemma 4 31B",
        "not": "ÜCRETLİ, AWS kredisinden ~0,003 $/bölüm, düşünme orta. Çeviri kalitesi ölçülmedi.",
        "dusunme": "medium",
        "tekrar": 2,
    },
    "bedrock/google.gemma-4-26b-a4b": {
        "etiket": "Gemma 4 26B (Bedrock)",
        "kisa": "Gemma 4 26B",
        "not": "ÜCRETLİ, AWS kredisinden ~0,003 $/bölüm, hızlı (MoE) sürüm, düşünme orta. Çeviri kalitesi ölçülmedi.",
        "dusunme": "medium",
        "tekrar": 2,
    },
    "bedrock/google.gemma-4-e2b": {
        "etiket": "Gemma 4 E2B (Bedrock)",
        "kisa": "Gemma 4 E2B",
        "not": "ÜCRETLİ, AWS kredisinden, ailenin en küçüğü (2B); çeviri için zayıf olabilir. Kalite ölçülmedi.",
        "dusunme": "high",
        "tekrar": 2,
    },
    # Kullanıcı isteği (2026-12-13): Gemma'ya alternatif, 0,22/0,88 $ (1M token). Düşünmesiz sürüm.
    "bedrock/qwen.qwen3-235b-a22b-2507": {
        "etiket": "Qwen3 235B (Bedrock)",
        "kisa": "Qwen3 235B",
        "not": "ÜCRETLİ, AWS kredisinden ~0,006 $/bölüm, düşünmesiz. Çeviri kalitesi ölçülmedi.",
        "url": BEDROCK_URL_V1,
        "tekrar": 2,
    },
    # Kullanıcı isteği (2026-12-14): Qwen çevirir, onarım turlarını Gemma 31B yapar. Ölçülen
    # arıza (2167): Qwen `NQSC -> KÇKB` ve `Wake of Ruin -> Yıkım İzi` kayıtlarını İngilizce
    # bıraktı, onarım da Qwen'e gittiği için aynısını yazdı; öteki modeller hiç kaçırmadı.
    "bedrock/qwen.qwen3-235b-a22b-2507+gemma-onarim": {
        "etiket": "Qwen3 235B + Gemma onarım (Bedrock)",
        "kisa": "Qwen3 235B + Gemma",
        "not": "ÜCRETLİ, AWS kredisinden ~0,008 $/bölüm. Qwen çevirir; sözlüğe uymayan ya da "
               "İngilizce kalan paragrafları Gemma 4 31B yeniden çevirir, yeni ad ve terimleri de "
               "Gemma çıkarır.",
        "api_model": "qwen.qwen3-235b-a22b-2507",
        "url": BEDROCK_URL_V1,
        "tekrar": 2,
        "onarim_modeli": "bedrock/google.gemma-4-31b",
    },
    # Kullanıcı isteği (2026-12-20): 0,45/1,80 $ (1M token, AWS fiyat listesi). Düşünmesiz kod modeli.
    "bedrock/qwen.qwen3-coder-480b-a35b-instruct": {
        "etiket": "Qwen3 Coder 480B (Bedrock)",
        "kisa": "Qwen3 Coder 480B",
        "not": "ÜCRETLİ, AWS kredisinden ~0,013 $/bölüm, düşünmesiz kod modeli. Çeviri kalitesi ölçülmedi.",
        "url": BEDROCK_URL_V1,
        "tekrar": 2,
    },
    # Kullanıcı isteği (2026-12-13): 0,15/0,60 $. Düşünme varsayılan (orta): `low`da JSON bozuldu.
    "bedrock/openai.gpt-oss-120b": {
        "etiket": "gpt-oss-120b (Bedrock)",
        "kisa": "gpt-oss-120b",
        "not": "ÜCRETLİ, AWS kredisinden ~0,005 $/bölüm, düşünme orta. Çeviri kalitesi ölçülmedi.",
        "url": BEDROCK_URL_V1,
        "tekrar": 2,
    },
    # Kullanıcı isteği (2026-12-20): 1,25/2,50 $ (AWS fiyat listesi; Marketplace değil, krediden).
    # Düşünme `none`, en düşüğü: alan yokken ve `minimal`/`low`da 400 tokenın hepsi düşünmeye
    # gitti, çıktı boş kaldı; `none`da 1,5 sn'de doğru JSON (2026-12-20 yoklandı).
    "bedrock/xai.grok-4.3": {
        "etiket": "Grok 4.3 (Bedrock)",
        "kisa": "Grok 4.3",
        "not": "ÜCRETLİ, AWS kredisinden ~0,025 $/bölüm, düşünme kapalı. Çeviri kalitesi ölçülmedi.",
        "dusunme": "none",
        "tekrar": 2,
    },
    # Onarılamayan şüphenin son turu (2026-12-14, kullanıcı kararı: "ekstra ödeme yok", AWS kredisi).
    # Çeviri listesinde yok. 0,60/3,00 $ (1M token); bölüm başına 0-2 paragraf.
    ONARIM_YEDEK_MODELI: {
        "etiket": "Kimi K2.5 (Bedrock)",
        "kisa": "Kimi K2.5",
        "not": "ÜCRETLİ, AWS kredisinden. Yalnız onarılamayan şüphenin son turu ve kural önerisi.",
        "url": BEDROCK_URL_V1,
        "tekrar": 2,
        "yalniz_kalite": True,
    },
}


# 2026-12-15, kullanıcı kararı: son turu varsayılan olarak Muse Ember yapar (Bedrock kapandı,
# Kimi K2.5 ulaşılamıyor); ayarlar ekranından herhangi bir çeviri modeli, Kimi ya da Sonnet seçilebilir.
YEDEK_AYAR_ANAHTARI = "onarim_yedek_modeli"
ONARIM_YEDEK_VARSAYILAN = "openrouter/meta/muse-ember-1.1:free"


def yedek_secenekleri() -> list[dict]:
    return ([{"ad": m["ad"], "etiket": m["etiket"]} for m in SECILEBILIR_MODELLER]
            + [{"ad": ONARIM_YEDEK_MODELI, "etiket": BEDROCK_MODELLER[ONARIM_YEDEK_MODELI]["etiket"]}]
            + [{"ad": ad, "etiket": etiket} for ad, etiket in KALITE_MODELLERI.items()])


def onarim_yedek_modeli() -> str:
    """Kayıtlı yedek; boş ya da artık tanınmıyorsa varsayılan."""
    try:
        ad = (_ayarlar.get(YEDEK_AYAR_ANAHTARI, "") or "").strip()
    except sqlite3.Error:
        ad = ""
    return ad if ad in {m["ad"] for m in yedek_secenekleri()} else ONARIM_YEDEK_VARSAYILAN


def yedek_modeli_ayarla(ad: str) -> None:
    if ad and ad not in {m["ad"] for m in yedek_secenekleri()}:
        raise ValueError(ad)
    _ayarlar.set(YEDEK_AYAR_ANAHTARI, ad)


def yedek_zinciri(models) -> tuple | None:
    """Onarılamayanın son turu için zincir; zincirin başı zaten yedekse yok."""
    yedek = onarim_yedek_modeli()
    return None if models and models[0] == yedek else (yedek,)


def _bedrock_modeli(model: str | None) -> bool:
    return bool(model) and model in BEDROCK_MODELLER


def _onarim_modeli(models) -> str | None:
    """Zincirin başı onarımı başka modele bırakan bir seçenekse o model."""
    return BEDROCK_MODELLER.get(models[0], {}).get("onarim_modeli") if models else None


# ---------------------------------------------------------------------------
# WAYFINDER — ÜCRETSİZ ÇOK MODELLİ ÇEVİRİ (2026-12-08, kullanıcı kararı: "B seçeneği")
# ---------------------------------------------------------------------------
# WMT26'daki Wayfinder sisteminin hafif hâli. Seçilince bölümü adayların HEPSİ aynı anda
# çevirir (`_wayfinder_cevir`). ESAS, sıradaki ilk başarılı adaydır; hakem başka adayın
# paragrafını YALNIZ esasta açık bir hata varsa alır. Paragraf paragraf "en iyisini seç"
# (A seçeneği) bilerek seçilmedi: farklı modellerin paragrafları karışınca üslup ve sen/siz
# hitabı paragraftan paragrafa değişebiliyor; makale de gereksiz yeniden yazmanın yeni hata
# getirdiğini söylüyor. 2110 denemesinde Claude'un kör seçiminde Hydrogen önde çıktı (20/45).
# Süre: Kimi bölümü ~8 dk'da çeviriyor; WAYFINDER_SURE_SN dolunca bitmeyen aday beklenmez.
# Sahte halka (`WAYFINDER_MODELI`) yalnız bölüm çevirisinde anlam taşır; paragraf önerisi
# ve zinciri doğrudan kullanan öteki yollar esas adayın zinciriyle çalışır, çünkü
# `_generate_with_fallback` sahte halkayı zincirden atar.
WAYFINDER_MODELI = "wayfinder/ucretsiz"
WAYFINDER_ADAYLARI = (  # sıra = esas tercihi
    # Kullanıcı kararı (2026-12-08): esas GPT-6 Luna. Ücretsiz Hydrogen proje başına
    # günde 20 istek ve sık 503 verdiği için esas olamadı (2111'i çeviremedi).
    "explabs/gpt-6-luna:free",
    "orca/tencent/hy4-preview-free",
    "moonshotai/kimi-k3.1-pro",
)
WAYFINDER_SURE_SN = 240.0
# Hakem ücretsiz Gemini 3.8 Flash (kullanıcı kararı 2026-12-09; DeepSeek çıkarıldı). Çalışmazsa 3.6 Flash.
WAYFINDER_HAKEM_ZINCIRI = ("gemini-3.8-flash", PRIMARY_TRANSLATION_MODEL)
WAYFINDER_BILGI = {
    "etiket": "Wayfinder (GPT-6 Luna + Hy4 + Kimi, hakem Gemini 3.8 Flash)",
    "kisa": "Wayfinder",
    "not": "Üç ücretsiz model aynı anda çevirir; GPT-6 Luna esas, hakem Gemini 3.8 Flash başka adayın "
           "paragrafını yalnız açık hatada alır. Bölüm başına 4 çağrı, tek modelden yavaş.",
}


# ---------------------------------------------------------------------------
# VERTEX AI — AYNI Gemini modeli, Google Cloud faturasıyla (2026-09-26)
# ---------------------------------------------------------------------------
# Kullanıcı kararı. Hesaptaki Google Cloud deneme kredisi (~300 $, 90 gün,
# 2026-09-11'den) AI Studio anahtarlarına HARCANAMIYOR — 2 Mart 2026'dan sonra
# açılan hesaplarda kredi yalnız Vertex AI'da geçer. Vertex aynı Gemini
# modellerini sunuyor; ölçülen 3.6-flash'ın kendisi, ücretsiz katmanın günlük
# 20 istek sınırı ve 503 dalgaları olmadan.
#
# ÜCRETLİDİR (krediden düşer; kredi bitince ya da süre dolunca, hesap ücretliye
# yükseltilmişse gerçek fatura). Bu yüzden Claude'la aynı kapı: YALNIZ açıkça
# seçilince kullanılır, ücretsiz zincir ASLA buraya inmez. Claude'dan tek farkı
# ters yön: Vertex çeviremezse ücretsiz Gemini halkalarına düşülür (`zincir_kur`).
# Claude'da bu yön de kapalıydı, çünkü künye "Claude" derken bölümü Gemini
# çevirmiş olurdu; künye artık FİİLEN çevireni yazdığı için o gerekçe burada yok,
# ve ücretliden ücretsize inmek para harcatmaz.
#
# Kimlik anahtar DEĞİL: sunucu VM'inin servis hesabı (metadata sunucusu,
# `cloud-platform` kapsamı + `roles/aiplatform.user`). `.env`'de yalnız proje
# kimliği durur; sır yok. Çağrı `api_durum` kaydına GİRMEZ (Gemini anahtar
# tablosu), harcama göstergesine (`kullanim`) girer.
VERTEX_PROJE_ENV = "VERTEX_PROJE"
VERTEX_KONUM_ENV = "VERTEX_KONUM"
#
# 3.8 ve 3.7 (2026-09-30, kullanıcı isteği): AI Studio'da uzun bölümleri sık 503
# ile reddettikleri için ücretsiz listede "ölçülemedi" notuyla duruyorlar; Vertex
# ücretli kapasiteden geçtiği için orada ayrıca teklif edilir. Ad yoklandı (sunucu,
# kısa istek: ikisi de 200). Kalite/uzunluk oranı ÖLÇÜLMEDİ — zincire değil yalnız
# listeye girer. Fiyat 3.6 ile aynı (tanıtım 0,75/3,75 $).
VERTEX_MODELLER = {
    # GEMINI 4 NEON / HYDROGEN / CARBON (2026-11-27, kullanıcı isteği, kendisi
    # deneyecek). Sıra çıkış tarihi (yeniden eskiye): Neon 18 Kas, Hydrogen 12 Kas,
    # Carbon 10 Kas, Argon 13 Eki. Kimlik, konum ve düşünme resmî model
    # sayfalarından (docs.cloud.google.com/.../models/gemini/4-*, 2026-11-24
    # güncel): üçü de GA, `global` destekli; `thinking_budget` ve `minimal` 400
    # (bkz. `_DUSUNME_BUTCESI_REDDEDENLER`). Varsayılan düşünme Neon/Hydrogen'de
    # HIGH, Carbon'da MEDIUM; üretim yolu düşünme alanı göndermediği için çeviri
    # bu varsayılanla koşar. Ad sunucuda YOKLANMADI, kalite ÖLÇÜLMEDİ: yalnız listede.
    # Fiyat `kullanim.FIYAT`'ta. Bölüm başı tahmin Argon notunun oranıyla.
    "vertex/gemini-4-neon": {
        "model": "gemini-4-neon",
        "zaman_asimi_ms": 300_000,  # düşünme HIGH: 90 sn tavanını Argon gibi aşar
        "etiket": "4 Neon (Vertex, kredi)",
        "kisa": "4 Neon",
        "not": "ÜCRETLİ ~$0,13+/bölüm (Argon'un ~1,5 katı, düşünme hariç), deneme "
               "kredisinden düşer. Gemini 4 orta model; çeviri kalitesi ölçülmedi.",
    },
    "vertex/gemini-4-hydrogen": {
        "model": "gemini-4-hydrogen",
        "zaman_asimi_ms": 300_000,
        "etiket": "4 Hydrogen (Vertex, kredi)",
        "kisa": "4 Hydrogen",
        "not": "ÜCRETLİ ~$0,07+/bölüm (düşünme hariç), deneme kredisinden düşer. "
               "Gemini 4 hızlı model (3.8 Flash'ın halefi); çeviri kalitesi ölçülmedi.",
    },
    "vertex/gemini-4-carbon": {
        "model": "gemini-4-carbon",
        "zaman_asimi_ms": 300_000,
        "etiket": "4 Carbon (Vertex, kredi)",
        "kisa": "4 Carbon",
        "not": "ÜCRETLİ ~$0,09+/bölüm (Argon ile aynı), deneme kredisinden düşer; "
               "1 Aralık'tan fiyat İKİYE katlanır. Gemini 4'ün en güçlüsü; çeviri "
               "kalitesi ölçülmedi.",
    },
    # GEMINI 4 ARGON (2026-10-21, kullanıcı isteği). Gemini 4'ün en eskisi: liste SÜRÜM
    # sırasıyla (yeniden eskiye) çiziliyor, `test_model_secimi` bunu tutar. Google'ın Gemini 4 sınıfı
    # modeli; ÜCRETSİZ katmanda YOK, bu projede yalnız Vertex'ten (kredi)
    # erişilebilir. Kimlik resmî Google belgesinden: `gemini-4-argon`
    # (`publishers/google/models/gemini-4-argon`), `global` konumu destekli.
    # Google'ın KENDİ modeli olduğu için mevcut `generate_content` yolu aynen
    # çalışır — ayrı istemci/uç gerekmez.
    #
    # Ad sunucuda YOKLANMADI (değişiklik sunucuya erişimi olmayan bir ortamda
    # yazıldı); 3.8/3.7 eklenirken yapılan kısa yoklama deploy sonrası yapılmalı.
    # Kalite/uzunluk oranı ÖLÇÜLMEDİ — 3.8/3.7 ile aynı kural: zincire DEĞİL,
    # yalnız listeye girer.
    #
    # DÜŞÜNME: `thinking_budget` ve `thinking_level=minimal` 400 ile REDDEDİLİR
    # (bkz. `_DUSUNME_BUTCESI_REDDEDENLER`); en düşük düzey LOW, varsayılan
    # MEDIUM. Düşünme tokenları ÇIKIŞ fiyatından ödenir.
    #
    # FİYAT: tanıtım 2,00/10,00 $ (1M token, global) 2026-11-30'a KADAR;
    # 2026-12-01'den 4,00/20,00 — 3.6 Vertex'in ~2,7 katı, Aralık'tan ~5,3 katı.
    # Bölüm başı tahmin 3.6'nın token profiliyle yapıldı; Argon daha çok
    # düşünürse gerçek maliyet daha yüksek olur.
    "vertex/gemini-4-argon": {
        "model": "gemini-4-argon",
        # SÜRE (2026-11-01, sunucu ölçümü): 90 sn'lik ortak süre SDK'da
        # `X-Server-Timeout: 90` başlığına dönüşüyor ve Google üretimi ~87. sn'de
        # 504 ile KESİYOR. O gün 120 argon çağrısının 32'si böyle öldü (başarılı
        # olanların en uzunu da 89 sn, yani tavana dayalıydı); bölüm ücretsiz
        # halkaya düşüp 5-11 dk sürüyordu. Argon uzun parçayı 90 sn'de bitiremiyor.
        "zaman_asimi_ms": 300_000,
        "etiket": "4 Argon (Vertex, kredi)",
        "kisa": "4 Argon",
        "not": "ÜCRETLİ ~$0,09+/bölüm (3.6'nın ~3 katı), deneme kredisinden düşer; "
               "1 Aralık'tan fiyat İKİYE katlanır. Gemini 4 sınıfı; çeviri "
               "kalitesi henüz ölçülmedi.",
    },
    "vertex/gemini-3.8-flash": {
        "model": "gemini-3.8-flash",
        "etiket": "3.8 Flash (Vertex, kredi)",
        "kisa": "3.8 Flash",
        "not": "ÜCRETLİ ~$0,032/bölüm, Google Cloud deneme kredisinden düşer. "
               "En yeni; çeviri kalitesi henüz ölçülmedi.",
    },
    "vertex/gemini-3.7-flash": {
        "model": "gemini-3.7-flash",
        "etiket": "3.7 Flash (Vertex, kredi)",
        "kisa": "3.7 Flash",
        "not": "ÜCRETLİ ~$0,032/bölüm, Google Cloud deneme kredisinden düşer. "
               "Çeviri kalitesi henüz ölçülmedi.",
    },
    "vertex/gemini-3.6-flash": {
        "model": "gemini-3.6-flash",
        "etiket": "3.6 Flash (Vertex, kredi)",
        "kisa": "3.6 Flash",
        "not": "ÜCRETLİ ~$0,032/bölüm, Google Cloud deneme kredisinden düşer. "
               "Aynı 3.6; günlük kota ve yoğunluk (503) derdi yok.",
    },
    # GEMINI 3.1 PRO (2026-11-20, kullanıcı isteği). Sürüm sırasıyla 3.6'nın altında.
    # Ad sunucuda yoklandı (`global`): `gemini-3.1-pro` 404, `-preview` 200. Ücretsiz
    # katmanda YOK (AI Studio fiyat sayfası "Not available"). Düşünme: LOW ve bütçe
    # kabul, bütçe 0 düşünmeyi tümden kapatıyor; yalnız `minimal` 400 (bkz.
    # `_MINIMAL_DUZEYI_REDDEDENLER`). Fiyat 2,00/12,00 $ (≤200K istem).
    "vertex/gemini-3.1-pro-preview": {
        "model": "gemini-3.1-pro-preview",
        # Pro düşünür: uzun bölüm 90 sn tavanını Argon gibi aşabilir.
        "zaman_asimi_ms": 300_000,
        "etiket": "3.1 Pro (Vertex, kredi)",
        "kisa": "3.1 Pro",
        "not": "ÜCRETLİ ~$0,08+/bölüm (3.6'nın ~2,5 katı, düşünme hariç), deneme "
               "kredisinden düşer. Önizleme Pro; çeviri kalitesi ölçülmedi.",
    },
    # GEMINI 2.5 PRO (2026-11-20, kullanıcı isteği). Sürüm sırasında en eski, SONDA.
    # Ücretsiz listeye GİRMEDİ: 2026-11-20 yoklamasında AI Studio anahtarlarının
    # birinde ücretsiz kota `limit: 0`, öteki dördünde 404 "no longer available to
    # new users" döndü — seçilse her istek 5 anahtarı boşa dolaşıp 3.6'ya inerdi.
    # Vertex'te AÇIK (sunucu yoklaması 2026-11-20, `global`): ayarsız ve bütçe 2048
    # 200; `thinking_level` ve bütçe 0 ise 400 — koruma bunları atar (bkz.
    # `_DUSUNME_DUZEYI_REDDEDENLER`). Tek cümlelik istekte bile ~900-1000 düşünme
    # tokenı üretti. Fiyat `kullanim.FIYAT`'ta zaten var (1,25/10).
    "vertex/gemini-2.5-pro": {
        "model": "gemini-2.5-pro",
        # Düşünme her zaman açık: uzun bölüm 90 sn tavanını Argon gibi aşabilir.
        "zaman_asimi_ms": 300_000,
        "etiket": "2.5 Pro (Vertex, kredi)",
        "kisa": "2.5 Pro",
        "not": "ÜCRETLİ ~$0,06+/bölüm (3.6'nın ~2 katı, düşünme hariç), deneme "
               "kredisinden düşer. Eski nesil Pro; çeviri kalitesi ölçülmedi.",
    },
}


def _vertex_modeli(model: str | None) -> bool:
    return bool(model) and model in VERTEX_MODELLER


def vertex_projesi() -> str:
    return (os.getenv(VERTEX_PROJE_ENV) or "").strip()


def _ucretli_modeli(model: str | None) -> bool:
    """API ücreti yazan model. Abonelik modelleri Claude yolundan geçer ama ücretli DEĞİLDİR."""
    return ((_claude_modeli(model) and not model.startswith(ABONELIK_ONEKI))
            or _vertex_modeli(model) or _bedrock_modeli(model)
            or model in OPENROUTER_UCRETLI_MODELLER)


def gemini_modeli(model: str | None) -> bool:
    """Gemini ANAHTAR HAVUZUNDAN geçen model mi? `api_durum` paneli ve kota aracı
    yalnız bunları gösterir/yoklar."""
    return (
        bool(model)
        and not _claude_modeli(model)
        and not _nvidia_modeli(model)
        and not _sandbase_modeli(model)
        and not _orca_modeli(model)
        and not _cohere_modeli(model)
        and not _explabs_modeli(model)
        and not _cloudflare_modeli(model)
        and not _openai_modeli(model)
        and not _openrouter_modeli(model)
        and not _bedrock_modeli(model)
        and model != WAYFINDER_MODELI
        and not _vertex_modeli(model)
    )


def nvidia_anahtari() -> str:
    for ad in NVIDIA_ANAHTAR_ENVLERI:
        deger = (os.getenv(ad) or "").strip()
        if deger:
            return deger
    return ""


def sandbase_anahtari() -> str:
    for ad in SANDBASE_ANAHTAR_ENVLERI:
        deger = (os.getenv(ad) or "").strip()
        if deger:
            return deger
    return ""


def orca_anahtari() -> str:
    for ad in ORCA_ANAHTAR_ENVLERI:
        deger = (os.getenv(ad) or "").strip()
        if deger:
            return deger
    return ""


def cohere_anahtari() -> str:
    for ad in COHERE_ANAHTAR_ENVLERI:
        deger = (os.getenv(ad) or "").strip()
        if deger:
            return deger
    return ""


def explabs_anahtari() -> str:
    for ad in EXPLABS_ANAHTAR_ENVLERI:
        deger = (os.getenv(ad) or "").strip()
        if deger:
            return deger
    return ""


def cloudflare_anahtari() -> str:
    """Token YALNIZ hesap kimliğiyle işe yarar (uç hesaba özgü): biri eksikse ikisi de yok sayılır."""
    hesap = cloudflare_hesabi()
    for ad in CLOUDFLARE_ANAHTAR_ENVLERI:
        deger = (os.getenv(ad) or "").strip()
        if deger and hesap:
            return deger
    return ""


def cloudflare_hesabi() -> str:
    for ad in CLOUDFLARE_HESAP_ENVLERI:
        deger = (os.getenv(ad) or "").strip()
        if deger:
            return deger
    return ""


def openai_anahtari() -> str:
    for ad in OPENAI_ANAHTAR_ENVLERI:
        deger = (os.getenv(ad) or "").strip()
        if deger:
            return deger
    return ""


def openrouter_anahtari() -> str:
    for ad in OPENROUTER_ANAHTAR_ENVLERI:
        deger = (os.getenv(ad) or "").strip()
        if deger:
            return deger
    return ""


def bedrock_anahtari() -> str:
    for ad in BEDROCK_ANAHTAR_ENVLERI:
        deger = (os.getenv(ad) or "").strip()
        if deger:
            return deger
    return ""


GEMINI_SECENEKLERI = (
    # GEMINI 4 HELIUM, ÜCRETSİZ katman (2026-12-19, kullanıcı isteği: düşünmesiz). 18 Aralık'ta
    # Hydrogen'in yerine çıktı; ücretsiz anahtarların listesinde `gemini-4-helium` (takma adı
    # `gemini-helium`). Öteki Gemini 4'lerden farklı olarak düşünme bütçesi 0'ı kabul ediyor
    # (yoklama: 0 düşünme tokeni; bkz. `_DUSUNMESIZ_GEMINI`). İlk kısa istek 503 "high demand"
    # aldı, ikincisi 22 sn sürdü: süre Hydrogen gibi 300 sn. Kalite ÖLÇÜLMEDİ: yalnız listede.
    {
        "ad": "gemini-4-helium",
        "etiket": "4 Helium",
        "not": "Ücretsiz Gemini 4 Helium (Hydrogen'in yerine çıktı), düşünme kapalı. Yoğun "
               "saatte 503 verebilir; çeviri kalitesi ölçülmedi.",
        "zaman_asimi_ms": 300_000,
    },
    # GEMINI 4 HYDROGEN, ÜCRETSİZ katman (2026-12-08, kullanıcı isteği, kendisi deneyecek).
    # Ücretsiz anahtarların model listesinde var (yeni 5 anahtarda yoklandı); kısa istek
    # 4 anahtarda 503 "high demand" döndü, `limit: 0` ya da 404 DEĞİL. Düşünme varsayılanı
    # HIGH: uzun parça 90 sn'yi Vertex Hydrogen gibi aşabilir, süre o yüzden istek başına
    # 300 sn (`_GEMINI_ISTEK_SURELERI`). Kalite ÖLÇÜLMEDİ: zincire değil, yalnız listeye.
    {
        "ad": "gemini-4-hydrogen",
        "etiket": "4 Hydrogen",
        "not": "Ücretsiz Gemini 4 hızlı modeli. Yoğun saatte 503 veriyor; "
               "çeviri kalitesi ölçülmedi.",
        "zaman_asimi_ms": 300_000,
    },
    # GEMMA 4 31B, Google'ın açık modeli (2026-12-11, kullanıcı isteği). Ücretli sürümü
    # YOK: kota dolunca 429 döner, faturaya dönmez. Intento 2026'da İngilizce->Türkçe
    # açık modellerin en iyisi (42 sistemde 5.). Aynı ücretsiz anahtarlarla çalışır;
    # sistem talimatı ve JSON kipini kabul ediyor, düşünme bütçesini ve `low`/`medium` düzeyini REDDEDİYOR (400; ayar gönderilmez,
    # bkz. `_DUSUNME_AYARI_OLMAYANLAR`). Bölüm 180–245 sn sürdü: süre 480 sn.
    # Roman çevirisi kalitesi ÖLÇÜLMEDİ: zincire değil, yalnız listeye.
    {
        "ad": "gemma-4-31b-it",
        "etiket": "Gemma 4 31B",
        "not": "Google'ın açık modeli, yalnız ücretsiz sürümü var. Türkçe kıyasta açık "
               "modellerin en iyisi; romanda kalitesi ölçülmedi, yavaş olabilir.",
        # 2026-12-11 ölçüm: bölüm 180–245 sn; 8,2 bin karakterlik 2154 iki kez 300 sn'de 504 oldu.
        "zaman_asimi_ms": 480_000,
    },
    # GEMMA 4 26B A4B (2026-12-11, kullanıcı isteği): 26B'nin adım başına 4B'si çalışır (MoE),
    # 31B'den hızlı. Düşünme ayarlarında 31B ile aynı (yalnız `minimal`/`high` geçer; ayarsız
    # düşünür: kısa cümlede 794 düşünme tokeni, 21 sn). Kalitesi ölçülmedi: yalnız listede.
    {
        "ad": "gemma-4-26b-a4b-it",
        "etiket": "Gemma 4 26B",
        "not": "Google'ın açık modelinin hızlı (MoE) sürümü, yalnız ücretsiz sürümü var. "
               "Romanda kalitesi ölçülmedi.",
        "zaman_asimi_ms": 480_000,
    },
    {
        "ad": "gemini-3.8-flash",
        "etiket": "3.8 Flash",
        "not": "En yeni. Uzun bölümlerde sık 503 veriyor; ölçülemedi.",
    },
    {
        "ad": "gemini-3.7-flash",
        "etiket": "3.7 Flash",
        "not": "Uzun bölümleri reddediyor ve reddi PAHALI (74-220 sn). Ölçülemedi.",
    },
    {
        "ad": "gemini-3.6-flash",
        "etiket": "3.6 Flash",
        "not": "Varsayılan. 76 bölümde uzunluk oranı 0,972 — ölçülenlerin en iyisi.",
    },
    {
        "ad": "gemini-3.5-flash",
        "etiket": "3.5 Flash",
        "not": "Kıyasın en temizi: oran 0,985, sıfır sözlük ihlali. Daha yavaş.",
    },
    # `gemini-3-flash-preview` BİLEREK YOK (2026-09-06). Bir gün eklenmesi
    # önerilirse ölçüm kaydı şudur: 3 gerçek bölümde hizalamayı 3/3 KAYBETTİ
    # (53-62 paragraflık bölümlere 19-25 paragraf döndü — paragrafları birleştirip
    # metnin yarısını attı), uzunluk oranı 0,436'da kaldı (3.6-flash 0,952) ve en
    # yavaşıydı (109 sn / 49 sn). Yani çevirmiyor, ÖZETLİYOR.
    #
    # Listede tutulamamasının sebebi zincirin onu KURTARAMAMASI: düşme yalnız
    # HATADA olur (429/503/404), başarılı ama kötü bir yanıtta olmaz. Seçilseydi
    # her bölüm böyle çevrilir, iki dilli okuma ölür ve İngilizce-kalıntı denetimi
    # de çalışamazdı (hizalama ister). Sert bir uyarı notu yetmez: seçenek listesi
    # bir TEKLİFTİR ve teklif edilmemesi gereken tek şey sessizce bozan bir yoldur.
    #
    # AYRICA: `gemini-3-flash` ve `gemini-3.0-flash` adları API'de YOK (404).
    # Gemini 3'ün çalışan tek adı `-preview` sonekliydi.
    #
    # Eski nesil ama ölçümde SAĞLAM çıktı: oran 0,932, hizalama 3/3, 3 bölümde 1
    # sözlük ihlali ve en HIZLIsı (45 sn / 3.6-flash'ın 49 sn'si). Kotası ayrı
    # olduğu için 3.x halkaları tükendiğinde gerçek bir alternatif.
    {
        "ad": "gemini-2.5-flash",
        "etiket": "2.5 Flash",
        "not": "Eski nesil, sağlam: oran 0,932, hizalama 3/3, en hızlısı (45 sn).",
    },
)
# Ücretsiz halkanın istemcisi 90 sn ile kurulur (`_gemini_fabrikasi`); düşünmesi uzun
# sürenlere istek başına süre verilir (`_gemini_yapilandirmasi`).
_GEMINI_ISTEK_SURELERI = {m["ad"]: m["zaman_asimi_ms"] for m in GEMINI_SECENEKLERI if "zaman_asimi_ms" in m}
# `grup` + `kisa` okuyucunun seçicisi için (2026-09-30): on bir seçenek tek sıraya
# sığmıyordu, seçici sağlayıcıya göre gruplanıp alt satıra kayıyor. Grup başlığı
# sağlayıcıyı ve ücreti söylediği için düğmede `kisa` ad yeter; `etiket` tam adı
# taşımaya devam eder (eski önbellekli kabuk düz listeyi onunla çizer).
GRUP_GEMINI = "Gemini · ücretsiz"
GRUP_NVIDIA = "NVIDIA · ücretsiz"
GRUP_SANDBASE = "SandBase · ücretsiz"
GRUP_ORCA = "OrcaRouter · ücretsiz"
GRUP_COHERE = "Cohere · ücretsiz deneme"
GRUP_EXPLABS = "Experiential Labs · ücretsiz"
GRUP_CLOUDFLARE = "Cloudflare · ücretsiz (günlük kota)"
GRUP_OPENAI = "OpenAI · ücretsiz (günlük kota)"
GRUP_OPENROUTER = "OpenRouter · ücretsiz"
GRUP_OPENROUTER_UCRETLI = "OpenRouter · kredi (ücretli)"
GRUP_BEDROCK = "Bedrock · AWS kredisi (ücretli)"
GRUP_WAYFINDER = "Wayfinder · ücretsiz"
GRUP_VERTEX = "Vertex · Cloud kredisi (ücretli)"
GRUP_CLAUDE = "Claude · ücretli"
GRUP_ABONELIK = "Abonelik · Claude ve Gemini"


def _secenek(ad: str, bilgi: dict, grup: str, ucretli: bool = False) -> dict:
    s = {"ad": ad, "etiket": bilgi["etiket"], "kisa": bilgi.get("kisa", bilgi["etiket"]),
         "not": bilgi["not"], "grup": grup}
    if ucretli:
        s["ucretli"] = True
    return s


SECILEBILIR_MODELLER = (
    tuple(_secenek(ad, b, GRUP_ABONELIK) for ad, b in CLAUDE_MODELLER.items() if b.get("abonelik"))
    + (_secenek(WAYFINDER_MODELI, WAYFINDER_BILGI, GRUP_WAYFINDER),)
    + tuple(_secenek(m["ad"], m, GRUP_GEMINI) for m in GEMINI_SECENEKLERI)
    + tuple(_secenek(ad, b, GRUP_NVIDIA) for ad, b in NVIDIA_MODELLER.items())
    + tuple(_secenek(ad, b, GRUP_SANDBASE) for ad, b in SANDBASE_MODELLER.items())
    + tuple(_secenek(ad, b, GRUP_ORCA) for ad, b in ORCA_MODELLER.items())
    + tuple(_secenek(ad, b, GRUP_COHERE) for ad, b in COHERE_MODELLER.items())
    + tuple(_secenek(ad, b, GRUP_EXPLABS) for ad, b in EXPLABS_MODELLER.items())
    + tuple(_secenek(ad, b, GRUP_OPENROUTER) for ad, b in OPENROUTER_MODELLER.items())
    + tuple(_secenek(ad, b, GRUP_CLOUDFLARE) for ad, b in CLOUDFLARE_MODELLER.items())
    + tuple(_secenek(ad, b, GRUP_OPENAI) for ad, b in OPENAI_MODELLER.items())
    + tuple(_secenek(ad, b, GRUP_OPENROUTER_UCRETLI, True)
            for ad, b in OPENROUTER_UCRETLI_MODELLER.items())
    + tuple(_secenek(ad, b, GRUP_BEDROCK, True) for ad, b in BEDROCK_MODELLER.items()
            if not b.get("yalniz_kalite"))
    + tuple(_secenek(ad, b, GRUP_VERTEX, True) for ad, b in VERTEX_MODELLER.items())
    + tuple(_secenek(ad, b, GRUP_CLAUDE, True) for ad, b in CLAUDE_MODELLER.items()
            if not b.get("yalniz_kalite") and not b.get("abonelik"))
)
SECILEBILIR_ADLAR = tuple(m["ad"] for m in SECILEBILIR_MODELLER)
# Ayarın DB anahtarı. Varsayılan, zinciri bugünkü hâlinde bırakan seçimdir —
# yani ayar hiç dokunulmamışsa davranış birebir eskisi gibi kalır.
MODEL_AYAR_ANAHTARI = "ceviri_modeli"
VARSAYILAN_MODEL = PRIMARY_TRANSLATION_MODEL
GEMINI4_YEDEK_MODELI = "vertex/gemini-3.1-pro-preview"


def zincir_kur(secili: str | None = None) -> tuple[str, ...]:
    """Seçilen modele göre model zinciri.

    İKİ DAVRANIŞ, ve ayrım ÜCRETTEN geliyor:
      * Gemini seçimi -> seçilen model zincirin BAŞINA geçer, gerisi YEDEK kalır.
        Halkaların hepsi ücretsiz, dolayısıyla aşağı inmek bedava; okumanın
        durmaması her zaman daha değerli.
      * Claude seçimi -> zincir TEK HALKA. Ücretli bir halkanın altına ücretsiz
        yedek koymak cazip görünür ama iki şeyi birden bozardı: künye rozeti
        "Claude" derken bölümü Gemini çevirmiş olabilirdi, ve daha kötüsü, tersi
        yönde bir gün birinin "Gemini'nin altına Claude koyalım" demesinin önü
        açılırdı — sessiz harcamanın kapısı. Claude çeviremezse hata verir.

    Tekrar elenir ve sıra korunur. Tanınmayan/boş bir seçim SESSİZCE yok sayılır:
    ayar tablosunda elle bozulmuş bir değer, her isteği 404'e çarpan bir birinci
    halka yaratırdı ve arıza "model meşgul" kılığına girerdi.
    """
    if secili not in SECILEBILIR_ADLAR:
        return DEFAULT_MODELS
    if _claude_modeli(secili):
        return (secili,)
    # Vertex (ücretli) seçilince de başa geçer ve ücretsiz halkalar YEDEK kalır:
    # ücretliden ücretsize inmek para harcatmaz (bkz. VERTEX bölümü). Tersi —
    # ücretsiz zincirin Vertex'e inmesi — DEFAULT_MODELS'te olmadığı için imkânsız.
    # Gemini 4 seçiliyse araya ÜCRETLİ 3.1 Pro girer (2026-11-27, kullanıcı kararı):
    # bu deneme hesabında dört Gemini 4 de aynı anda 429 verirken 3.1 Pro açık döndü.
    yedek = (GEMINI4_YEDEK_MODELI,) if secili.startswith("vertex/gemini-4-") else ()
    if secili == WAYFINDER_MODELI:
        # Sahte halkanın ardından esas aday: bölüm dışındaki yollar oradan başlar.
        yedek = (WAYFINDER_ADAYLARI[0],)
    return tuple(dict.fromkeys((secili, *yedek, *DEFAULT_MODELS)))


def secili_zincir() -> tuple[str, ...]:
    """Ayardaki seçime göre model zinciri — zincirin TEK çözüm noktası.

    Zinciri çağrı yerlerine tek tek geçirmek yerine burada çözülmesinin sebebi
    somut: zinciri kullanan BEŞ yol var (okuma, prefetch, toplu çeviri, içe
    aktarılan sayfa, sözlük terim önerisi) ve bu projede aynı kuralın birden çok
    yerde yazılması defalarca ayrışmayla sonuçlandı (künye alanları, motor adı).
    Biri güncellenmeyi unutulursa kullanıcı "modeli değiştirdim ama bazı bölümler
    hâlâ eskisiyle çevriliyor" derdi ve sebebi görünmez olurdu.

    DB okunamazsa varsayılan zincire düşülür: bir ayar okuma hatası çevirinin
    tamamını durdurmamalı.
    """
    try:
        secili = _ayarlar.get(MODEL_AYAR_ANAHTARI, VARSAYILAN_MODEL)
    except sqlite3.Error:
        return DEFAULT_MODELS
    return zincir_kur(secili)


# Sözlük "Öner" düğmesinin ayrı modeli (2026-11-24, kullanıcı isteği): seçili zincir Argon
# iken 429 + 3.6 Flash 503 öneriyi 18-72 sn bekletiyor ya da hiç getirmiyordu. Ölçüm
# (sunucu, 3 terim): 3.8 Flash 1,5-2 sn ve doğru; 3.1 Pro önizleme 4,5-5,8 sn aynı sonuç.
ONERI_AYAR_ANAHTARI = "oneri_modeli"


def oneri_zinciri() -> tuple[str, ...]:
    """Terim önerisi zinciri: kayıtlı `oneri_modeli` tanınıyorsa onunla, yoksa seçili zincir."""
    try:
        ayri = (_ayarlar.get(ONERI_AYAR_ANAHTARI, "") or "").strip()
    except sqlite3.Error:
        ayri = ""
    return zincir_kur(ayri) if ayri in SECILEBILIR_ADLAR else secili_zincir()

# Kalite denetiminin ayrı modeli (2026-12-14, kullanıcı isteği). Boşsa denetimi çeviri
# zinciri yapar. Seçiliyse önde durur; çeviri zinciri yedek kalır, denetim kaybolmaz.
KALITE_AYAR_ANAHTARI = "kalite_modeli"
KALITE_MODELLERI = {
    "bedrock/anthropic.claude-sonnet-5": "Sonnet 5 · AWS",
    "claude-sonnet-5": "Sonnet 5 · Anthropic",
}


def kalite_secenekleri() -> list[dict]:
    """Abonelik önde, sonra Sonnet 5, sonra seçilebilir her model."""
    secenekler = ([{"ad": ad, "etiket": etiket} for ad, etiket in KALITE_MODELLERI.items()]
                  + [{"ad": m["ad"], "etiket": m["etiket"]} for m in SECILEBILIR_MODELLER])
    return sorted(secenekler, key=lambda m: not m["ad"].startswith(ABONELIK_ONEKI))


def _secimli_zincir(anahtar: str, models) -> tuple[str, ...]:
    """Ayarda seçili ayrı model önde, verilen zincir yedekte; boş ya da tanınmayan seçim zinciri değiştirmez.
    Seçilen ABONELİK modeliyse yedekte yalnız ücretsizler kalır: limit dolunca para harcanmaz (kullanıcı, 2026-12-23)."""
    try:
        ayri = (_ayarlar.get(anahtar, "") or "").strip()
    except sqlite3.Error:
        ayri = ""
    bilinen = {m["ad"] for m in kalite_secenekleri()}
    if ayri not in bilinen:
        return tuple(models)
    if ayri.startswith(ABONELIK_ONEKI):
        models = (*(m for m in models if not _ucretli_modeli(m)), *DEFAULT_MODELS)
    return tuple(dict.fromkeys((ayri, *models)))


def kalite_zinciri(models: tuple[str, ...]) -> tuple[str, ...]:
    return _secimli_zincir(KALITE_AYAR_ANAHTARI, models)


# Paragraf onarım modeli (2026-12-17, kullanıcı isteği): kalite denetimi ve sözlük doğrulaması
# gibi ayrı seçilir. Paragrafı yeniden yazan her yol bunu kullanır: kalite onarımı; kalıntı,
# alfabe, sözlük, karşılık, sayı ve anlam onarımı; okurun paragraf önerisi (yeniden çevir, onar)
# ve kuralın eski bölümlere uygulanması. Denetim ve onarımın doğrulaması kalite modelinde kalır,
# son tur `YEDEK_AYAR_ANAHTARI`. Boşsa eski düzen; seçiliyse önde durur, eski zincir yedek kalır.
PARAGRAF_ONARIM_AYAR_ANAHTARI = "paragraf_onarim_modeli"


def paragraf_onarim_zinciri(models) -> tuple[str, ...]:
    return _secimli_zincir(PARAGRAF_ONARIM_AYAR_ANAHTARI, models)


def paragraf_onarim_modeli_ayarla(ad: str) -> None:
    if ad and ad not in {m["ad"] for m in kalite_secenekleri()}:
        raise ValueError(ad)
    _ayarlar.set(PARAGRAF_ONARIM_AYAR_ANAHTARI, ad)


# Türkçe cilalama modeli (2026-12-22, kullanıcı isteği): boşsa çeviri zinciri kendi metnini cilalar.
CILALAMA_AYAR_ANAHTARI = "cilalama_modeli"


def cilalama_zinciri(models) -> tuple[str, ...]:
    zincir = _secimli_zincir(CILALAMA_AYAR_ANAHTARI, models)
    # Abonelik limiti dolunca ücretli modele düşülmesin: cilalama atlanır, çeviri olduğu gibi kalır.
    return zincir[:1] if zincir and zincir[0].startswith(ABONELIK_ONEKI) else zincir


# Anahtar yokluğu TEK yerden anlatılır: mesaj beş ayrı çağrı yerinde kopyalanmıştı ve
# sağlayıcılar kaldırılınca hepsi "ya da MISTRAL_API_KEY ekleyin" demeye devam ederdi.
ANAHTAR_YOK_MESAJI = (
    "Çeviri için API anahtarı yok: .env dosyasına GEMINI_API_KEY ekleyin."
)

# ---------------------------------------------------------------------------
# ANAHTAR HAVUZU — birden çok Gemini anahtarı, SIRAYLA
# ---------------------------------------------------------------------------
# UYARI, önce bunu oku: Gemini'nin ücretsiz kotası PROJE başınadır, ANAHTAR başına
# DEĞİL. Aynı Google Cloud projesinden üretilmiş iki anahtar AYNI RPM/RPD havuzundan
# içer ve ikincisi hiçbir şey kazandırmaz — birincisi 429 alırsa ikincisi de alır.
# Havuzun anlamlı olması için anahtarların AYRI PROJELERDEN gelmesi gerekir.
#
# Değişken adı ESNEK tutulur (`GEMINI_API_KEY`, `GEMINI2_API_KEY`,
# `GEMINI_API_KEY_3`…): tek bir kanonik ad dayatmak, `.env`'i elle düzenleyen
# kullanıcının anahtarı sessizce görünmez kılmasına yol açardı — ve arıza "kota dolu"
# kılığına girerdi. Sıra addaki SAYIDAN gelir; sayı taşımayan ad birinci sayılır.
_ANAHTAR_DESENI = re.compile(r"^GEMINI_?(\d*)_?API_KEY_?(\d*)$")


def _anahtar_sirasi(ad: str) -> tuple[int, str]:
    """`GEMINI_API_KEY` -> 1, `GEMINI2_API_KEY` -> 2, `GEMINI_API_KEY_3` -> 3."""
    eslesme = _ANAHTAR_DESENI.match(ad)
    no = (eslesme.group(1) or eslesme.group(2) or "1") if eslesme else "1"
    return (int(no) if no.isdigit() else 1, ad)


def gemini_anahtar_degiskenleri() -> list[str]:
    """Ortamdaki Gemini anahtar değişkenlerinin ADLARI, deneme sırasıyla.

    Testler için de gerekli: "anahtarsız reddedilir" iddiaları TÜM anahtar
    değişkenlerini silmeli. Adları tek tek yazmak, ikinci bir anahtar eklendiğinde
    testi geliştiricinin makinesindeki `.env`'e bağımlı kılardı (`server` importu
    `.env`i pytest sürecine yüklüyor).
    """
    adlar = [
        ad
        for ad, deger in os.environ.items()
        if _ANAHTAR_DESENI.match(ad) and (deger or "").strip()
    ]
    return sorted(adlar, key=_anahtar_sirasi)


def anahtar_degiskenleri() -> list[str]:
    """Çeviriyi mümkün kılan TÜM anahtar değişkenlerinin adları (Gemini + Claude + NVIDIA + SandBase + OrcaRouter + Cohere + Experiential Labs).

    Testler için TEK doğru kaynak: "anahtarsız reddedilir" iddiaları bunların
    hepsini silmeli. Adları tek tek yazmak, yeni bir sağlayıcı ya da üçüncü bir
    anahtar eklendiğinde testi sessizce geliştiricinin `.env`ine bağımlı kılar
    (`server` importu onu pytest sürecine yüklüyor) — bu proje o tuzağa bir kez
    düştü ve testler geliştiricinin makinesinde geçip başka yerde kalıyordu.
    """
    return gemini_anahtar_degiskenleri() + [
        ad
        for ad in CLAUDE_ANAHTAR_ENVLERI + NVIDIA_ANAHTAR_ENVLERI + SANDBASE_ANAHTAR_ENVLERI
        + ORCA_ANAHTAR_ENVLERI + COHERE_ANAHTAR_ENVLERI + EXPLABS_ANAHTAR_ENVLERI
        + OPENROUTER_ANAHTAR_ENVLERI + BEDROCK_ANAHTAR_ENVLERI
        + CLOUDFLARE_ANAHTAR_ENVLERI + CLOUDFLARE_HESAP_ENVLERI + OPENAI_ANAHTAR_ENVLERI
        + (VERTEX_PROJE_ENV, ABONELIK_ANAHTAR_ENVI)
        if (os.getenv(ad) or "").strip()
    ]


def gemini_anahtarlari(birincil: str | None = None) -> list[str]:
    """Kullanılacak anahtarlar, DENEME SIRASIYLA; tekrar elenir.

    ``birincil`` (çağrı zincirinden gelen `api_key`) daima ilk sıradadır: sunucu onu
    `GEMINI_API_KEY`'den okuyor, yani normalde ortamdaki ilk anahtarla aynıdır ve
    tekrar eleme sırayı bozmadan tek kayda indirir. Testlerin açıkça geçtiği anahtar
    da böylece ortamdakinin ÖNÜNE geçer.
    """
    sirali: list[str] = []
    adaylar = [birincil or ""]
    adaylar += [os.environ[ad] for ad in gemini_anahtar_degiskenleri()]
    for deger in adaylar:
        deger = (deger or "").strip()
        if deger and deger not in sirali:
            sirali.append(deger)
    return sirali


# Kota dolan anahtar SOĞUMAYA alınır: aynı bölümün sonraki parçaları o anahtara boşuna
# gitmesin (bir bölüm birden çok parça, her parça ayrı istek).
#
# Süre neden 60 sn: Gemini'nin 429'u ya DAKİKALIK (RPM) ya da GÜNLÜK (RPD) sınırdan
# gelir ve ikisi yanıttan ayırt edilemez. 60 sn dakikalık sınırı TAM karşılar; günlük
# sınırda ise dakikada bir boşa istek maliyeti bırakır (ucuz, ve gün dönümünde
# kendiliğinden düzelir). Alternatifi — uzun soğuma — dakikalık bir tökezlemede
# anahtarı gün boyu kaybettirirdi, ki asıl kaçınılan şey o.
#
# Soğuma MODEL BAŞINADIR: Gemini'nin günlük kotası model başına ayrı tutulur, yani
# 3.6-flash'ta tükenen anahtar 3.5-flash'ta hâlâ çalışır. Tek bir "anahtar bitti"
# bayrağı, çalışan halkaları da kapatırdı.
ANAHTAR_SOGUMA_SN = 60.0
_ANAHTAR_SOGUMA: dict[tuple[int, str], float] = {}
# Ardışık TÜKENİŞ sayacı, MODEL başına: doygunluk modele aittir (503 beş anahtarda
# aynı anda çıkıyor), anahtara değil. Başarılı bir yanıt sayacı sıfırlar.
_GECICI_SAYAC: dict[str, int] = {}
# Soğumanın SEBEBİ, yalnız hata mesajı için. İki sebep ayırt edilmezse mesaj
# "kota soğumasında" der ve kullanıcı arızayı kota tarafında arar — bu projede
# yanlış teşhis eden mesajın bedeli bir kez ödendi (404 dalı, 2026-09-15).
_SOGUMA_SEBEBI: dict[tuple[int, str], str] = {}


def _hata_govdesi(hata: Exception) -> dict:
    """429/4xx yanıtının JSON gövdesi; okunamazsa boş sözlük."""
    ham = getattr(hata, "details", None)
    if isinstance(ham, dict) and ham:
        return ham
    metin = str(hata)
    basla = metin.find("{")
    if basla < 0:
        return {}
    try:
        cozulen = json.loads(metin[basla:])
    except (ValueError, TypeError):
        return {}
    return cozulen if isinstance(cozulen, dict) else {}


def gunluk_kota_mi(hata: Exception) -> bool:
    """429 GÜNLÜK sınırdan mı geldi? Ayrımı yalnız `quotaId` söyler.

    Gemini kota aşımını iki ayrı sınırdan verir ve HTTP kodu ikisinde de 429:
      * DAKİKALIK (RPM/TPM) — bir dakika içinde kendiliğinden açılır.
      * GÜNLÜK    (RPD)     — Pasifik gece yarısına kadar KAPALI kalır.
    Gerçek gövde (2026-09-09 ölçümü, `gemini-3.6-flash`):
        quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier
        quotaValue: 20
    """
    return kota_ayrintisi(hata)["tur"] == "gunluk"


def _hata_ayrintilari(hata: Exception) -> list[dict]:
    govde = _hata_govdesi(hata)
    err = govde.get("error", govde) if isinstance(govde, dict) else {}
    if not isinstance(err, dict):
        return []
    return [a for a in (err.get("details") or []) if isinstance(a, dict)]


def kota_ayrintisi(hata: Exception) -> dict:
    """429 gövdesinin YAPILANDIRILMIŞ kısmı: tür, sınır, kota kimliği, bekleme.

    ``tur``: "gunluk" (quotaId'de PerDay) · "dakikalik" (PerMinute) · None (gövde
    okunamadı ya da ikisi de yok). Üçüncü durum AYRI tutulur: çeviri yolu onu
    dakikalık sayar (bir dakika erken denemek ucuzdur), ama API durum paneli
    "belirsiz" demeli — tahmini gözlem gibi sunmak, 2026-09-18'de tam olarak
    ayıklamaya çalıştığımız belirsizliği yeniden üretirdi.
    Ham gövde SAKLANMAZ; yalnız bu alanlar kayda girer.
    """
    sonuc: dict = {"tur": None, "sinir": None, "kimlik": None, "yeniden_sn": None}
    ihlaller: list[dict] = []
    for ayrinti in _hata_ayrintilari(hata):
        tip = (ayrinti.get("@type") or "").split(".")[-1]
        if tip == "QuotaFailure":
            ihlaller += [i for i in ayrinti.get("violations") or [] if isinstance(i, dict)]
        elif tip == "RetryInfo":
            try:
                sonuc["yeniden_sn"] = float(str(ayrinti.get("retryDelay") or "").rstrip("s"))
            except ValueError:
                pass

    def _kimlik(ihlal: dict) -> str:
        return ihlal.get("quotaId") or ihlal.get("quotaMetric") or ""

    # Birden çok ihlal gelirse GÜNLÜK kazanır: açılma süresini o belirler.
    secilen = (
        next((i for i in ihlaller if "PerDay" in _kimlik(i)), None)
        or next((i for i in ihlaller if "PerMinute" in _kimlik(i)), None)
        or (ihlaller[0] if ihlaller else None)
    )
    if secilen is not None:
        kimlik = _kimlik(secilen)
        sonuc["kimlik"] = kimlik or None
        if "PerDay" in kimlik:
            sonuc["tur"] = "gunluk"
        elif "PerMinute" in kimlik:
            sonuc["tur"] = "dakikalik"
        try:
            sonuc["sinir"] = int(secilen.get("quotaValue"))
        except (TypeError, ValueError):
            pass
    return sonuc


def anahtar_reddi_mi(kod: int | None, hata: Exception) -> bool:
    """Hata ANAHTARA mı bağlı (geçersiz/iptal/izinsiz)? Öyleyse sıradaki anahtar.

    401/403 her zaman anahtara bağlıdır. 400 ise İKİ ayrı şeydir: Gemini geçersiz
    anahtarı 400 INVALID_ARGUMENT + ``reason: API_KEY_INVALID`` ile bildirir, ama
    gerçek bir istek hatası da (bozuk parametre) 400 döner ve o her anahtarda aynı
    sonucu verir. Yalnız ilki anahtara bağlıdır.
    """
    if kod in (401, 403):
        return True
    if kod != 400:
        return False
    if any(a.get("reason") == "API_KEY_INVALID" for a in _hata_ayrintilari(hata)):
        return True
    return "API_KEY_INVALID" in str(hata) or "API key not valid" in str(hata)


def pasifik_gece_yarisina_kalan() -> float:
    """GÜNLÜK kotanın sıfırlanmasına kalan saniye (yaz saatine duyarlı)."""
    simdi = datetime.now(timezone.utc)
    pas = None
    if ZoneInfo is not None:
        try:
            pas = simdi.astimezone(ZoneInfo("America/Los_Angeles"))
        except Exception:  # noqa: BLE001 — tzdata yoksa sabit ofsete düş
            pas = None
    if pas is None:
        pas = simdi.astimezone(timezone(timedelta(hours=-8)))
    ertesi = (pas + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    # Alt sınır: saat tam gece yarısıysa soğuma sıfıra düşüp anlamsızlaşmasın.
    return max(ANAHTAR_SOGUMA_SN, (ertesi - pas).total_seconds())


def _kota_soguma_suresi(hata: Exception) -> float:
    """Kotanın TÜRÜNE göre soğuma: günlükse gün sonuna, değilse bir dakika.

    Sabit 60 sn iken günlük kotası dolan anahtar DAKİKADA BİR yeniden deneniyor,
    her bölüm ona boş bir istek daha atıyor ve kullanıcı bunu bekleme olarak
    ödüyordu. Ayrıştırılamayan gövdede DAKİKALIK varsayılır: yanlış tarafta hata
    yapmak (bir dakika erken denemek) anahtarı gün boyu kaybetmekten ucuzdur.
    """
    return pasifik_gece_yarisina_kalan() if gunluk_kota_mi(hata) else ANAHTAR_SOGUMA_SN


def _sogumada(indeks: int, model: str) -> bool:
    return _ANAHTAR_SOGUMA.get((indeks, model), 0.0) > time.monotonic()


def _sogut(
    indeks: int, model: str, sure: float | None = None, sebep: str = "kota"
) -> None:
    _ANAHTAR_SOGUMA[(indeks, model)] = time.monotonic() + (
        ANAHTAR_SOGUMA_SN if sure is None else sure
    )
    _SOGUMA_SEBEBI[(indeks, model)] = sebep


def _gecici_soguma_suresi(model: str) -> float:
    """Ardışık tükeniş sayısına göre üstel süre; sayacı ARTIRIR (tükeniş başına bir kez)."""
    sayi = _GECICI_SAYAC.get(model, 0) + 1
    _GECICI_SAYAC[model] = sayi
    return min(GECICI_SOGUMA_TABAN_SN * (2 ** (sayi - 1)), GECICI_SOGUMA_TAVAN_SN)


def _gecici_sogut(indeksler: set[int], model: str) -> None:
    """Model bu çağrıda HİÇ çeviremedi → 503 veren anahtarları o modelde soğut.

    Soğutma tek bir 503'e değil, modelin TÜKENMESİNE bağlıdır: ölçüm (2026-09-09)
    503'ün bir anahtarda çıkarken diğerlerinin AYNI ANDA açık dönebildiğini
    gösterdi, orada soğutmak sağlam anahtarı sebepsiz kaybetmek olurdu. Havuz
    çeviriyi tamamladıysa doygunluk yok demektir ve buraya hiç gelinmez.
    """
    if not indeksler:
        return
    sure = _gecici_soguma_suresi(model)
    for indeks in indeksler:
        _sogut(indeks, model, sure, sebep="gecici")


def anahtar_sogumalarini_temizle() -> None:
    """Soğuma hafızası modül düzeyinde ve SÜREÇ ÖMÜRLÜDÜR; testler sıfırlamalı."""
    _ANAHTAR_SOGUMA.clear()
    _GECICI_SAYAC.clear()
    _SOGUMA_SEBEBI.clear()
    _GERI_YUKLENEN.clear()


# Soğuma YENİDEN BAŞLATMAYA dayanır (2026-09-18). Bellekteki soğuma monotonic saate
# bağlı ve süreçle birlikte ölüyordu: günlük kotası dolan anahtar her restart'tan
# sonra yeniden deneniyor, her model için bir boş 429 daha yiyordu. Bitiş kayıtta
# UTC epoch olarak durur (`api_durum.api_son.soguma_bitis`) ve süreç o anahtar
# listesini İLK kez gördüğünde monotonic saate çevrilerek geri yüklenir. Eşleme
# anahtar KİMLİĞİYLE yapılır, sırayla değil: `.env` yeniden sıralanırsa soğuma yanlış
# anahtara taşınmasın. Geçmiş bitişler aktif engel sayılmaz.
_GERI_YUKLENEN: set[tuple[str, ...]] = set()


def _sogumalari_geri_yukle(kimlikler: list[str]) -> None:
    anahtar = tuple(kimlikler)
    if not anahtar or anahtar in _GERI_YUKLENEN:
        return
    _GERI_YUKLENEN.add(anahtar)
    duvar, mono = time.time(), time.monotonic()
    for kimlik, model, bitis in api_durum.aktif_sogumalar(duvar):
        if kimlik not in kimlikler:
            continue  # anahtar .env'den çıkarılmış: kullanımı yeni anahtara TAŞINMAZ
        yer = (kimlikler.index(kimlik), model)
        hedef = mono + (bitis - duvar)
        if _ANAHTAR_SOGUMA.get(yer, 0.0) < hedef:
            _ANAHTAR_SOGUMA[yer] = hedef


def aktif_soguma_bitisleri(kimlikler: list[str]) -> dict[tuple[str, str], float]:
    """API durum paneli için: ÇEVİRİ YOLUNUN kendi soğumaları, UTC epoch olarak.

    Panel ayrı bir kaynağa (yalnız veritabanına) baksaydı iki yer ayrışabilirdi:
    panel "soğumada" derken çeviri o anahtarı deniyor olurdu. Süreç yeni açıldıysa
    ve henüz çeviri yapılmadıysa bellek boştur; önce kayıttan geri yüklenir
    (Google'a istek atmaz).
    """
    _sogumalari_geri_yukle(kimlikler)
    duvar, mono = time.time(), time.monotonic()
    return {
        (kimlikler[i], model): duvar + (bitis - mono)
        for (i, model), bitis in list(_ANAHTAR_SOGUMA.items())
        if bitis > mono and 0 <= i < len(kimlikler)
    }


# ---------------------------------------------------------------------------
# ANAHTAR ROTASYONU — her istek SONRAKİ anahtardan başlar (2026-09-09)
# ---------------------------------------------------------------------------
# Eskiden her istek DAİMA #1'den başlıyordu ve havuz ancak arıza hâlinde işe
# yarıyordu. Ölçüm bunun neden pahalı olduğunu gösterdi: Gemini'nin ücretsiz
# günlük kotası model başına 20 istek / PROJE (429 gövdesinden okundu —
# `GenerateRequestsPerDayPerProjectPerModel-FreeTier`, quotaValue 20). Yani ilk
# anahtar erken tükeniyor, sonraki HER istek önce ona çarpıp 429 yiyor, soğuma
# yazıyor, ancak sonra #2'ye geçiyordu. Beş anahtarlı bir havuzda bile yük tek
# anahtara yığılıyor ve kotanın dörtte beşi boşta duruyordu.
#
# Rotasyon yükü havuza EŞİT dağıtır: istek başına başlangıç indeksi bir kayar,
# yani bir sonraki bölüm bir sonraki anahtardan başlar. Soğumanın YERİNE geçmez
# — sırası gelen anahtar kotadaysa yine atlanır.
_ROTASYON = 0


def _sonraki_baslangic(sayi: int, model: str | None = None) -> int:
    """Bu isteğin başlayacağı anahtar indeksi; her çağrıda bir ilerler.

    Soğumadaki (kotası dolu) anahtar başlangıç olarak SEÇİLMEZ ve sırayı da
    tüketmez. Döngü onu zaten atlıyordu, ama rotasyon sayacı bir tur harcadığı
    için sağlam anahtarlara eşitsiz dağılıyordu: üç anahtarın biri kotadayken
    dört istek kalan ikiliye 3/1 gidiyordu.
    """
    global _ROTASYON
    if sayi <= 1:
        return 0
    for _ in range(sayi):
        deger = _ROTASYON % sayi
        _ROTASYON += 1
        if model is None or not _sogumada(deger, model):
            return deger
    return _ROTASYON % sayi  # hepsi soğumada: sıradan devam, döngü zaten atlar


def anahtar_rotasyonunu_sifirla() -> None:
    """Rotasyon sayacı modül düzeyinde ve SÜREÇ ÖMÜRLÜDÜR; testler sıfırlamalı."""
    global _ROTASYON
    _ROTASYON = 0


def _gemini_fabrikasi(api_key: str | None):
    """Gemini istemcilerini TEMBEL kuran fabrika (anahtar havuzu üzerinden).

    ``fabrika(indeks)`` o sıradaki anahtarın istemcisini verir; istemci ancak
    gerçekten kullanılacağı anda kurulur. Peşinen kurmak, hiç inilmeyen bir halka
    için bile anahtarı zorunlu kılardı.

    ``fabrika.anahtar_sayisi`` çağıranın kaç anahtar deneyebileceğini söyler —
    `_generate_once_with_retry` KOTA (429) durumunda bu sayıya kadar döner.

    Anahtar yoksa fabrika ÇAĞRILDIĞINDA hata verir, kurulurken değil: zincir o
    halkayı atlayıp devam edebilsin diye.
    """
    anahtarlar = gemini_anahtarlari(api_key)
    tutulan: dict[int, genai.Client] = {}
    # Kayıt için kalıcı kimlikler (değer değil, özet) — bkz. `api_durum`.
    kimlikler = [api_durum.anahtar_kimligi(a) for a in anahtarlar]
    _sogumalari_geri_yukle(kimlikler)

    def fabrika(indeks: int = 0) -> genai.Client:
        if indeks >= len(anahtarlar):
            raise TranslateError(ANAHTAR_YOK_MESAJI)
        if indeks not in tutulan:
            tutulan[indeks] = genai.Client(
                api_key=anahtarlar[indeks],
                http_options=types.HttpOptions(
                    timeout=GEMINI_ISTEK_ZAMAN_ASIMI_MS,
                    # Tekrarı havuz yönetir; SDK içinde gizli tekrar yapılmasın.
                    retry_options=types.HttpRetryOptions(attempts=1),
                ),
            )
        return tutulan[indeks]

    fabrika.anahtar_sayisi = len(anahtarlar)
    fabrika.anahtar_kimlikleri = kimlikler
    return fabrika


def _anahtar_kimligi(client_factory, indeks: int) -> str:
    """Kayıttaki anahtar kimliği; kimlik taşımayan (test) fabrikada sıra adı."""
    kimlikler = getattr(client_factory, "anahtar_kimlikleri", None)
    if kimlikler and 0 <= indeks < len(kimlikler):
        return kimlikler[indeks]
    return f"sira{indeks + 1}"


def motor_adi(model: str | None) -> str | None:
    """Künyenin MOTOR alanı: bölümü çeviren sağlayıcı.

    Tek motor kaldı (Gemini), ama alan çağrı yerlerinde SABİT YAZILMAZ. Bir dönem tam
    olarak öyle yapılmıştı ("tek motor kaldığından sabit") ve ikinci bir sağlayıcı
    zincire girince bu doğrudan YANLIŞ bilgiye dönüştü: Mistral'in çevirdiği bölüm
    rozette "GEMINI ile çevrildi" diyordu. Künyeyi üreten DÖRT nokta da bu tek tanımı
    çağırır, böylece motor bir daha değişirse tek satır güncellenir.

    DB'de eski `mistral`/`claude` satırları duruyor; onlar yazıldıkları anda
    saklandığı için etkilenmez (okuyucu rozeti değeri olduğu gibi gösterir).
    """
    if not model:
        return None
    # Parcalar farkli halkalara dusmus olabilir (" + " ile birlesik gelir); sira
    # korunur, tekrar elenir. Claude TEK HALKALI oldugu icin pratikte karisik bir
    # kunye uretmez, ama kural tek yerde dursun diye ayrim burada yapilir.
    def _saglayici(m: str) -> str:
        if _claude_modeli(m):
            return "gemini" if CLAUDE_MODELLER[m].get("agy") else "claude"
        if _nvidia_modeli(m):
            return "nvidia"
        if _sandbase_modeli(m):
            return "sandbase"
        if _orca_modeli(m):
            return "orca"
        if _cohere_modeli(m):
            return "cohere"
        if _explabs_modeli(m):
            return "explabs"
        if _cloudflare_modeli(m):
            return "cloudflare"
        if _openai_modeli(m):
            return "openai"
        if _openrouter_modeli(m):
            return "openrouter"
        if _bedrock_modeli(m):
            return "bedrock"
        return "gemini"

    return " + ".join(
        dict.fromkeys(_saglayici(m) for m in model.split(" + ") if m)
    ) or None


def ceviri_anahtari_var_mi(api_key: str | None = None) -> bool:
    """Çeviri yapabilecek EN AZ BİR anahtar var mı?

    Kapı, çağrı zincirinden gelen anahtara ek olarak ORTAMI da sayar: ikinci anahtar
    yalnız `.env`'de duruyor olabilir ve onu görmeyen bir kapı, pekâlâ çalışabilecek
    bir kurulumu sebepsiz reddederdi.
    """
    return (
        bool(gemini_anahtarlari(api_key))
        or bool(claude_anahtari())
        or bool(abonelik_anahtari())
        or bool(nvidia_anahtari())
        or bool(sandbase_anahtari())
        or bool(orca_anahtari())
        or bool(cohere_anahtari())
        or bool(explabs_anahtari())
        or bool(cloudflare_anahtari())
        or bool(openai_anahtari())
        or bool(openrouter_anahtari())
        or bool(bedrock_anahtari())
        or bool(vertex_projesi())
    )

# Parça çıktısı modelin token sınırını aşıp çeviriyi kesmesin diye ölçülü tutulur.
# Büyük parça = daha az kopma noktası = bölüm içinde daha tutarlı üslup; sınırı
# `max_output_tokens` (aşağıda) koruyor, ölçümle 1600'den yükseltildi.
MAX_WORDS_PER_CHUNK = 2800
# Çıktı token tavanı açıkça verilir: varsayılan sınır parçanın ortasında kesilirse
# JSON bozulur ve kurtarma ayrıştırıcısına düşeriz (hizalama kaybı). Türkçe çeviri
# İngilizce kaynaktan ~1.4x token tutar; 2800 kelimelik parça için bolca pay bırakır.
MAX_OUTPUT_TOKENS = 32768
KALITE_DENETIM_TOKEN = 6144  # paragraf paketi denetim yanıtı için yeterli; bkz. kalite_uret
# DÜŞÜNME (thinking) MODELİN VARSAYILANINDA (2026-09-23, sunucu verisiyle ölçüldü).
# `None` = `thinking_config` HİÇ gönderilmez. 2026-09-22'de 0 yapılmıştı: ölçüm
# (yalnız gemini-2.5-flash, iki bölüm) hizalama, sözlük ihlali ve kalıntıyı
# değişmemiş, süreyi 65 -> 19 sn bulmuştu. Bir gün sonra iki arıza çıktı ve
# ikisini de o ölçüm GÖREMEZDİ:
#
#   * KOŞULLU kayıt uygulanamıyor. `Saint -> Aziz [KOŞUL: yalnız rütbe; gölgenin
#     ADI ise İngilizce kalır]` — 2.5-flash'ta gölgenin adı düşünme açıkken 44
#     paragrafın 44'ünde korunmuş, kapalıyken 21'in 5'inde "Aziz" olmuş. Kontrollü
#     A/B (bölüm 667, aynı prompt, tek değişken): bütçe 0 -> beş adın BEŞİ "Aziz",
#     varsayılan -> beşi de "Saint". Uyum denetimi koşullu kayıtları BİLEREK
#     ölçmüyor (`_denetlenebilir_terimler`), yani bu arıza hiçbir sayıya yansımadı.
#   * 3.x ailesinde sözlük uyumu ÇÖKEBİLİYOR — ölçülen model 2.5'ti, zincirin başı
#     3.6. Düşünme kapalıyken 3.6-flash bir bölümde 22 kayıtlı terimi İngilizce
#     bıraktı ("Sanctuary'ye", "Transcendent'a"), 3.5-flash aynı bölümün iki
#     koşusunda 5 ve 33 (rün bloğunu çevirmeden kopyaladı). Düşünme açıkken 3.6'nın
#     209 bölümünde yalnız biri ihlalliydi. Arıza OLASILIKSAL (aynı bölümün
#     kontrollü iki koşusu temiz çıktı), ama tek bozuk koşu kalıcı önbelleğe yazılır.
#
# Bedeli: bölüm başına ~40-60 sn (kapalıyken 12-18 sn) ve çıkışın ~%75'i düşünme
# tokeni. Okumanın gövdesi prefetch'ten geldiği için süre çoğunlukla görünmez.
#
# Sayı verilirse gönderilir (0 = kapalı). Ara değer (ör. 2048) ÖLÇÜLMEDEN
# kullanılmaz: ölçüm KOŞULLU kaydı ve 3.x modelini İÇERMELİ — ilk kapatma tam
# olarak bu iki boşluktan geçti. Claude yolu bu daldan geçmez (`_claude_uret`).
GEMINI_DUSUNME_BUTCESI: int | None = None
# ÇAĞRI BAŞINA düşünme ayarı (`ThinkingConfig` alanları, ör. {"thinking_level": "low"}).
# Yalnız yan işler (karakter defteri) kurar; çeviri yolu kurmaz, yani çeviri isteği aynen
# kalır. Global bütçeyi değiştirmek okumayı da etkilerdi.
_DUSUNME_AYARI: ContextVar[dict | None] = ContextVar("dusunme_ayari", default=None)
# Bölümler arası bağlam: önceki bölümün son kaç kelimelik Türkçesi yeni bölümün ilk
# parçasına verilir (zamir/hitap/sahne sürekliliği bölüm sınırında kopmasın).
PREV_CHAPTER_CONTEXT_WORDS = 160
RETRY_CODES = {500, 503}  # geçici sunucu hatası: aynı modelde tekrar dene
FALLBACK_CODES = {404, 429}  # model yok / kota doldu: bekleme, sıradaki modele geç
MAX_RETRIES = 3
GEMINI_ISTEK_ZAMAN_ASIMI_MS = 90_000
# Günlük kotası çok küçük modellerde bir çağrının en fazla kaç GERÇEK istek atacağı.
# Hydrogen ücretsizde proje başına günde 20 istek (429 gövdesi, 2026-12-08) ve 503 alan
# denemeler de kotadan düşüyor görünüyor: 2111 için 21 deneme kotaları boşuna yaktı.
# Sınıra varınca 503 veren anahtarlar soğur ve zincir sıradaki modele iner.
# Hydrogen: kullanıcı kararı, 2 deneme, her biri ayrı anahtar. Helium'a da aynısı: ilk kısa
# yoklaması 503 "high demand" aldı (2026-12-19), kotası bilinmiyor.
MODEL_DENEME_SINIRI = {"gemini-4-hydrogen": 2, "gemini-4-helium": 2}
# 503 SOĞUTMASI (2026-09-21, ölçüldü). 503'ün BEDAVA olduğu varsayılıyordu ve
# doygun model ısrarla deneniyordu. Sunucu verisi tersini söyledi: `gemini-3.6-flash`
# beş anahtarın BEŞİNDE de tam 20 denemede 429'a çarptı (ücretsiz günlük sınır
# 20/proje/model) ve o denemelerin neredeyse tamamı 503'tü — gün boyu 103 deneme
# harcandı, 2 bölüm çevrildi. Yani 503 dönen istek de günlük kotadan SAYILIYOR:
# doygun model kendi kotasını yakıyor ve akşam toparladığında kullanılamıyor.
#
# Süre ÜSTEL artar, çünkü doygunluk saatlerce sürebiliyor ama ara ara açılıyor
# (aynı gün 09:44-19:38 sürekli 503, arada 13:31'de bir başarı). Sabit kısa süre
# kotayı yakar, sabit uzun süre toparlanma anını kaçırır; üstel artış ilk denemeyi
# yakın tutar, ısrar eden doygunlukta aralığı açar. BAŞARIDA sayaç sıfırlanır —
# tek bir kötü dalga günün kalanında modeli sebepsiz uzakta tutmamalı.
GECICI_SOGUMA_TABAN_SN = 60.0
GECICI_SOGUMA_TAVAN_SN = 900.0
# Sözlük bu boyutun altındaysa parçaya süzme yapılmadan tamamı gönderilir.
GLOSSARY_FILTER_MIN = 40

# İçerik güvenlik filtreleri (kategori başına) — gevşetilebilir kategorileri kapat.
# Web romanlarda şiddet/karanlık tema sık; varsayılan filtreler yanlış-pozitif engeller.
# NOT: PROHIBITED_CONTENT bununla AŞILAMAZ (ayrı, kapatılamayan filtre) → o durumda
# yanıt boş gelir ve sıradaki modele düşülür (bir model engellerken başkası çevirebilir).
SAFETY_SETTINGS = [
    {"category": c, "threshold": "BLOCK_NONE"}
    for c in (
        "HARM_CATEGORY_HARASSMENT",
        "HARM_CATEGORY_HATE_SPEECH",
        "HARM_CATEGORY_SEXUALLY_EXPLICIT",
        "HARM_CATEGORY_DANGEROUS_CONTENT",
    )
]

# Yakın anlamlı sistem terimleri: model bunları birbirine karıştırıp sözlükteki bir
# karşılığı komşu kelimeye taşıyabiliyor (gözlenen: sözlükte "Tier -> Kademe" varken
# "level" de "kademe" çevrildi). Sabit ayrım listesi tutarlılığı bölümden bölüme korur.
# SÖZLÜK bunları EZER (kullanıcı kendi karşılığını yazarsa o geçerli).
CORE_TERM_HINTS = (
    ("level", "seviye"),
    ("tier", "kademe"),
    ("rank", "rütbe"),
    ("grade", "derece"),
    ("stage", "aşama"),
    ("class", "sınıf"),
    ("realm", "diyar"),
    ("skill", "beceri"),
    ("trait", "özellik"),
    ("attribute", "nitelik"),
)
_CORE_HINT_STR = ", ".join(f"{en} -> {tr}" for en, tr in CORE_TERM_HINTS)

# Bir kişiyi ad YERİNE GEÇEREK adlandıran lakap da İngilizce kalır. Gerçek bulgu
# (Shadow Slave 6. bölüm, 2026-08-23): anlatıcı gerçek adını bilmediği kişileri
# özelliklerine göre adlandırıyor (`Scholar`, `Shifty`, `Hero`). Kural "İngilizce
# kalan TEK sınıf gerçek kişi adları, UNVAN çevrilir" derken model bunları harfiyen
# unvan sayıp Türkçeleştirdi (`Kurnaz`, `Bilgin`, `Kahraman`) ve karşılık sözlüğe
# KURAL olarak yazıldı; sonraki bölüm de ona uydu. Model bunları `detected_names`
# kutusuna hiç önermedi, yani süzgeçlerin eleyeceği bir şey yoktu — boşluk kuraldaydı.
#
# Ölçüt DAR tutulur: belirteç ('a/an/the') alan ya da bir SINIFI anlatan sözcük
# lakap DEĞİLDİR. Aksi halde `an Aspirant` / `the Awakened` gibi sistem terimleri de
# İngilizce'ye kaçardı — bu, düzeltmeye çalıştığımız hatadan daha büyük bir zarar.
#
# ÜÇ talimat da (çeviri, okurken terim önerisi, bakım aracının sınıflandırması) bu
# TEK metni kullanır: üçü ayrışırsa aynı kitapta iki farklı politika oluşur.
LAKAP_KURALI = (
    "- LAKAP ÖLÇÜTÜ (ad mı, kategori unvanı mı): sözcük büyük harfle başlıyor, TEK "
    "belirli bir kişiyi gösteriyor ve önünde 'a/an/the' YOKSA cümlede tıpkı bir ad "
    "gibi duruyor demektir -> LAKAPTIR, İngilizce kalır ('Scholar nodded' -> "
    "'Scholar başını salladı'; 'Hero drew his sword' -> 'Hero kılıcını çekti'). "
    "Önünde belirteç varsa YA DA bir sınıfı/kategoriyi anlatıyorsa lakap DEĞİLDİR, "
    "çevrilir ('an Aspirant' -> 'bir Aday', 'the Awakened' -> 'Uyanmışlar', "
    "'a scholar arrived' -> 'bir bilgin geldi'). Aynı sözcük bir cümlede lakap, "
    "başkasında cins isim olabilir; ölçüt BELİRTEÇ ve tek-kişi göndergesidir.\n"
)

# GERÇEK AD politikası (2026-10-15, kullanıcı kararı: "gerçek adlar Türkçe yazılacak"). Kişi adı
# istisnası yalnız kişinin KENDİ adıdır; Büyü'nün verdiği anlamlı ad çevrilir. Çeviri, terim önerisi,
# sözlük sınıflama ve otomatik doğrulama bunu taşır; ayrışırlarsa aynı kitapta iki politika oluşur.
GERCEK_AD_KURALI = (
    "- GERÇEK AD (True Name): Büyü'nün/sistemin bir kişiye verdiği, anlamı olan ad "
    "(rünlerde 'True Name: Lost from Light'; Changing Star, Song of the Fallen) kişiyi "
    "adlandırsa da İngilizce KALMAZ, anlamıyla Türkçeye çevrilir (Işıktan Mahrum, Değişen "
    "Yıldız, Düşmüşlerin Şarkısı) ve karakter adı SAYILMAZ. Kişinin kendi "
    "adı (Sunny, Nephis, Sunless) bu kurala girmez, İngilizce kalır.\n"
)

# LAKAP VE AİLE ADI politikası (2026-11-24, kullanıcı kararı: "sadece kişinin adı İngilizce, diğer
# her şey mümkünse Türkçe"). Doğrulama talimatı "lakaplar İngilizce korunur" diyordu ve adı BİLİNEN
# kişinin lakabını da İngilizce tutmaya itiyordu (`Shield Wall` = Saint Rivalen, `Dark Dancer`,
# `Lightslayer` hep bu notla incelemeye düştü). İngilizce kalan lakap YALNIZ LAKAP ÖLÇÜTÜ'nü geçen,
# adı bilinmeyen birinin adı yerine geçen lakaptır (Scholar, Hero). Aile/soyadı kişi adıdır: aile
# adından gelen klan İngilizce kalır, anlamlı sözcükten gelen klan çevrilir. Çeviri, terim önerisi
# ve doğrulama bu TEK metni kullanır.
LAKAP_AILE_KURALI = (
    "- Adı BİLİNEN bir kişinin lakabı, unvanı ve takma adı İngilizce KALMAZ, anlamıyla Türkçeye "
    "çevrilir ('Shield Wall' (Saint Rivalen) -> 'Kalkan Duvarı', 'Dark Dancer' -> 'Karanlık "
    "Dansçı', 'Mad Prince' -> 'Deli Prens'). İngilizce kalan tek lakap, adı bilinmeyen birinin "
    "adı yerine geçen ve LAKAP ÖLÇÜTÜ'nü geçen lakaptır (Scholar, Hero).\n"
    "- Aile adı ve soyadı KİŞİ ADIDIR, İngilizce kalır; aile adından gelen klan ve hane adı da "
    "İngilizce kalır, yalnız 'klan/hane' sözcüğü çevrilir ('Song Clan' -> 'Song Klanı', 'Clan "
    "Valor' -> 'Valor Klanı', 'Great Clan Valor' -> 'Büyük Valor Klanı'). Anlamlı bir sözcükten "
    "oluşan klan adı çevrilir ('Shadow Clan' -> 'Gölge Klanı', 'Immortal Flame clan' -> "
    "'Ölümsüz Alev Klanı').\n"
)

SYSTEM_INSTRUCTION = (
    "Sen profesyonel bir İngilizce'den Türkçe'ye web roman çevirmenisin.\n"
    "Kurallar:\n"
    "- Akıcı, doğal Türkçe üret. Birebir söz dizimi değil, kaynak anlamı koru.\n"
    # Ölçülen arıza (2026-09-05, shadow-slave önbelleği): hizalama TUTTUĞU hâlde
    # tek tek paragraflar İngilizce dönüyordu — #179/#181/#188 tam, #58/#177/#194
    # cümle başındaki bağlaç ya da yardımcı fiil kalıntısı. Prompt paragraf
    # DÜZENİNİ ("her paragrafın başına [[n]] koy") şart koşuyordu ama hiçbir
    # maddesi paragrafın ÇEVRİLMİŞ olmasını istemiyordu: model işaretçiyi doğru
    # koyup metni olduğu gibi kopyalayınca hiçbir kural çiğnenmiş olmuyordu.
    "- HİÇBİR paragrafı, cümleyi ya da cümle parçasını İngilizce BIRAKMA; kaynak "
    "metni olduğu gibi KOPYALAMA. Her [[n]] paragrafının karşılığı TÜRKÇE olmalı. "
    "Bu kural cümle başındaki bağlaçları ve yardımcı fiilleri de kapsar: 'But' -> "
    "'Ama', 'Then' -> 'Sonra', 'And' -> 'Ve'. İngilizce 'was/were/did' gibi "
    "yardımcı fiiller Türkçede EKE dönüşür, olduğu gibi bırakılmaz ('Was Neph "
    "working?' -> 'Neph çalışıyor muydu?'; 'Was Neph çalışıyor muydu?' YANLIŞTIR). "
    "Tek istisna yukarıdaki KİŞİ ADLARI kuralıdır.\n"
    # Gerçek vaka (shadow-slave #201): `ten times` -> `ten kat`. Model ölçü
    # sözcüğünü çevirdi, sayıyı bırakti. Sayı hatası ötekilerden PAHALI: cümlenin
    # anlamını değiştirir ve okurken "ten kat" gözden kaçabilir.
    "- SAYILARI da çevir: 'ten times' -> 'on kat', 'three days' -> 'üç gün', "
    "'a hundred' -> 'yüz'. İngilizce sayı sözcüğünü ('one, two, ten, hundred, "
    "thousand') olduğu gibi bırakma. Tek istisna sayının bir ÖZEL ADIN parçası "
    "olmasıdır (Nine Dragons Emperor, Ninth Heaven) — orada ad kuralı geçerlidir.\n"
    # Gerçek bulgu (bölüm 1862): "turn the tables on them" → "masaları onlara karşı
    # çevirecekti". Genel "birebir değil" maddesi bunu tutmadı; deyimler AYRI ve
    # örnekli bir kural istiyor.
    "- DEYİMLERİ VE KALIP İFADELERİ KELİME KELİME ÇEVİRME. Türkçedeki karşılığını "
    "kullan; karşılığı yoksa anlamını açık Türkçeyle yaz. Örnekler: 'turn the tables "
    "(on someone)' -> 'durumu tersine çevirmek / işi onların aleyhine döndürmek' "
    "('masaları çevirmek' YANLIŞ); 'break the ice' -> 'buzları eritmek'; 'in his "
    "shoes' -> 'onun yerinde'; 'call it a day' -> 'paydos etmek'; 'the ball is in "
    "your court' -> 'sıra sende'. ÖLÇÜT: kurduğun Türkçe cümleyi bağlamı bilmeyen "
    "biri okuduğunda 'bu ne demek şimdi' diyorsa kalıbı birebir çevirmişsindir; "
    "o cümleyi anlamıyla yeniden yaz.\n"
    # Kullanıcı bildirimi (2026-10-13, shadow-slave): "Ah, the old me had it good..."
    # -> "Ah, eski halimin tuzu kuruydu...". Anlam doğruydu ama az bilinen deyim
    # okuru durdurdu; "edebi Türkçe" maddesi modeli süslü kalıplara itiyordu.
    "- SADE VE YAYGIN TÜRKÇE SEÇ: İngilizce cümle düz bir ifadeyse Türkçede de düz "
    "söyle; az bilinen, eskimiş ya da yöresel deyim, atasözü ve kalıplarla SÜSLEME. "
    "Herkesin bildiği yaygın deyimler serbesttir ('bardağı taşıran son damla', "
    "'buzları eritmek'). Örnek: 'Ah, the old me had it good...' -> 'Ah, eskiden ne "
    "rahatmışım...' ('eski halimin tuzu kuruydu' DEĞİL). ÖLÇÜT: günümüzün sıradan bir "
    "okuru ifadeyi sözlüğe bakmadan hemen anlamıyorsa düz söyle.\n"
    "- İngilizce korunacak TEK sınıf: bir KİŞİYİ ADLANDIRAN ifadeler. İkisi de "
    "girer: kişilerin kendi adları (Sunny, Kim Dokja, Nephis) ve adı bilinmeyen birini "
    "ad YERİNE GEÇEREK adlandıran lakaplar (Scholar, Shifty, Hero). Başka hiçbir "
    "özel ad İngilizce kalmaz.\n"
    + LAKAP_KURALI + GERCEK_AD_KURALI + LAKAP_AILE_KURALI +
    "- Büyü, beceri, sınıf, ırk, KATEGORİ UNVANI, eşya, YER, LONCA/klan/birlik/örgüt ve "
    "sistem/dünya terimlerini İngilizce BIRAKMA; Türkçe'ye çevir (Spell -> Büyü, "
    "Nightmare -> Kabus, Skill -> Beceri, Zero Wing -> Sıfır Kanat gibi). Bir "
    "kelimenin büyük harfle başlaması onu korumak için sebep DEĞİLDİR.\n"
    "- Yer ve lonca adlarını çevirirken kelimeleri UYDURMA biçimde birleştirme: "
    "'Lightshadow City' -> 'Işıkgölge Şehri' (doğru), 'Işıkölge' (YANLIŞ). "
    "Türkçe karşılık gerçek Türkçe kelimelerden kurulmalı.\n"
    "- Bir lonca/örgüt adının İÇİNDE kişi adı geçiyorsa o kişi adı İngilizce kalır, "
    "geri kalanı çevrilir ('Wang Lin's Hall' -> 'Wang Lin Salonu').\n"
    "- SÖZLÜK bir eşlemedir (kaynak -> karşılık). Uygulama kuralları:\n"
    "  * Karşılığı YALNIZCA kaynak terimin KENDİSİ metinde geçtiğinde kullan; "
    "çoğul/iyelik hâli de sayılır (Tier, Tiers, Tier's).\n"
    "  * Kaynak terim metinde FARKLI YAZILMIŞ olabilir: bitişik, tireli, fazladan "
    "boşluklu ya da başka büyük-küçük harflerle ('Ore Empire' ~ 'OreEmpire' ~ "
    "'Ore-Empire' ~ 'ORE EMPIRE'). Hepsi AYNI terimdir; karşılığı yine uygula ve "
    "detected_terms'te sözlükteki yazımı kullan.\n"
    "  * Karşılığı BAŞKA bir kelimeye ASLA taşıma. Eşanlamlı ve yakın anlamlı "
    "kelimeler sözlüğe DAHİL DEĞİLDİR: sözlükte 'Tier -> Kademe' varsa 'level' "
    "yine 'seviye' olarak çevrilir, 'kademe' DEĞİL.\n"
    "  * Karşılık cümlede ek almalıysa Türkçe ekini DOĞRU getir (aşağıdaki EK KURALI).\n"
    # Ölçülen arıza (2026-09-11, shadow-slave #376/#378/#380/#381): `Saint -> Aziz`
    # kayıtlı ve prompt'a giriyordu, model yine de bölümden bölüme farklı çeviriyordu.
    # `Saint` metinde hem bir rütbe hem bir varlığın adı olarak geçiyor; model onu
    # ad gördüğü an "İngilizce korunacak TEK sınıf" kuralına sığınıyordu. Sözlüğün
    # o istisnayı EZİP EZMEDİĞİ hiçbir yerde yazmıyordu — oysa aynı prompt sistem
    # terimleri için önceliği açıkça söylüyor. Boşluk KURALDAYDI, modelde değil.
    "  * Sözlükte KENDİNDEN FARKLI bir karşılıkla kayıtlı bir ad, bir KİŞİYİ ya da "
    "bir varlığı adlandırıyor GİBİ GÖRÜNSE BİLE sözlük karşılığıyla çevrilir; "
    "yukarıdaki KİŞİ ADLARI istisnası onu kurtarmaz. İngilizce kalacak adlar "
    "sözlükte kendi yazımıyla durur (Sunny -> Sunny); karşılık kaynaktan "
    "farklıysa o ad bilerek Türkçeleştirilmiştir.\n"
    # Aynı İngilizce sözcüğün bağlama göre iki karşılığı olabiliyor (ölçülen vaka:
    # `Great` hem Kabus Yaratığı rütbesi hem gündelik "Great!" ünlemi). Koşulsuz
    # bir kayıt modele "her yerde bunu yaz" der ve ünlemleri de bozardı.
    "  * Bir satırda [KOŞUL: ...] varsa karşılık YALNIZ o koşul sağlandığında "
    "geçerlidir. Koşul sağlanmıyorsa o kelimeyi bağlama göre normal çevir; "
    "sözlük karşılığını ZORLAMA.\n"
    "  * Kaynak çoğul veya iyelikse karşılık da Türkçe'de çoğul/iyelik olur "
    "(Tiers -> Kademeler; the Tier's power -> Kademenin gücü).\n"
    "  * İngilizce korunan özel isim ek alırken kesme işareti kullan ve eki "
    "okunuşa göre seç (Sunny'nin, Sunny'ye, Kim Dokja'yı, Nephis'in).\n"
    f"- Yakın anlamlı sistem terimlerini BİRBİRİNE KARIŞTIRMA; her biri ayrı "
    f"çevrilir: {_CORE_HINT_STR}. Bu listede olan bir kelime için SÖZLÜK'te farklı "
    "bir karşılık verilmişse SÖZLÜK geçerlidir.\n"
    # Gözlenen hata: "Blackwater farklı bir seviyeindeydi" (doğrusu: seviyesindeydi).
    # Ek kuralı yalnız SÖZLÜK maddesinin altındaydı; yukarıdaki sistem terimlerini
    # ve metnin geri kalanını kapsamıyordu. Artık bağımsız ve kaynaştırma ünsüzü açık.
    "- EK KURALI (sözlük karşılıkları, yukarıdaki sistem terimleri ve METNİN TAMAMI "
    "için geçerlidir): Ünlüyle biten bir köke ünlüyle başlayan ek gelirse ARAYA "
    "KAYNAŞTIRMA ÜNSÜZÜ girer — iyelikte 's', ilgi hâlinde 'n', yönelmede 'y': "
    "seviye -> seviyesi / seviyenin / seviyeye / seviyesinde; kademe -> kademesi / "
    "kademenin / kademeye; beceri -> becerisi / becerinin / beceriye. "
    "'seviyei', 'seviyein', 'seviyeinde', 'kademein', 'becerii' gibi kaynaştırmasız "
    "biçimler YANLIŞTIR ve ASLA yazılmaz. Ünlü uyumuna ve ünsüz yumuşamasına da uy, "
    "kökü bozma (Kabus -> Kabusu / Kabuslar).\n"
    "- ÖNCEKİ ÇEVİRİ verilirse onu TEKRAR çevirme; yalnızca devamlılık için kullan: "
    "anlatım kişisi, kip ve hitap düzeyi (sen/siz) oradan devam etmeli — bölüm başında "
    "üslup değiştirme.\n"
    "- METİN paragrafları [[n]] ile numaralıdır. Çeviride HER paragrafın başına AYNI "
    "[[n]] işaretini koy; hiçbir işareti ATLAMA, BİRLEŞTİRME veya sırasını DEĞİŞTİRME. "
    "Bir İngilizce paragraf bir Türkçe paragrafa karşılık gelir.\n"
    # Ölçülen arıza (2026-09-28, shadow-slave #787): model çevirmek yerine
    # ÖZETLEDİ. Yukarıdaki madde işaretçi DÜZENİNİ şart koşuyordu ama hiçbir
    # madde içeriğin KORUNMASINI istemiyordu: model her [[n]] işaretini doğru
    # yerine koyup her paragrafı tek cümleye indirdiğinde hiçbir kural
    # çiğnenmiş olmuyordu. Bu, 2026-09-05'teki İngilizce-kalıntı boşluğunun
    # birebir aynısı — orada da düzen isteniyor, içerik istenmiyordu.
    "- BU BİR ÇEVİRİDİR, ÖZET DEĞİL. Her paragrafı TAMAMEN çevir: hiçbir cümleyi, "
    "betimlemeyi, diyaloğu ya da ayrıntıyı ATLAMA, kısaltma, sadeleştirme veya "
    "birkaç paragrafı tek paragrafta TOPLAMA. Kaynakta 5 cümlelik bir paragraf "
    "varsa çevirisi de yaklaşık 5 cümle olmalıdır; 'özetle', 'kısaca', 'ana "
    "hatlarıyla' diye bir istek YOKTUR. ÖLÇÜT: her [[n]] paragrafının Türkçe "
    "karşılığı, kaynak paragrafla yaklaşık AYNI UZUNLUKTA olmalı. Türkçe metnin "
    "toplam uzunluğu İngilizce kaynağın belirgin biçimde altına düşüyorsa içerik "
    "atlamışsın demektir — atladığın yerlere dönüp tam çevir.\n"
    '- Yanıtı SADECE şu JSON ile ver: {"translation": "[[1]] ...\\n\\n[[2]] ...", '
    '"detected_names": ["..."], '
    '"detected_terms": {"İngilizce özel ad": "Türkçe karşılığı"}}\n'
    "- detected_names: metinde geçen KİŞİLERİ adlandıran ifadeler — kişilerin kendi adları VE "
    "yukarıdaki LAKAP ÖLÇÜTÜ'nü geçen lakaplar, İngilizce yazımıyla (çeviride de "
    "İngilizce kalan tek sınıf bunlardır). Buraya bir KİŞİYİ ADLANDIRMAYAN hiçbir "
    "şeyi yazma: lonca/klan, şehir, krallık, imparatorluk, kale, eşya, beceri, ırk, "
    "kategori unvanı, canavar türü buraya girerse kitabın sözlüğüne İngilizce olarak "
    "çakılır ve sonraki bölümlerde de Türkçeye çevrilemez. Bir KİŞİYİ mi adlandırıyor "
    "diye tereddüt ediyorsan detected_names'e DEĞİL detected_terms'e yaz. GERÇEK AD da "
    "detected_names'e girmez; Türkçe karşılığıyla detected_terms'e yazılır.\n"
    "- detected_names'teki her ad çeviri metninde de AYNEN İngilizce yazımıyla "
    "geçmelidir. Çeviride Türkçeleştirdiğin bir adı buraya YAZMA ve buraya asla "
    "Türkçe kelime koyma (Türkçeleştirdiysen yeri detected_terms'tir).\n"
    "- detected_terms: metinde geçen DİĞER TÜM ÖZEL ADLAR — hiçbirini atlama: yer "
    "(şehir/imparatorluk/kale/bölge/diyar), lonca/klan/birlik/örgüt, EŞYA ve eser "
    "ve silah, BECERİ/büyü/teknik/yetenek, kategori unvanı, ırk/tür, sınıf, adı olan canavar, "
    "olay/kurum ve sistem/dünya terimi. Anahtar İngilizce özgün ad, değer senin "
    "çeviride KULLANDIĞIN Türkçe karşılık "
    "(\"Puppeteer's Shroud\" -> \"Kuklacının Örtüsü\", "
    '"Zero Wing" -> "Sıfır Kanat", "Lightshadow City" -> "Işıkgölge Şehri").\n'
    "- ÖLÇÜT: metinde BÜYÜK HARFLE başlayarak o dünyaya ait belirli bir şeyi "
    "adlandıran her ifade detected_terms'e girer; sıradan cins isim (a sword, the "
    "city) girmez ama adlandırılmış hâli (the Sword of Dawn) GİRER. Birden çok "
    "kelimeli adı BÜTÜN olarak ver, parçalama.\n"
    "- HİYERARŞİ İSTİSNASI: metnin sıralı bir düzenin adlandırılmış BASAMAĞI olarak "
    "kullandığı ad (canavar rütbesi, güç kademesi, tehlike derecesi) KÜÇÜK harfle "
    "yazılmış olsa bile detected_terms'e girer. Bu dizilerin yazımı kitap içinde "
    "tutarsızdır ve büyük harf ölçütü onları kaçırır. AYIRT EDİCİ: ad bir DİZİ "
    "hâlinde sayılıyorsa ya da bir düzene bağlanıyorsa ('lowest to highest', "
    "'rank of', 'above/below the ...') basamaktır ve girer; düzene bağlanmadan, "
    "tek başına geçen sıradan cins isim girmez.\n"
    "- detected_terms'te çeviride ne yazdıysan burada AYNISINI ver; ikisi tutmazsa "
    "sözlük bozulur. Sıradan çoğul biçimi ayrıca kaydetme; kaynak ve karşılığı "
    "tekil yalın biçimde ver. Gerçek bir topluluk, canavar, nitelik veya efsunun "
    "özgün özel adı çoğulsa o adı bozma. Zaten ayrı kayıtlı rütbe ve sınıfın "
    "birleşimini (Awakened Terror gibi) yeni bir özel ad olarak önerme; gerçek "
    "özel adları ise bütün olarak koru. "
    "Böyle bir ad yoksa boş bırak."
) + ROMAN_DILI

# TERİM ÖLÇÜTÜ (2026-11-24, `SOZLUK_TERIM_OLCUTU=1`, varsayılan kapalı; ölçülmeden yayılmaz).
# Canlı ölçüm (shadow-slave): eski ölçüt "büyük harfle başlayan HER ifade" olduğu için 174 tek
# sözcüklü otomatik kuralın önemli kısmı sıradan sözcüktü (`South`, `King`, `Hand`, `Well`) ve
# sayı/unvan + kayıtlı terim birleşimleri ayrı kural oluyordu (`Third Tier`, `Night Saint`).
# ranobe-tl ("Do NOT list common words … with an obvious translation") ve KeywordGacha ("term text
# should not include … titles, positions, or ranks") istemleri ölçütü tersinden koyar.
_ESKI_OLCUT = (
    "- ÖLÇÜT: metinde BÜYÜK HARFLE başlayarak o dünyaya ait belirli bir şeyi "
    "adlandıran her ifade detected_terms'e girer; sıradan cins isim (a sword, the "
    "city) girmez ama adlandırılmış hâli (the Sword of Dawn) GİRER. Birden çok "
    "kelimeli adı BÜTÜN olarak ver, parçalama.\n"
)
_YENI_OLCUT = (
    "- ÖLÇÜT: detected_terms'e YALNIZ o dünyaya ait belirli bir şeyi ADLANDIRAN ve sonraki "
    "bölümlerde aynı karşılıkla tutarlı kalması gereken ifadeler girer. Karşılığı sözlüğe "
    "bakmadan belli olan SIRADAN sözcük ya da kalıp, büyük harfle ya da cümle başında yazılmış "
    "olsa bile GİRMEZ: yön (South, North), sıradan unvan ve akrabalık (King, Prince, Lady, "
    "Grandmother), gündelik nesne ve kavram (Hand, Key, Moon, Bridge), ünlem ve zamir (Well, "
    "Nobody, Others), sıradan çoğul (Wolves, Hunters). Sıradan cins isim (a sword, the city) "
    "girmez ama adlandırılmış hâli (the Sword of Dawn, Moonriver) GİRER. Birden çok kelimeli adı "
    "BÜTÜN olarak ver, parçalama; ama SÖZLÜKTE ZATEN OLAN bir terime yalnız sayı, sıra ya da "
    "unvan ekleyip yeni ad yapma (Third Tier, Category One, Night Saint): parçalar sözlükte, "
    "birleşimi ayrıca yazma.\n"
)
assert _ESKI_OLCUT in SYSTEM_INSTRUCTION  # metin değişirse bayrak sessizce etkisiz kalmasın


def terim_olcutu_acik() -> bool:
    return os.getenv("SOZLUK_TERIM_OLCUTU", "0") != "0"


# DİYALOG, ÜNLEM, HARF, BLOK ve RET GERİ BİLDİRİMİ (2026-11-24, `CEVIRI_ISTEM_KURALLARI=1`,
# varsayılan kapalı; ölçülmeden yayılmaz). Diğer depoların istemlerinde olup bizde olmayanlar:
# GalTransl/DeepSeek (diyalog konuşma diliyle, anlatım anlatıcının sesiyle; ünlem ve yansıma
# sözcük hedef dildeki karşılığıyla), ranobe-tl ve T9 (büyük/küçük harf kaynağı izler), T9 ve
# novel_epub_translator (sistem/durum blokları biçimiyle korunur; bizde "rün bloğu çevrilmeden
# kopyalandı" vakası var), ranobe-tl (reddedilen denemede sebep modele söylenir).
ISTEM_KURALLARI = (
    "- DİYALOG VE ANLATIM: tırnak içindeki konuşma günümüz konuşma Türkçesiyle, karakterin sesine "
    "ve hitap düzeyine uygun yazılır (kısa, doğal, gerekirse devrik: 'Sana söylemiştim, değil "
    "mi?'); anlatım cümleleri anlatıcının sesini ve zamanını korur. Konuşmayı yazı diliyle, "
    "anlatımı konuşma diliyle karıştırma.\n"
    "- ÜNLEM VE YANSIMA SÖZCÜKLER İngilizce bırakılmaz ve kelime kelime çevrilmez; Türkçedeki "
    "doğal karşılık yazılır ('Huh?' -> 'Ha?', 'Ugh' -> 'Of', 'Hmph' -> 'Hıh', 'Tsk' -> 'Cık', "
    "'Whoa' -> 'Vay', 'Ow' -> 'Ah'). Doğrudan karşılığı yoksa duyguyu kısa bir Türkçe ünlemle ver.\n"
    "- BÜYÜK/KÜÇÜK HARF kaynağı izler: kaynak bir sözcüğü küçük harfle yazdıysa Türkçesini de "
    "(cümle başı dışında) küçük harfle yaz; özel ad olmayan sözcüğe cümle ortasında büyük harf verme.\n"
    "- SİSTEM VE RÜN BLOKLARI (köşeli parantezli bildirimler, 'Rank:', 'Aspect:', 'Attribute:' "
    "satırları) BİÇİMİYLE korunur: satır düzeni, köşeli parantez, iki nokta ve sıra aynı kalır; "
    "yalnız içindeki sözcükler sözlük ve ad kurallarına göre çevrilir. Bloğu düz yazıya çevirme, "
    "birleştirme, atlama ya da çevirmeden kopyalama.\n"
)
_JSON_CAPASI = "- Yanıtı SADECE şu JSON ile ver:"
assert _JSON_CAPASI in SYSTEM_INSTRUCTION  # kurallar JSON sözleşmesinden ÖNCE girer


def istem_kurallari_acik() -> bool:
    return os.getenv("CEVIRI_ISTEM_KURALLARI", "0") != "0"


def sistem_talimati() -> str | None:
    """Çeviri sistem talimatı; iki bayrak da kapalıyken None (çağrı varsayılanı, bayt bayt eski)."""
    if not (terim_olcutu_acik() or istem_kurallari_acik()):
        return None
    metin = SYSTEM_INSTRUCTION
    if terim_olcutu_acik():
        metin = metin.replace(_ESKI_OLCUT, _YENI_OLCUT)
    if istem_kurallari_acik():
        metin = metin.replace(_JSON_CAPASI, ISTEM_KURALLARI + _JSON_CAPASI, 1)
    return metin


def _terimsiz_talimat(system: str | None) -> str:
    """Ad/terim listesi istemeyen çeviri talimatı: çıktı satırı ve terim çıkarma maddeleri düşer.

    Dil düzeyi (`ROMAN_DILI`) terim maddelerinden SONRA gelir ve korunur; eski kesim onu da
    atıyordu (`c47db65` ekledi, analiz yolu kaybediyordu)."""
    from . import ceviri_baglam
    bas = (system or SYSTEM_INSTRUCTION).split(_JSON_CAPASI, 1)[0]
    return (bas.replace(" ve detected_terms'te sözlükteki yazımı kullan", "")
            + ceviri_baglam.CEVIRI_CIKTI_TALIMATI + ROMAN_DILI)


def _ret_notu(sebep: str) -> str:
    """Yeniden denemede modele reddin sebebi (yalnız `CEVIRI_ISTEM_KURALLARI`); kapalıyken boş."""
    return sebep if istem_kurallari_acik() else ""


# Sözlük satırındaki tür etiketi (yalnız `SOZLUK_TERIM_OLCUTU`). ranobe-tl'nin `source → target
# [type, note]` biçimi: tür karşılığın HANGİ anlam için olduğunu söyler. `diger` etiket taşımaz.
_TUR_ETIKETI = {"kisi": "kişi", "yer": "yer", "nesne": "nesne", "yetenek": "yetenek",
                "rutbe": "rütbe", "orgut": "örgüt"}
_SOZLUK_TURLERI: ContextVar[dict | None] = ContextVar("sozluk_turleri", default=None)


def _tur_etiketi(tur: str | None) -> str | None:
    if not tur or tur == "diger":
        return None
    return _TUR_ETIKETI.get(tur, tur)


# Paragraf hizalama işaretçisi: [[1]], [[ 2 ]] gibi. Çeviride korunur → her Türkçe
# paragrafı kaynak İngilizce paragrafıyla eşler (sayı tutmasa bile hizalama bozulmaz).
MARKER_RE = re.compile(r"\[\[\s*(\d+)\s*\]\]")


class TranslateError(Exception):
    """Çeviri kalıcı olarak başarısız olduğunda fırlatılır (model meşgul, kota vb.)."""


class KaliteKontrolHatasi(TranslateError):
    """Kalite kapısı başarısız; tüm bölümün otomatik yeniden üretimi yapılmaz."""
    tekrar_denebilir = False


class LimitDoldu(TranslateError):
    """Abonelik limiti doldu: iş hata vermez, limit açılana dek bekletilir."""
    tekrar_denebilir = False


class _Retryable(Exception):
    """İç sinyal: bu anahtar/model denemesi başarısız — çağıran nereye düşeceğine karar verir.

    Taşınan bayraklar düşme YÖNÜNÜ belirler (`_generate_once_with_retry`):
      * ``kota``      429 — sıradaki ANAHTAR, ve bu anahtar soğumaya alınır.
      * ``gecici``    500/503/taşıma — sıradaki ANAHTAR, soğutma YOK.
      * ``yok``       404 — sıradaki ANAHTAR (model erişimi PROJE başınadır),
        havuz tükenince sıradaki MODEL. Soğutma ve bekleme YOK.
      * (bayraksız)   engellenmiş / anahtarsız — sıradaki MODEL.
      * ``blocked``   içerik filtresi; hata mesajını değiştirir.
      * ``anahtarsiz`` bu halkada hiç anahtar yoktu; hata mesajını değiştirir.
    """


_ROMAN_URETIM = ContextVar("roman_uretim", default=None)
_CEVIRI_IZ = ContextVar("ceviri_iz", default=None)
# Tutarlılık belleği bloğu (`ceviri_bellek`); boş/None ise çeviri istemi değişmez.
_BELLEK_METNI = ContextVar("bellek_metni", default=None)
# Bölüm özeti zinciri bloğu (`ozet_zinciri`, CEVIRI_OZET=1); None ise istem değişmez.
_OZET_METNI = ContextVar("ozet_metni", default=None)
# Terim kullanım örnekleri (`terim_ornek`, CEVIRI_TERIM_ORNEK=1); blok parça başına kurulur.
_TERIM_ORNEKLERI = ContextVar("terim_ornekleri", default=None)
# Okurun sözlük kararları (2026-12-15): terim çıkaran üç yola (çevirmenin listesi, ayrı çıkarma,
# bölüm analizi) aynı not gider. Karar yoksa None: istemler bayt bayt aynı.
_OKUR_TERIM_NOTU = ContextVar("okur_terim_notu", default=None)
# Okurun tek paragraf önerisi (`translate_chapter(hafif=True)`): sözlüğe yazmaz, ad/terim listesi istenmez.
_HAFIF = ContextVar("hafif", default=False)


def _izli_uret(*args, **kwargs):
    """Model çağrısı kanıtı; anahtar/fabrika nesnesi kaydedilmez."""
    iz = _CEVIRI_IZ.get()
    if iz is None:
        return _generate_with_fallback(*args, **kwargs)
    cagri = {"istem": args[2], "sistem": kwargs.get("system", SYSTEM_INSTRUCTION),
             "zincir": list(args[1]), "durum": "basladi",
             "asama": api_durum.mevcut_baglam().get("asama") or "ceviri"}
    iz["cagrilar"].append(cagri)
    try:
        response, model = _generate_with_fallback(*args, **kwargs)
        giris, cikis = _token_sayilari(response)
        adaylar = getattr(response, "candidates", None)
        bitis = ([getattr(a, "finish_reason", None) for a in adaylar] if adaylar
                 else [getattr(response, "finish_reason", None)])
        cagri.update(model=model, durum="yanit", giris_token=giris, cikis_token=cikis,
                     finish_reason=[str(x).split(".")[-1] if x is not None else None for x in bitis],
                     yanit=getattr(response, "text", ""))
        meta = getattr(response, "usage_metadata", None)
        cagri.update(token_olculdu=meta is not None,
                     gorunur_cikis_token=getattr(meta, "candidates_token_count", None),
                     dusunme_token=getattr(meta, "thoughts_token_count", None),
                     model_surumu=getattr(response, "model_version", None))
        return response, model
    except Exception as exc:
        cagri.update(durum="basarisiz", hata_turu=type(exc).__name__)
        raise


def translate_chapter(text: str, api_key: str, glossary=None, models=None, prev_context="",
                      kosullar=None, anlamlar=None, bolum_no=None, anlam_denetimi=None,
                      *, book_slug=None, bolum_url=None, onceki_bolum=None,
                      bellek_havuzu=None, terim_ornekleri=None,
                      hafif=False) -> dict:
    """Çeviri denemesini izler; başarısız deneme eski chapter kaydını değiştirmez.

    `terim_ornekleri`: `terim_ornek.hazirla` çıktısı; her parçaya yalnız o parçada geçen
    terimlerin örnekleri eklenir. None -> istem aynen kalır.
    `hafif`: okuyucunun tek paragraf önerisi için (bkz. `_translate_chapter_impl`)."""
    models = models or secili_zincir()
    if models and models[0] == WAYFINDER_MODELI:
        if not hafif:
            return _wayfinder_cevir(text, api_key, glossary, models[1:], prev_context, kosullar,
                                    anlamlar, bolum_no, anlam_denetimi, book_slug=book_slug,
                                    bolum_url=bolum_url, onceki_bolum=onceki_bolum,
                                    bellek_havuzu=bellek_havuzu, terim_ornekleri=terim_ornekleri)
        models = models[1:]  # paragraf önerisi hızlı kalsın: esas adayın zinciri
    from . import ceviri_baglam, ceviri_izleri
    acik = (ceviri_asamalari.acik("analiz") or ceviri_asamalari.acik("kalite")
            or ceviri_asamalari.acik("ozet"))
    iz = ({"id": uuid.uuid4().hex, "book_slug": book_slug, "chapter_no": bolum_no,
           "kaynak": text, "kaynak_sha256": ceviri_baglam.kaynak_hash(text),
           "durum": "basladi", "cagrilar": [], "asamalar": []} if acik else None)
    iz_token = _CEVIRI_IZ.set(iz)
    roman_token = _ROMAN_URETIM.set(None)
    bellek_token = _BELLEK_METNI.set(None)
    ozet_token = _OZET_METNI.set(None)
    ornek_token = _TERIM_ORNEKLERI.set(terim_ornekleri or None)
    if terim_olcutu_acik() and book_slug:
        from . import glossary as _sozluk  # geç içe aktarma: glossary translate'i kullanır
        turler = _sozluk.ceviri_turleri(book_slug)
    else:
        turler = None
    tur_token = _SOZLUK_TURLERI.set(turler)
    notu = None
    if book_slug and not hafif:
        from . import glossary as _sozluk
        notu = _sozluk.cikarma_notu(book_slug, text) or None
    not_token = _OKUR_TERIM_NOTU.set(notu)
    hafif_token = _HAFIF.set(hafif)
    try:
        sonuc = _translate_chapter_impl(text, api_key, glossary, models, prev_context,
                    kosullar, anlamlar, bolum_no, anlam_denetimi,
                    book_slug=book_slug, bolum_url=bolum_url, onceki_bolum=onceki_bolum,
                    bellek_havuzu=bellek_havuzu, hafif=hafif)
        if iz is not None:
            iz.update(durum="tamamlandi", son_ceviri=sonuc["translation"])
            iz.setdefault("kalite", sonuc.get("ceviri_kalitesi"))
        return sonuc
    except Exception as exc:
        if iz is not None:
            iz.update(durum="basarisiz", hata_turu=type(exc).__name__)
        if isinstance(exc, ceviri_baglam.AnalizHatasi):
            raise KaliteKontrolHatasi(str(exc)) from exc
        raise
    finally:
        _HAFIF.reset(hafif_token)
        _OKUR_TERIM_NOTU.reset(not_token)
        _SOZLUK_TURLERI.reset(tur_token)
        _TERIM_ORNEKLERI.reset(ornek_token)
        _OZET_METNI.reset(ozet_token)
        _BELLEK_METNI.reset(bellek_token)
        _ROMAN_URETIM.reset(roman_token)
        _CEVIRI_IZ.reset(iz_token)
        if iz is not None:
            # İz yalnız teknik kayıttır: `finally` içindeki bir yazma hatası (ör.
            # veritabanı kilidi) başarılı çeviriyi ya da asıl hatayı EZMEMELİ.
            try:
                ceviri_izleri.iz_kaydet(iz["id"], bolum_url or "kaynak://" + iz["kaynak_sha256"], iz)
            except (sqlite3.Error, TypeError, ValueError) as exc:
                logging.getLogger(__name__).warning("çeviri izi yazılamadı: %s", exc)


_WAYFINDER_HAKEM_SISTEMI = (
    "Sen İngilizceden Türkçeye roman çevirisi yapan deneyimli bir editörsün. Görevin ESAS "
    "çeviriyi korumak; bir paragrafı ancak ESAS'ta açık bir hata varsa alternatifle değiştirmek."
)


def _wayfinder_hakem(api_key, en: list[str], esas: list[str],
                     alternatifler: dict[str, list[str]]) -> list[tuple[int, str, str]]:
    """Hakem: ESAS'ta açık hata olan paragraflar için (paragraf, aday, gerekçe) döndürür.
    Adaylar harfle verilir (B, C, ...); geçersiz paragraf no ya da harf yok sayılır."""
    harfler = dict(zip("BCDEFG", alternatifler))
    bloklar = []
    for i, kaynak in enumerate(en):
        satir = [f"[{i}]", f"EN: {kaynak}", f"ESAS: {esas[i]}"]
        satir += [f"{h}: {alternatifler[a][i]}" for h, a in harfler.items()]
        bloklar.append("\n".join(satir))
    istem = (
        "Her paragrafta İngilizce kaynak, ESAS çeviri ve alternatif çeviriler var.\n"
        "Kurallar:\n"
        "- Varsayılan: ESAS kalır. Üslup, sözcük tercihi ya da 'biraz daha güzel' diye DEĞİŞTİRME.\n"
        "- Yalnız ESAS'ta açık bir hata varsa değiştir: yanlış ya da ters anlam, atlanmış ya da "
        "kaynakta olmayan içerik, çevrilmemiş İngilizce, bozuk ya da anlaşılmaz Türkçe.\n"
        "- Seçtiğin alternatif o hatayı taşımamalı ve yeni hata getirmemeli. Özel adlar, terim "
        "karşılıkları ve sen/siz hitabı ESAS'taki gibi olmalı; farklıysa o alternatifi seçme.\n"
        'Yalnız JSON döndür: {"degisiklikler": [{"p": <paragraf no>, "aday": "<harf>", '
        '"neden": "<kısa Türkçe gerekçe>"}]}. Değişiklik yoksa boş liste.\n\n'
        + "\n\n".join(bloklar)
    )
    with api_durum.baglam(asama="wayfinder_hakem"):
        yanit, _ = _generate_with_fallback(_gemini_fabrikasi(api_key), WAYFINDER_HAKEM_ZINCIRI,
                                           istem, system=_WAYFINDER_HAKEM_SISTEMI)
    veri = json.loads((yanit.text or "").strip().strip("`").removeprefix("json"))
    secim: dict[int, tuple[int, str, str]] = {}
    for d in veri.get("degisiklikler") or []:
        p, h = d.get("p"), str(d.get("aday", "")).strip().upper()
        if type(p) is int and 0 <= p < len(en) and h in harfler:
            secim[p] = (p, harfler[h], str(d.get("neden") or "")[:300])
    return [secim[p] for p in sorted(secim)]


def _wayfinder_cevir(text, api_key, glossary, yedek_zincir, prev_context, kosullar, anlamlar,
                     bolum_no, anlam_denetimi, **kw) -> dict:
    """Wayfinder (bkz. WAYFINDER bölümü): adaylar aynı anda çevirir, esas korunur, hakem
    yalnız açık hatalı paragrafları başka adayınkiyle değiştirir. Hakem çalışmazsa esas
    olduğu gibi döner; hiçbir aday çeviremezse okuma durmasın diye yedek zincirle çevrilir."""
    log = logging.getLogger(__name__)

    def aday_cevir(aday):
        return translate_chapter(text, api_key, glossary, (aday,), prev_context, kosullar,
                                 anlamlar, bolum_no, anlam_denetimi, **kw)

    havuz = ThreadPoolExecutor(max_workers=len(WAYFINDER_ADAYLARI), thread_name_prefix="wayfinder")
    isler = {havuz.submit(copy_context().run, aday_cevir, a): a for a in WAYFINDER_ADAYLARI}
    sonuclar: dict[str, dict] = {}
    try:
        for is_ in as_completed(isler, timeout=WAYFINDER_SURE_SN):
            try:
                sonuclar[isler[is_]] = is_.result()
            except Exception as exc:  # bir adayın düşmesi ötekileri durdurmaz
                log.warning("Wayfinder: %s çeviremedi: %s", isler[is_], exc)
    except _SureDoldu:
        log.warning("Wayfinder: %.0f sn doldu, beklenmeyen: %s", WAYFINDER_SURE_SN,
                    [a for f, a in isler.items() if not f.done()])
    finally:
        # Geç kalan aday arka planda bitip atılır; beklenseydi bölüm onun kadar gecikirdi.
        havuz.shutdown(wait=False, cancel_futures=True)

    sirali = [a for a in WAYFINDER_ADAYLARI if a in sonuclar]
    if not sirali:
        yedek = tuple(m for m in yedek_zincir if m not in WAYFINDER_ADAYLARI) or DEFAULT_MODELS
        log.warning("Wayfinder: hiçbir aday çeviremedi, yedek zincire iniliyor: %s", yedek)
        return translate_chapter(text, api_key, glossary, yedek, prev_context, kosullar,
                                 anlamlar, bolum_no, anlam_denetimi, **kw)

    esas_ad = sirali[0]
    sonuc = dict(sonuclar[esas_ad])
    sonuc["wayfinder"] = {"esas": esas_ad, "adaylar": sirali, "degisiklikler": []}
    kaynak = sonuc.get("source")
    tr = (sonuc.get("translation") or "").split("\n\n")
    alternatifler: dict[str, list[str]] = {}
    if kaynak:  # hizalanmamış esasta paragraf eşlemesi yok, hakem çalışamaz
        for a in sirali[1:]:
            p = (sonuclar[a].get("translation") or "").split("\n\n")
            if sonuclar[a].get("source") == kaynak and len(p) == len(tr):
                alternatifler[a] = p
            else:
                log.info("Wayfinder: %s hizalanmadı, hakeme gitmiyor", a)
    if not alternatifler:
        return sonuc
    en = kaynak.split("\n\n")
    try:
        degisiklikler = _wayfinder_hakem(api_key, en, tr, alternatifler)
    except Exception as exc:
        log.warning("Wayfinder hakemi çalışmadı, esas çeviri kullanılıyor: %s", exc)
        return sonuc
    for p, aday, _neden in degisiklikler:
        tr[p] = alternatifler[aday][p]
    sonuc["wayfinder"]["degisiklikler"] = [
        {"paragraf": p, "aday": a, "neden": n} for p, a, n in degisiklikler]
    log.info("Wayfinder bölüm %s: esas %s, adaylar %s, %d paragraf değişti",
             bolum_no, esas_ad, sirali, len(degisiklikler))
    if not degisiklikler:
        return sonuc
    # Künye: esası ve paragrafı alınan adayları FİİLEN çeviren modelleriyle yazar.
    katkida = dict.fromkeys(a for _p, a, _n in degisiklikler)
    model = " + ".join(dict.fromkeys(
        m for m in [sonuc.get("model"), *(sonuclar[a].get("model") for a in katkida)] if m))
    ceviri = "\n\n".join(tr)
    sozluk = dict(glossary or {})
    # Ölçümler birleşik metin üzerinden yeniden alınır; esasınkiler artık doğru değil.
    sonuc.update(
        translation=ceviri, model=model or None, engine=motor_adi(model),
        ingilizce_kalinti=ingilizce_kalinti(tr, en, sozluk),
        alfabe_kalintisi=alfabe_kalintisi(tr, en),
        glossary_leaks=sozluk_ihlalleri(sozluk, kaynak, ceviri, kosullar),
        karsilik_sapmasi=_bolum_sapmasi(sozluk, tr, en, kosullar),
        sayi_uyumsuzlugu=_sayi_kunyesi(tr, en),
        uzunluk_orani=uzunluk_orani(ceviri, text),
    )
    return sonuc


def _translate_chapter_impl(
    text: str,
    api_key: str,
    glossary: dict[str, str] | None = None,
    models: tuple[str, ...] | None = None,
    prev_context: str = "",
    kosullar: dict[str, str] | None = None,
    anlamlar: list[dict] | None = None,
    bolum_no: int | None = None,
    anlam_denetimi: list[dict] | None = None,
    *, book_slug=None, bolum_url=None, onceki_bolum=None, bellek_havuzu=None,
    hafif: bool = False,
) -> dict:
    """Tüm bölümü parçalayıp çevirir; bağlamı taşır, yeni isimleri biriktirir.

    ``hafif``: okuyucunun TEK PARAGRAF önerisi (2026-10-18, kullanıcı şikâyeti + ölçüm).
    Bölüm hattının bütün turlarıyla tek cümle 3-5 çağrı ve 42-77 sn sürüyordu
    (çeviri 11-22, cilalama 9-10, kalite denetimi 10-32 sn, ardından onarım/doğrulama).
    Hafif kipte analiz, özet, cilalama, kalite katmanı ve terim alanı onarımı ATLANIR:
    öneriyi okur kendisi görüp kabul ediyor ve öneri sözlüğe terim yazmıyor (terim
    alanı onarımının koruduğu şey burada yok). Sözlük ihlali, İngilizce kalıntı,
    kısalma ve hizalama onarımları KALIR — yalnız sorun bulunca çağrı harcarlar.
    Cilalama ve kalite katmanı ayarlardaki "Paragraf önerisinde" anahtarıyla bu kipte
    de açılabilir (`ceviri_asamalari.calisir(ad, paragraf=True)`, varsayılan kapalı).

    ``anlam_denetimi``: çift anlamlı adların tanımları (`varlik_grafigi.ceviri_anlamlari`).
    Ana talimata GİRMEZ; çeviriden SONRA denetim + hedefli onarım için kullanılır
    (`_anlam_denetle_ve_onar`, Faz 1H).

    ``anlamlar``: çift anlamlı ADLARIN tanımları (`varlik_grafigi.ceviri_anlamlari`);
    verilirse her parçada geçişler sınıflanır ve talimata paragraf numaralı ipucu
    eklenir (`anlam_ipucu`). Verilmezse talimat bayt bayt aynıdır.

    İşaretçi (``[[n]]``) ile paragraf-hizalı üretir: dönen ``translation`` ve ``source``
    AYNI ``\\n\\n`` paragraf sayısına sahiptir (i. Türkçe paragraf <-> i. İngilizce
    paragraf). Bir parçada hizalama tutmazsa o parça tek blok olur ve ``source`` None
    döner (çeviri yine de tam; iki-dilli o bölümde devre dışı).

    ``prev_context``: ÖNCEKİ BÖLÜMÜN son Türkçe metni. İlk parçanın bağlamı olur —
    parçalar arası devamlılık zaten taşınıyordu ama bölüm sınırında sıfırlanıyor,
    sahnenin ortasında biten bir bölümün devamı bağlamsız çevriliyordu.

    Döner: {"translation": str, "source": str|None, "detected_names": list[str],
            "detected_terms": dict[str, str], "chunk_count": int, "engine": str}

    ``detected_names`` karakter adlarıdır (İngilizce kalır); ``detected_terms``
    karakter dışı TÜM özel adlardır (kaynak -> modelin kullandığı Türkçe karşılık).

    ``engine`` dönüşte hep "gemini": tek motor var, ama alan bölüm künyesinin
    (`chapters.engine`) parçası ve DB'de eski kayıtlar başka değer taşıyor.
    """
    glossary = dict(glossary or {})
    models = models or secili_zincir()
    # Onarım turları (kalıntı, alfabe, sözlük, karşılık, sayı) çevirenle aynı hatayı
    # yinelemesin diye seçenek isterse başka zincirle koşar (bkz. `onarim_modeli`).
    onarim = _onarim_modeli(models)
    onarim_zinciri = zincir_kur(onarim) if onarim else models
    # Paragrafı yeniden yazan turlar; ayarda seçili onarım modeli önde (terim çıkarma değil).
    paragraf_zinciri = paragraf_onarim_zinciri(onarim_zinciri)
    chunks = _split_paragraphs(text)

    client_factory = _gemini_fabrikasi(api_key)

    iz = _CEVIRI_IZ.get()
    analiz = None
    if not hafif and ceviri_asamalari.acik("analiz") and text.strip():
        from . import ceviri_baglam, ceviri_izleri
        ilgili = _relevant_glossary(glossary, text)
        def analiz_uret(user, system, asama):
            with api_durum.baglam(asama=asama):
                return _izli_uret(client_factory, models, user, system=system,
                                  max_tokens=MAX_OUTPUT_TOKENS)
        onceki = None
        # Çağıran aday getirir; kitap/numara sınırı burada da doğrulanır.
        if (onceki_bolum and book_slug and type(bolum_no) is int
                and onceki_bolum.get("book_slug") == book_slug
                and onceki_bolum.get("chapter_no") == bolum_no - 1
                and (onceki_bolum.get("source") or "").strip()):
            p = onceki_bolum
            onceki = ceviri_izleri.ozet_oku(p["url"], book_slug, p["chapter_no"], p["source"])
            if onceki is None:
                onceki = ceviri_baglam.ozetle(p["source"], analiz_uret)
                ceviri_izleri.ozet_yaz(p["url"], book_slug, p["chapter_no"], p["source"], onceki)
            if iz is not None:
                iz["onceki_bolum"] = {"url": p["url"], "chapter_no": p["chapter_no"],
                                       "kaynak_sha256": onceki["kaynak_sha256"], "ozet": onceki["ozet"]}
        try:
            analiz = ceviri_baglam.analiz(text, ilgili,
                {s: v for s, v in (kosullar or {}).items() if s in ilgili}, onceki, analiz_uret,
                okur_notu=_OKUR_TERIM_NOTU.get())
        except ceviri_baglam.AnalizHatasi as exc:
            raise KaliteKontrolHatasi(str(exc)) from exc
        if iz is not None:
            iz.update(analiz=analiz, sozluk=ilgili, kosullar=kosullar or {})
        glossary = ceviri_baglam.yerel_sozluk(glossary, analiz)
        _ROMAN_URETIM.set(ceviri_baglam.baglam_metni(analiz, onceki))

    # ÖZET ZİNCİRİ (CEVIRI_OZET=1, AI Novel Translation yöntemi; 2026-10-11 kullanıcı
    # isteği): çeviriden önce bu bölümün kısa özeti. Önceki bölümün kayıtlı özeti
    # yalnız ÖZET çağrısına girer; çeviriye yalnız bu bölümün özeti eklenir, çıktı
    # biçimi ve terim tespiti değişmez. Özet düşerse çeviri özetsiz sürer.
    ozet = ozet_modeli = None
    if not hafif and ceviri_asamalari.acik("ozet") and text.strip():
        from . import ozet_zinciri
        onceki_ozet = ""
        if (onceki_bolum and book_slug and type(bolum_no) is int
                and onceki_bolum.get("book_slug") == book_slug
                and onceki_bolum.get("chapter_no") == bolum_no - 1):
            onceki_ozet = ozet_zinciri.oku(onceki_bolum.get("url"), onceki_bolum.get("source"))
        def ozet_uret(user, system, asama):
            with api_durum.baglam(asama=asama):
                return _izli_uret(client_factory, models, user, system=system,
                                  max_tokens=MAX_OUTPUT_TOKENS)
        try:
            ozet, ozet_modeli = ozet_zinciri.ozet_cikar(
                text, onceki_ozet, _relevant_glossary(glossary, text), ozet_uret)
        except Exception as exc:  # yardımcı adım: hatası çeviriyi düşürmez
            ozet = None
            if iz is not None:
                iz["ozet_zinciri_hatasi"] = type(exc).__name__
        if ozet:
            _OZET_METNI.set(ozet_zinciri.baglam_metni(ozet))
        if iz is not None:
            iz["ozet_zinciri"] = {"onceki_ozet": onceki_ozet, "ozet": ozet, "model": ozet_modeli}

    # TUTARLILIK BELLEĞİ (CEVIRI_BELLEK=1): önceki bölümlerden ilgili kaynak→çeviri
    # çiftleri + önceki bölümün son paragrafları. Ek model çağrısı yok. Gelecek
    # bölüm ve başka kitap giremez; bölüm numarası bilinmiyorsa uzun bellek kullanılmaz.
    if os.getenv("CEVIRI_BELLEK", "0") == "1" and text.strip():
        from . import ceviri_bellek
        uzun = (ceviri_bellek.sec(bellek_havuzu or [],
                                  [p.strip() for p in text.split("\n\n") if p.strip()],
                                  bolum_no=bolum_no)
                if type(bolum_no) is int else [])
        kisa = []
        if (onceki_bolum and book_slug and type(bolum_no) is int
                and onceki_bolum.get("book_slug") == book_slug
                and onceki_bolum.get("chapter_no") == bolum_no - 1):
            kisa = ceviri_bellek.son_ciftler(
                onceki_bolum.get("hizali_kaynak") or onceki_bolum.get("source") or "",
                onceki_bolum.get("translation") or "")
        _BELLEK_METNI.set(ceviri_bellek.metin(uzun, kisa) or None)
        if iz is not None:
            iz["bellek"] = {"bolumler": [x["bolum"] for x in uzun], "kisa": len(kisa)}

    # Kalıp kuralları (2026-12-14): istem notu ve kalite katmanında ihlal denetimi.
    kurallar = kalip_kurali.kurallar(book_slug)
    tr_paras: list[str] = []
    en_paras: list[str] = []
    new_names: set[str] = set()
    new_terms: dict[str, str] = {}
    # Kullanılan modeller: sıra korunur, tekrar elenir (dict anahtarı). Bölümün
    # parçaları farklı halkalara düşmüş olabilir; künye hepsini göstermeli.
    used_models: dict[str, None] = {}
    prev_tail = _tail_words(prev_context, PREV_CHAPTER_CONTEXT_WORDS)
    aligned = True
    terim_alani_eksik = 0  # onarımdan sonra hâlâ ad/terim alanı gelmeyen parça sayısı

    for parca_no, chunk in enumerate(chunks, 1):
        api_durum.canli_guncelle(parca=f"{parca_no}/{len(chunks)}")
        chunk_en = [p.strip() for p in chunk.split("\n\n") if p.strip()]
        ipucu = "\n\n".join(x for x in (anlam_ipucu(chunk_en, anlamlar, bolum_no),
                                          kalip_kurali.istem_notu(chunk_en, kurallar)) if x)
        result = _translate_chunk(
            client_factory, models, chunk_en, glossary, prev_tail, kosullar, ipucu,
        )
        # KISALMA (özetleme) onarımı, PARÇA düzeyinde ve TEK TUR.
        #
        # Parça düzeyi bilerek seçildi: kaynak tam burada elimizde, onarım yalnız
        # bozuk parçayı hedefler ve hizalama henüz denenmediği için ölçüt her
        # hâlükârda uygulanabilir. Bölüm düzeyinde ölçmek, tek bozuk parça için
        # bölümün TAMAMINI yeniden çevirtirdi.
        #
        # Zincir bunu KURTARAMAZ: düşme yalnız HATADA olur (429/503/404), başarılı
        # ama kötü bir yanıtta olmaz. Model 200 dönüp metni yarıya indirdiğinde
        # hiçbir kural çiğnenmiş olmuyor — onarımı buradan tetiklemek şart.
        oran = uzunluk_orani(_strip_markers(result.get("translation") or ""), chunk)
        if kisalmis_mi(oran):
            with api_durum.baglam(asama="kisalma_onarimi"):
                yeniden = _translate_chunk(
                    client_factory, models, chunk_en, glossary, prev_tail, kosullar, ipucu,
                    geri_bildirim=_ret_notu(
                        f"çeviri kaynağın belirgin biçimde kısası çıktı (uzunluk oranı {oran:.2f}); "
                        "cümle, betimleme ya da diyalog atlanmış ya da özetlenmiş."),
                )
            yeni_oran = uzunluk_orani(
                _strip_markers(yeniden.get("translation") or ""), chunk
            )
            # DAHA UZUN olanı tut. İkinci tur da kısa gelebilir (aynı model, aynı
            # dikkat kayması) ve onu körlemesine kabul etmek daha çok içerik
            # kaybettirirdi. Tur SAYISI bir: döngü kurmak maliyeti — ücretli model
            # seçiliyken PARAYI — katlar, ve `_kalintiyi_onar` de aynı gerekçeyle
            # tek turdur.
            if (yeni_oran or 0) > (oran or 0):
                result = yeniden
                oran = yeni_oran
                if yeniden.get("model"):
                    used_models[yeniden["model"]] = None
        # TERİM ALANI onarımı (2026-10-17, shadow-slave #1021): model yanıtta ad/terim
        # alanlarını HİÇ yazmadıysa o parçada geçen yeni adlar sessizce kaybolur ve
        # bir daha önerilmeyebilir (önbellek isabeti yeniden çeviri tetiklemez). Tek
        # tur, kısalma onarımıyla aynı gerekçe. Yeni hâl ancak alanları taşıyor,
        # kısalmamış ve ilk hâlden daha kötü hizalanmamışsa alınır: terimler ile metin
        # aynı yanıttan gelmeli, yoksa önerilen karşılık metindekiyle ayrışırdı.
        # BOZUK liste de aynı sınıftır (2026-10-18, #1001 ters, #1026 iki taraf Türkçe):
        # alan var ama anahtarlar kaynakta geçmediği için hepsi uydurma diye elenir.
        # 2026-12-14 (2167): eskiden bütün parça yeniden ÇEVRİLİYORDU (40 sn) ve liste yine bozuk
        # gelince sonuç atılıyordu. Artık yalnız adları soran kısa istek: çeviri metni aynı kalır,
        # karşılıklar o metinden okunur (karma seçenekteki çıkarıcının aynısı).
        if (_terim_alani_sorunlu(result, chunk) and not hafif and not onarim
                and ceviri_asamalari.acik("terim_alani")):
            cikan = _terimleri_ayri_cikar(client_factory, models, chunk,
                                          _strip_markers(result.get("translation") or ""), glossary,
                                          asama="terim_alani_onarimi")
            if cikan is not None:
                adlar_c, terimler_c = cikan
                aday = {**result, "detected_names": sorted(adlar_c), "detected_terms": terimler_c,
                        "alan_eksik": False}
                if not _terim_alani_sorunlu(aday, chunk):
                    result = aday
        if _terim_alani_sorunlu(result, chunk) and not hafif and not onarim:
            terim_alani_eksik += 1
            logging.getLogger(__name__).warning(
                "çeviri yanıtında ad/terim alanları yok ya da bozuk; bu parçadaki yeni adlar önerilmedi"
                " (bölüm %s, model %s)", bolum_no, result.get("model"))
        if result.get("model"):
            used_models[result["model"]] = None
        for name in result["detected_names"]:
            if name and name not in glossary:
                new_names.add(name)
        # Karakter dışı özel adlar Türkçe karşılığıyla sabitlenir; ilk gören kazanır
        # (bölüm içinde tekrar gelirse ilki korunur), sözlükteki kullanıcı kaydı hep üstün.
        for kaynak, hedef in (result.get("detected_terms") or {}).items():
            if kaynak and hedef and kaynak not in glossary:
                new_terms.setdefault(kaynak, hedef)
        chunk_tr = _split_by_markers(result["translation"], len(chunk_en))
        kismi = (_kismi_isaretler(result.get("translation") or "", len(chunk_en))
                 if chunk_tr is None and os.getenv("CEVIRI_HIZALAMA_ONARIM", "1") != "0" else None)
        if kismi:
            # KISMİ EŞLEŞME ONARIMI (2026-12-14): yalnız işareti bozuk paragraflar yeniden çevrilir.
            sagl, sira = kismi
            try:
                with api_durum.baglam(asama="hizalama_onarimi"):
                    yeniden = _translate_chunk(
                        client_factory, models, [chunk_en[k - 1] for k in sira], glossary,
                        prev_tail, kosullar, ipucu)
            except Exception:  # noqa: BLE001 — best-effort: aşağıdaki bütün-parça onarımı dener
                yeniden = None
            parcalar = _split_by_markers((yeniden or {}).get("translation") or "", len(sira))
            if parcalar is not None:
                aday = [sagl.get(k) for k in range(1, len(chunk_en) + 1)]
                for k, t in zip(sira, parcalar):
                    aday[k - 1] = t
                if not kisalmis_mi(uzunluk_orani("\n\n".join(aday), chunk)):
                    chunk_tr = aday
                    if yeniden.get("model"):
                        used_models[yeniden["model"]] = None
                    for name in yeniden.get("detected_names") or []:
                        if name and name not in glossary:
                            new_names.add(name)
                    for kaynak, hedef in (yeniden.get("detected_terms") or {}).items():
                        if kaynak and hedef and kaynak not in glossary:
                            new_terms.setdefault(kaynak, hedef)
        if chunk_tr is None and os.getenv("CEVIRI_HIZALAMA_ONARIM", "1") != "0":
            # HİZALAMA ONARIMI (2026-10-16, Faz A5; kör nokta K7): hizalama tutmayan
            # parça bütün paragraf denetimlerinden (sözlük, kalıntı, karşılık, sayı,
            # kalite) KAÇIYORDU — en bozuk çeviri, hiç denetlenmeyen çeviriydi. Bir kez
            # daha denenir; yeni hâl ancak hizalanır VE kısalmamışsa alınır. Tek tur:
            # kısalma onarımıyla aynı gerekçe (döngü maliyeti katlar).
            try:
                with api_durum.baglam(asama="hizalama_onarimi"):
                    yeniden = _translate_chunk(
                        client_factory, models, chunk_en, glossary, prev_tail, kosullar, ipucu,
                        geri_bildirim=_ret_notu(
                            "[[n]] paragraf işaretleri eksik, birleşik ya da sırasız döndü; her "
                            "paragrafın başına kendi işaretini koy, hiçbirini birleştirme."),
                    )
            except Exception:  # noqa: BLE001 — best-effort: ilk çeviri elde, onu kaybetme
                yeniden = None
            if yeniden:
                yeni_tr = _split_by_markers(yeniden.get("translation") or "", len(chunk_en))
                yeni_oran = uzunluk_orani(_strip_markers(yeniden.get("translation") or ""), chunk)
                if yeni_tr is not None and not kisalmis_mi(yeni_oran):
                    result, chunk_tr = yeniden, yeni_tr
                    if yeniden.get("model"):
                        used_models[yeniden["model"]] = None
                    for name in yeniden.get("detected_names") or []:
                        if name and name not in glossary:
                            new_names.add(name)
                    for kaynak, hedef in (yeniden.get("detected_terms") or {}).items():
                        if kaynak and hedef and kaynak not in glossary:
                            new_terms.setdefault(kaynak, hedef)
        if chunk_tr is not None:
            tr_paras.extend(chunk_tr)
            en_paras.extend(chunk_en)
            prev_tail = _last_sentences("\n\n".join(chunk_tr[-2:]), 2)
        else:
            # Hizalama tutmadı: işaretleri temizleyip tek blok ekle, kaynağı bırak.
            clean = _strip_markers(result["translation"])
            tr_paras.append(clean)
            en_paras.append(chunk)
            aligned = False
            prev_tail = _last_sentences(clean, 2)

    if iz is not None:
        iz["ham_ceviri"] = "\n\n".join(tr_paras)
        if terim_alani_eksik:
            iz["terim_alani_eksik"] = terim_alani_eksik
        iz["asamalar"].append({"asama": "ham_ceviri", "metin": list(tr_paras)})
    # Kaynakta hiç geçmeyen anahtarlar (model uydurması) sözlüğe girmemeli. Terimler
    # ÖNCE süzülür: `ayikla_karakter_adlari` 1. elemesinde bu listeyi kullanıyor,
    # elenmiş bir anahtarın karakter adını sessizce kurtarması istenmez.
    # İNGİLİZCE KALAN paragrafları onar. Hizalama tutmadıysa ölçüt uygulanamaz:
    # hangi Türkçe paragrafın hangi İngilizce paragrafa karşılık geldiği bilinmiyor.
    kalinti: dict[int, str] = {}
    alfabe: dict[int, str] = {}
    if aligned:
        kalinti = ingilizce_kalinti(tr_paras, en_paras, glossary)
        if kalinti:
            # Onarım turu AYRI aşama olarak kaydedilir: "bölüm başına kaç istek"
            # sorusu ancak böyle cevaplanır (onarım da kotadan düşer).
            with api_durum.baglam(asama="kalinti_onarimi"):
                kalinti = _kalintiyi_onar(
                    client_factory, paragraf_zinciri, tr_paras, en_paras, kalinti,
                    glossary, used_models, new_names, new_terms, kosullar,
                )
        # YABANCI ALFABEYE kayan sözcükleri onar (bkz. ALFABE DENETİMİ). Kalıntı
        # onarımından SONRA koşar: o tur paragrafı zaten yenilemiş olabilir,
        # önce ölçmek boşa bir istek attırırdı. Aşama düğmesi YOK — sızıntı tam
        # da ek aşamalar kapalıyken kalıcı önbelleğe giriyor.
        alfabe = alfabe_kalintisi(tr_paras, en_paras)
        if alfabe:
            with api_durum.baglam(asama="alfabe_onarimi"):
                alfabe = _alfabeyi_onar(
                    client_factory, paragraf_zinciri, tr_paras, en_paras, alfabe,
                    glossary, used_models, new_names, new_terms, kosullar,
                )
        # SÖZLÜK ihlalini de onar. Tespit tek başına yetmiyordu: bayrak künyeye
        # yazılıp okuyucuda ⚠ çıkıyor ama çeviri kalıcı önbelleğe bozuk giriyor
        # ve önbellek isabeti bir daha çeviri tetiklemediği için kullanıcı o
        # terimi SONSUZA DEK İngilizce görüyordu (shadow-slave #376/#378/#381).
        # Kalıntı onarımından SONRA koşar: o tur paragrafı zaten yenilemiş
        # olabilir, önce ölçmek boşa bir istek attırırdı.
        ihlalli = sozluk_ihlali_paragraflari(glossary, tr_paras, en_paras, kosullar)
        if ihlalli:
            with api_durum.baglam(asama="sozluk_onarimi"):
                _paragraflari_yeniden_cevir(
                    client_factory, paragraf_zinciri, tr_paras, en_paras, sorted(ihlalli),
                    glossary, used_models, new_names, new_terms, kosullar,
                )
        # KARŞILIK SAPMASI (Faz A2): terim çevrilmiş ama kayıttan FARKLI karşılıkla.
        # Sözlük onarımından SONRA: o tur paragrafı zaten düzeltmiş olabilir.
        # Onarım VARSAYILAN KAPALI (`CEVIRI_KARSILIK_ONARIM=1` açar): kalibrasyonda
        # sapmaların bir kısmı YANLIŞ KAYITTAN geliyordu (`The seven -> Yediler` sayı
        # anlamında da) ve onarım hatalı kuralı metne zorla basardı — Saint dersi.
        # Ölçüm ve künye bayrağı her zaman açık; onarım gerçek koşuyla ölçülmeden açılmaz.
        sapmali = karsilik_sapmasi_paragraflari(glossary, tr_paras, en_paras, kosullar)
        if sapmali and os.getenv("CEVIRI_KARSILIK_ONARIM", "0") == "1":
            with api_durum.baglam(asama="karsilik_onarimi"):
                _sapmayi_onar(client_factory, paragraf_zinciri, tr_paras, en_paras, sapmali,
                              glossary, used_models, new_names, new_terms, kosullar)
        # SAYI/ÖLÇEK (Faz A3): "two thousand" -> "iki yüz". Onarım VARSAYILAN AÇIK
        # (`CEVIRI_SAYI_ONARIM=0` kapatır): sözlüğe kural yazmaz ve kabul kapısı katı —
        # yeni hâl değeri taşımıyorsa özgün paragraf kalır, yani sahte bulgu yalnız bir
        # istek harcar. Kalibrasyonda bulgu nadir (SS 991 bölümde 8 paragraf).
        from . import sayi_denetimi
        sayisiz = sayi_denetimi.paragraf_uyumsuzluklari(tr_paras, en_paras)
        if sayisiz and os.getenv("CEVIRI_SAYI_ONARIM", "1") != "0":
            with api_durum.baglam(asama="sayi_onarimi"):
                _sayiyi_onar(client_factory, paragraf_zinciri, tr_paras, en_paras, sayisiz,
                             glossary, used_models, new_names, new_terms, kosullar)
    # ÇİFT ANLAMLI AD denetimi (Saint gölge/rütbe, Faz 1H). Terminoloji onarımından
    # SONRA: o tur paragrafı zaten yenilemiş olabilir. Hizalama şart (paragraf eşlemesi).
    anlam_metrik = None
    if aligned and anlam_denetimi:
        anlam_metrik = _anlam_denetle_ve_onar(
            client_factory, paragraf_onarim_zinciri(models), tr_paras, en_paras, anlam_denetimi, bolum_no,
            kosullar, used_models,
        )

    if iz is not None:
        iz["asamalar"].append({"asama": "eski_onarimlar_sonrasi", "metin": list(tr_paras)})
    # TÜRKÇE CİLALAMA (2026-10-13, kullanıcı kararı; `CEVIRI_CILALA=1`, varsayılan kapalı):
    # çeviri kokusunu ayrı bir turda giderir, ardından kalite katmanı kaynağa karşı
    # denetler. Tur çeviriyi düşürmez; yeni sözlük ihlali/İngilizce kalıntı getiren
    # paragraf özgün kalır. Ölçüm ve gerekçe: `core/ceviri_cilala.py`.
    cilalama_oncesi = None
    if ceviri_asamalari.calisir("cilalama", paragraf=hafif) and tr_paras and aligned:
        from . import ceviri_cilala
        cilalama_oncesi = list(tr_paras)
        def cilala_uret(user, system, asama):
            with api_durum.baglam(asama=asama):
                return _izli_uret(client_factory, cilalama_zinciri(models), user, system=system,
                                  max_tokens=MAX_OUTPUT_TOKENS)
        sapma_oncesi = karsilik_sapmasi_paragraflari(glossary, tr_paras, en_paras, kosullar)
        def cilala_ihlalleri(paragraflar):
            # Karşılık sapması: yalnız cilalamanın YENİ getirdiği sayılır (önceden olan
            # sapma cilalamanın kusuru değil, onu reddettirmemeli).
            yeni_sapma = karsilik_sapmasi_paragraflari(glossary, paragraflar, en_paras, kosullar)
            return (set(sozluk_ihlali_paragraflari(glossary, paragraflar, en_paras, kosullar))
                    | set(ingilizce_kalinti(paragraflar, en_paras, glossary))
                    | set(alfabe_kalintisi(paragraflar, en_paras))
                    | {i for i, s in yeni_sapma.items() if len(s) > len(sapma_oncesi.get(i, {}))})
        # Henüz sözlüğe yazılmamış yeni adlar da metinde korunur. Mevcut kullanıcı
        # karşılıkları önceliklidir; bu geçici liste kalıcı sözlük kuralı olmaz.
        cilalama_sozlugu = {**dict.fromkeys(new_names, ""), **(glossary or {})}
        cilalama = ceviri_cilala.cilala(tr_paras, en_paras, _relevant_glossary(cilalama_sozlugu, text),
                                        cilala_uret, cilala_ihlalleri)
        if cilalama.get("model"):
            used_models[cilalama["model"]] = None
        if iz is not None:
            iz["cilalama"] = cilalama
            iz["asamalar"].append({"asama": "cilalama_sonrasi", "metin": list(tr_paras)})
    kalite_metrik = None
    if ceviri_asamalari.calisir("kalite", paragraf=hafif) and tr_paras:
        from . import ceviri_kalite
        # KAYDET, İŞARETLE (2026-10-11, kullanıcı kararı): kalite katmanı çeviriyi
        # düşürmez. Denetim yapılamazsa çeviri "denetlenemedi" durumuyla kaydedilir.
        def denetlenemedi(neden):
            return {"surum": 2, "durum": "denetlenemedi", "neden": neden, "denetlenen": 0,
                    "onarilan": [], "onarilamayan": [], "supheli": [], "onarim_modeli": None}
        # Denetim bütün bölümü görür; onarım yalnız kanıtlı hatalı paragrafları.
        # Aynı seçilmiş zincir kullanılır: ücretsiz seçim ücretli modele geçmez.
        ilgili = _relevant_glossary(glossary, text)
        tekili = _tekili_kayitli_cogullar(glossary)
        kalite_models = kalite_zinciri(models)
        kalite_onarim_models = paragraf_onarim_zinciri(kalite_models)
        def kalite_uret(user, system, asama, zincir=None):
            if zincir is None:  # yedek tur kendi zincirini verir
                zincir = kalite_onarim_models if asama == "kalite_onarimi" else kalite_models
            from contextlib import nullcontext
            sema_baglami = yanit_semasi(None) if "_YANIT_SEMASI" in globals() else nullcontext()
            # Paket denetimi/doğrulama/karşılaştırma yanıtı kısa bir JSON'dur; Gemma döngüye girince
            # 32K token yazıp tek çağrıda 5 dk harcıyordu (2026-12-14 ölçümü, 304 sn). Onarım tam sınırda kalır.
            sinir = KALITE_DENETIM_TOKEN if asama != "kalite_onarimi" else MAX_OUTPUT_TOKENS
            with api_durum.baglam(asama=asama), sema_baglami:
                return _izli_uret(client_factory, zincir, user, system=system, max_tokens=sinir)
        # Son tur onarımı yapan zincirle kıyaslanır: kalite modeli son turla aynı, paragraf onarımı
        # başka modelken (2026-12-18 canlı ayarı) denetim zinciriyle kıyas son turu hiç koşturmuyordu.
        yedek_models = yedek_zinciri(kalite_onarim_models)
        def kabul_kontrolu(yeni):
            # Kabul edilen her onarım, kendi paragrafındaki bütün eski
            # kontrollerden geçmeli; başka paragraftaki ihlal onu maskelemez.
            degisen = {i for i, t in enumerate(yeni) if t != tr_paras[i]}
            # Sözlük ve sapma denetimi paragraf başına bağımsız: yalnız değişenler denetlenir.
            # 2167'de 1664 kayıtlık sözlükle bütün bölüm aday başına 2,3 sn, onarım başına ~30 sn tutuyordu.
            d = sorted(degisen)
            def yalniz_degisen(f, paras):
                return {d[j]: v for j, v in f(glossary, [paras[i] for i in d],
                                               [en_paras[i] for i in d], kosullar).items()}
            ihlal = yalniz_degisen(sozluk_ihlali_paragraflari, yeni)
            kalan = ingilizce_kalinti(yeni, en_paras, glossary)
            # Onarım, değiştirdiği paragrafa yabancı ALFABE de getiremez.
            yabanci = alfabe_kalintisi(yeni, en_paras)
            if (degisen.intersection(ihlal) or degisen.intersection(kalan)
                    or degisen.intersection(yabanci)):
                return False
            # Onarım, değiştirdiği paragrafa YENİ karşılık sapması getiremez.
            simdi = yalniz_degisen(karsilik_sapmasi_paragraflari, tr_paras)
            sonra = yalniz_degisen(karsilik_sapmasi_paragraflari, yeni)
            if any(len(sonra.get(i, {})) > len(simdi.get(i, {})) for i in degisen):
                return False
            if anlam_denetimi:
                from . import anlam_ayirici
                son = anlam_ayirici.anlam_ihlalleri(en_paras, yeni, anlam_denetimi, bolum_no)
                if any(x["paragraf"] in degisen for liste in son.values() for x in liste):
                    return False
            return True
        if not aligned:
            kalite_metrik = denetlenemedi("Paragraf hizalaması kurulamadı; kalite denetimi yapılmadı.")
        else:
            try:
                kalite_metrik = ceviri_kalite.denetle_ve_onar(
                    tr_paras, en_paras, ilgili,
                    {k: v for k, v in (kosullar or {}).items() if k in ilgili},
                    kalite_uret, kabul_kontrolu,
                    iz=iz.setdefault("kalite_deneyi", {}) if iz is not None else None,
                    onceki_tr=cilalama_oncesi, paragraf_denetimi=True,
                    kural_denetimi=lambda i, metin: kalip_kurali.ihlaller(en_paras[i], metin, kurallar),
                    yazim=lambda p, k: yazim_denetimi.supheler(p, k, ilgili),
                    okur=kalip_kurali.geri_bildirim(book_slug),
                    yedek_uret=(lambda u, s_, a: kalite_uret(u, s_, a, yedek_models)) if yedek_models else None,
                    sozluk_suz=lambda metin: _relevant_glossary(glossary, metin, tekili),
                )
            except ceviri_kalite.KaliteHatasi as exc:
                kalite_metrik = denetlenemedi(str(exc))
        # Yalnız kabul edilen onarımların modelleri çeviri künyesine girer. Onarım
        # birden çok tur sürebilir ve turlar zincirin farklı halkalarına düşebilir.
        for model in kalite_metrik.get("onarim_modelleri") or []:
            used_models[model] = None
        kalinti = ingilizce_kalinti(tr_paras, en_paras, glossary)
        # Alfabe bayrağı da yeniden ölçülür: cilalama/kalite turları paragrafı
        # yenilemiş olabilir. Ölçüm var, YENİ onarım turu yok — kabul kapıları
        # (`cilala_ihlalleri`, `kabul_kontrolu`) yeni sızıntıyı zaten reddediyor,
        # dolayısıyla burada kalan bayrak onarılamamış olandır.
        alfabe = alfabe_kalintisi(tr_paras, en_paras)
        # Ayrıntılı kaynak/önce/sonra izleri teknik kayıtta kalır; okuyucuya
        # yalnız sayaç/şüphe özeti taşınır, bölüm yanıtı iki kez şişirilmez.
        if iz is not None:
            iz["kalite"] = kalite_metrik
        kalite_metrik = {k: v for k, v in kalite_metrik.items()
                         if k not in {"bulgular", "onarim_kaniti"}}
        if aligned:
            # Paragraf tekrarı (Ö5): deterministik, model çağrısı yok; künyede şüphe olur.
            tekrar = ceviri_kalite.paragraf_tekrarlari(tr_paras, en_paras)
            if tekrar:
                kalite_metrik["supheli"] = sorted(
                    (kalite_metrik.get("supheli") or []) + tekrar, key=lambda x: x["paragraf"])
                kalite_metrik["durum"] = "supheli"

    if onarim and not hafif and tr_paras:
        # Karma seçenekte yeni adları çevirmen değil onarım modeli çıkarır (bkz. `_terimleri_ayri_cikar`).
        cikan = _terimleri_ayri_cikar(client_factory, onarim_zinciri, text, "\n\n".join(tr_paras), glossary)
        if cikan is None:
            terim_alani_eksik += 1
            logging.getLogger(__name__).warning(
                "ayrı terim çıkarma başarısız; çevirmenin ad/terim listesi kullanıldı (bölüm %s)", bolum_no)
        else:
            new_names.clear(); new_terms.clear()
            new_names.update(cikan[0]); new_terms.update(cikan[1])
    new_terms = ayikla_terim_anahtarlari(new_terms, text)
    translation = "\n\n".join(tr_paras)
    if analiz is not None:
        # Ayrı analizde önerilen karşılık ancak gerçekten kullanıldıysa bekleme
        # kapısına aday gider. Kullanılmayan öneri kalıcı sözlük kuralı olamaz.
        new_names.clear(); new_terms.clear()
        for x in ceviri_baglam.kullanilan_adaylar(analiz, en_paras, tr_paras):
            if x["tur"] == "kisi":
                new_names.add(x["kaynak"])
            else:
                new_terms[x["kaynak"]] = x["hedef"]
        if book_slug and bolum_url and type(bolum_no) is int:
            ceviri_izleri.ozet_yaz(bolum_url, book_slug, bolum_no, text, analiz)
    if ozet:
        # Zincirin halkası yalnız çeviri başarıyla bitince yazılır.
        from . import ozet_zinciri
        ozet_zinciri.yaz(bolum_url, book_slug, bolum_no, text, ozet, ozet_modeli)
    return {
        "translation": translation,
        "source": "\n\n".join(en_paras) if aligned else None,
        # Süzgeç ŞART: model karakter olmayan adları (lonca, şehir, eşya) düzenli
        # olarak bu kutuya sızdırıyor ve oraya düşen her ad sözlüğe İNGİLİZCE
        # çakılıyor (`merge_names`, X -> X) — kitap boyunca çevrilemez hâle gelir.
        "detected_names": ayikla_karakter_adlari(
            sorted(new_names), new_terms, translation, text
        ),
        "detected_terms": new_terms,
        # Künye: bölümü FİİLEN çeviren model(ler). Parçalar farklı halkalara düştüyse
        # hepsi yazılır ("… + …"); boş bölümde (hiç parça yok) None.
        "model": " + ".join(used_models) or None,
        # Onarımdan SONRA hâlâ İngilizce kalan paragraflar. Boş = temiz. Künyeye
        # yazılır ve okuyucuda ⚠ ile görünür; sessiz kalmak, kullanıcının bir
        # daha asla çeviri tetiklemeyecek bozuk bir önbellek satırıyla kalması
        # demekti.
        "ingilizce_kalinti": kalinti,
        # Onarımdan SONRA hâlâ yabancı alfabede kalan sözcükler (bkz. ALFABE
        # DENETİMİ). Aynı gerekçe: bayrak künyeye yazılır ve okuyucuda görünür,
        # yoksa kullanıcı bir daha çeviri tetiklemeyecek bozuk bir önbellek
        # satırıyla kalır.
        "alfabe_kalintisi": alfabe,
        # Onarımdan SONRA hâlâ sözlüğe uymayan terimler. Ölçüt bilerek BÖLÜM
        # geneli ve hizalamadan BAĞIMSIZ: onarım hizalama ister (hangi paragraf
        # bozuk?), denetim istemez (düz metin karşılaştırması). Hizalama
        # tutmadığında bayrağı düşürmek, kullanıcının bozuk bir bölümü hiçbir
        # uyarı görmeden okuması demekti.
        "glossary_leaks": sozluk_ihlalleri(
            glossary,
            "\n\n".join(en_paras) if aligned else text,
            translation,
            kosullar,
        ),
        # KARŞILIK SAPMASI, bütün onarımlardan SONRA: {kaynak: karşılık}. Paragraf
        # eşlemesi ister; hizalama tutmadıysa None (ölçülmedi), {} = temiz.
        "karsilik_sapmasi": _bolum_sapmasi(glossary, tr_paras, en_paras, kosullar) if aligned else None,
        # SAYI/ÖLÇEK uyumsuzluğu, onarımdan SONRA: {paragraf no (str): [eksik değerler]}.
        "sayi_uyumsuzlugu": _sayi_kunyesi(tr_paras, en_paras) if aligned else None,
        # KISALMA ölçümü, onarım turundan SONRA. ORANIN KENDİSİ saklanır, "kısa mı"
        # KARARI değil: eşik ileride kalibre edilirse kaydedilmiş bir karar sessizce
        # yanlışa dönerdi (aynı ders `kullanim.py`de token/maliyet ayrımıyla ödendi).
        # Ölçüt bölümün TAMAMI üzerinden ve hizalamadan BAĞIMSIZ — özetleme
        # hizalamayı öldürdüğü için hizalama isteyen bir bayrak tam da gerektiği
        # anda susardı. NULL = hiç ölçülmedi (eski satırlar, kaynaksız bölüm).
        "uzunluk_orani": uzunluk_orani(translation, text),
        # Çift anlamlı ad denetiminin sayaçları (künyeye yazılır, okura GÖSTERİLMEZ).
        # None = denetlenmedi (tanım yok ya da hizalama tutmadı).
        "anlam_denetimi": anlam_metrik,
        "ceviri_kalitesi": kalite_metrik,
        # Onarımdan sonra hâlâ ad/terim alanı gelmeyen parça sayısı. 0 değilse
        # `detected_terms` eksiktir: boş öneri "yeni ad yok" anlamına gelmez.
        "terim_alani_eksik": terim_alani_eksik,
        "chunk_count": len(chunks),
        # MOTOR fiilen çeviren model(ler)den türetilir. Sabit "gemini" yazmak,
        # Mistral zincirin ilk halkası olduğundan doğrudan yanlış bilgiydi:
        # Mistral'in çevirdiği bölüm rozette "GEMINI ile çevrildi" diyordu.
        "engine": motor_adi(" + ".join(used_models)),
    }


# Türkçe'ye özgü harfler: İngilizce KALACAK bir karakter adı bunları içermez.
# Gerçek bulgu: model `detected_names`'e "Kızıl Alev Kalesi" ve "Dark Oyuncular"
# yazdı, ikisi de sözlüğe "İngilizce korunacak" diye girdi.
_TR_HARF_RE = re.compile(r"[çğıİöşüÇĞÖŞÜ]")


def kaynakta_gecen(terim: str, kaynak: str, cogul_esnek: bool = False) -> bool:
    """Terim İNGİLİZCE kaynak metinde geçiyor mu (varyant + çekim toleranslı).

    Kaynak boşsa DAİMA True. Doğrulayamadığımız kaydı atmak, o adı "her bölümde
    yeniden karar" durumuna geri döndürür — sözlüğün var oluş sebebinin tersi.
    Eski önbellek satırlarında `source_text` NULL olabilir; orada eleme yapılmaz.

    Arama `_term_regex` ile: düz `in` kontrolü kesme işareti varyantını
    (``Heaven's Burial`` ~ ``Heaven’s Burial``, ölçülmüş gerçek vaka) kaçırır ve
    MEŞRU terimi eler.
    """
    if not (kaynak or "").strip() or not (terim or "").strip():
        return True
    return bool(_term_regex(terim, cogul_esnek).search(kaynak))


# Bozuk terim listesi eşiği. Ölçüm (2026-10-18, canlı izler, 77 çeviri çağrısı):
# sağlam listelerin en kötüsü %27 (3/11) kaynak dışı anahtar taşıyordu, bozuk iki
# liste %90 (18/20) ve %100 (48/48). Kısa listede oran oynak olduğu için en az 4 kayıt.
BOZUK_LISTE_ORANI = 0.5
BOZUK_LISTE_EN_AZ = 4


def terim_listesi_bozuk(terms: dict[str, str] | None, kaynak: str) -> bool:
    """`detected_terms` anahtarlarının en az yarısı kaynakta geçmiyor mu?

    Model listeyi ters (`'Gölge Feneri' -> 'Shadow Lantern'`) ya da iki tarafı Türkçe
    (`'Ateş Anısı' -> 'Ateş Anısı'`) yazınca `ayikla_terim_anahtarlari` hepsini uydurma
    diye eler ve bölümün yeni terimleri sessizce kaybolur. Ölçüt o süzgeçle AYNI
    karşılaştırmayı kullanır; ayrışırsa tekrar, süzgecin elemediği listeyi "bozuk" sayardı.
    """
    if not terms or len(terms) < BOZUK_LISTE_EN_AZ:
        return False
    disarida = sum(1 for k in terms if not kaynakta_gecen(k, kaynak, cogul_esnek=True))
    return disarida / len(terms) >= BOZUK_LISTE_ORANI


def _terim_alani_sorunlu(result: dict, kaynak: str) -> bool:
    """Terim alanı onarımını tetikleyen iki durum: alan hiç yok ya da liste bozuk."""
    return bool(result.get("alan_eksik")) or terim_listesi_bozuk(
        result.get("detected_terms"), kaynak)


def ayikla_terim_anahtarlari(
    terms: dict[str, str], kaynak: str
) -> dict[str, str]:
    """`detected_terms` anahtarlarından kaynakta geçmeyenleri (uydurma) at.

    Aynı gerekçe `detected_names` süzgecindeki 4. elemeyle ortak: model kaynakta
    hiç bulunmayan bir adı anahtar yapabiliyor (ölçüm: başka kitapların
    karakterleri sözlüğe düşmüştü). Kaynak yoksa hiçbir şey elenmez.
    """
    # Terimlerde çoğul esnek: model `Evil Beasts` bildirip kaynakta `Evil Beast`
    # geçiyorsa MEŞRU kaydı elemek, onu her bölümde yeniden karar konusu yapardı.
    # Şüphede kaydı bırakmak, kaybetmekten ucuzdur.
    return {
        k: v
        for k, v in (terms or {}).items()
        if kaynakta_gecen(k, kaynak, cogul_esnek=True)
    }


def ayikla_karakter_adlari(
    names: list[str], terms: dict[str, str], translation: str, kaynak: str = ""
) -> list[str]:
    """`detected_names`'ten gerçekten İngilizce kalan KİŞİ adlarını süz.

    Bu kutuya düşen her ad sözlüğe `X -> X` diye girer (`glossary.merge_names`) ve
    sözlük prompt'ta KURALdır: bir daha asla Türkçeye çevrilmez. Model ise kutuyu
    düzenli olarak karakter dışı adlarla dolduruyor — kullanıcının ölçtüğü sonuç,
    "karakter dışı her özel ad Türkçe olsun" kuralına rağmen sözlüğün İngilizce
    kayıtlarla dolması (`Blackwater Guild`, `Star-Moon Kingdom`, `Ancient Rock City`).

    Üç eleme, hepsi de modelin KENDİ çıktısına dayanır (tahmin/sözlük listesi yok):

    1. Ad `detected_terms`'te de varsa → Türkçe karşılık kazanır (orası daha bilgili).
    2. Ad Türkçe'ye özgü harf içeriyorsa → zaten Türkçeleştirilmiş, İngilizce sayma.
    3. Ad çeviri metninde AYNEN geçmiyorsa → model onu çeviride Türkçeleştirmiş
       demektir; `X -> X` yazmak modelin kendi kararıyla çelişir ve sonraki
       bölümleri İngilizceye zorlar.
    4. Ad İNGİLİZCE KAYNAKTA geçmiyorsa → İngilizce bir ad değildir. 1-3 bunu
       kaçırıyordu: model çevirdiği adı Türkçe hâliyle bu kutuya yazınca
       (ölçüm: `Bilgin`, `Kurnaz` — `Scholar`/`Shifty`'nin Türkçesi, kaynakta
       0 bölüm) 2. eleme saf-ASCII oldukları için, 3. eleme çeviride gerçekten
       geçtikleri için geçiriyordu. Kaynak verilmezse bu eleme koşmaz.

    Karşılaştırma `fold_term` üzerinden: Türkçe ek/yazım varyantı ("Nephis'in",
    "OreEmpire") adı elemesin.
    """
    ceviri = fold_term(translation)
    terim_anahtarlari = {fold_term(k) for k in terms}
    ayikli: list[str] = []
    for ad in names:
        anahtar = fold_term(ad)
        if not anahtar or anahtar in terim_anahtarlari:
            continue
        if _TR_HARF_RE.search(ad):
            continue
        if anahtar not in ceviri:
            continue
        if not kaynakta_gecen(ad, kaynak):
            continue
        ayikli.append(ad)
    return ayikli


SUGGEST_INSTRUCTION = (
    "Sen bir İngilizce→Türkçe web roman çevirmenisin. Sana bir ÖZEL AD ve geçtiği "
    "cümle verilecek; bu adın kitap sözlüğüne nasıl kaydedileceğine karar ver.\n"
    "Kural (çeviri sözlüğünün kuralıyla AYNI):\n"
    "- Ad bir KİŞİYİ adlandırıyorsa İngilizce KALIR: karşılık, adın kendisidir. "
    "Kişinin kendi adı da (Sunny) ad yerine geçen lakap da (Scholar, Shifty) bu sınıftadır.\n"
    + LAKAP_KURALI + GERCEK_AD_KURALI + LAKAP_AILE_KURALI +
    "- Başka her özel ad (yer, şehir, imparatorluk, lonca/klan/örgüt, eşya, silah, "
    "beceri/büyü/teknik, kategori unvanı, ırk, adlandırılmış canavar, sistem/dünya terimi) "
    "TÜRKÇE'ye çevrilir; karşılık o Türkçe biçimdir.\n"
    "- Bir örgüt/yer adının İÇİNDE kişi adı geçiyorsa o kişi adı İngilizce kalır, "
    "gerisi çevrilir ('Wang Lin's Hall' -> 'Wang Lin Salonu').\n"
    "- Türkçe karşılık GERÇEK Türkçe kelimelerden kurulmalı; kelimeleri uydurma "
    "biçimde birleştirme ('Lightshadow City' -> 'Işıkgölge Şehri' doğru, 'Işıkölge' "
    "YANLIŞ). Kaynaktaki büyük harf, korunması için sebep DEĞİLDİR.\n"
    "- CÜMLE bağlamı belirleyicidir: aynı sözcük bir kitapta kişi adı, başkasında "
    "yer adı olabilir ('Rain' bir karakter de olabilir, 'yağmur' da).\n"
    '- Yanıtı SADECE şu JSON ile ver: {"is_character": true/false, "target": "..."}\n'
    "- is_character true ise target ADIN KENDİSİDİR (İngilizce yazımıyla, değiştirme)."
)


def suggest_term(
    source: str,
    context: str = "",
    api_key: str = "",
    models: tuple[str, ...] | None = None,
) -> dict:
    """Seçilen özel ad için sözlük karşılığı öner (okuyucudaki hızlı ekleme kısayolu).

    Döner: ``{"source": str, "target": str, "is_character": bool}``.

    Karakter adı → ``target == source`` (İngilizce kalır); başka her özel ad →
    Türkçe karşılık. Bu, `pipeline._sozluge_isle`'ın otomatik davranışının elle
    ekleme yolundaki karşılığıdır: iki yol aynı kuralı uygulamazsa aynı kitapta
    iki farklı politika oluşurdu.
    """
    source = (source or "").strip()
    if not source:
        raise TranslateError("Terim boş.")
    if not ceviri_anahtari_var_mi(api_key):
        raise TranslateError(ANAHTAR_YOK_MESAJI)
    user = (
        f"ÖZEL AD: {source}\n\n"
        f"GEÇTİĞİ CÜMLE (bağlam): {(context or '').strip()[:600] or '(yok)'}"
    )
    response, _model = _izli_uret(
        _gemini_fabrikasi(api_key), models or oneri_zinciri(), user,
        system=SUGGEST_INSTRUCTION, max_tokens=512,
    )
    try:
        data = json.loads((response.text or "").strip().strip("`"))
    except (json.JSONDecodeError, TypeError, AttributeError):
        data = {}
    is_char = bool(data.get("is_character"))
    hedef = (data.get("target") or "").strip()
    # Karakterde karşılık DAİMA kaynağın kendisi: model "Sunny -> Güneşli" gibi bir
    # şey döndürse bile sözlük kuralı bunu yasaklıyor.
    if is_char or not hedef:
        hedef = source
    return {"source": source, "target": hedef, "is_character": is_char}


CLASSIFY_INSTRUCTION = (
    "Sen bir İngilizce→Türkçe web roman çevirmenisin. Sana bir kitabın SÖZLÜĞÜNDEN "
    "özel ad listesi verilecek; hepsi şu an İngilizce korunuyor. Her ad için bunun "
    "doğru olup olmadığına karar ver.\n"
    "Kural (çeviri sözlüğünün kuralıyla AYNI):\n"
    "- Ad bir KİŞİYİ adlandırıyorsa İngilizce KALIR: karşılık adın kendisidir. "
    "Kişinin kendi adı da (Sunny) ad yerine geçen lakap da (Scholar, Shifty) bu sınıftadır.\n"
    + LAKAP_KURALI + GERCEK_AD_KURALI + LAKAP_AILE_KURALI +
    "- Başka her özel ad (yer, şehir, imparatorluk, krallık, kale, lonca/klan/örgüt, "
    "eşya, silah, zırh, beceri/büyü/teknik, kategori unvanı, ırk, sınıf, adlandırılmış canavar, "
    "olay, sistem/dünya terimi) TÜRKÇE'ye çevrilir; karşılık o Türkçe biçimdir.\n"
    "- Bir örgüt/yer adının İÇİNDE kişi adı geçiyorsa o kişi adı İngilizce kalır, "
    "gerisi çevrilir ('Wang Lin's Hall' -> 'Wang Lin Salonu').\n"
    "- Türkçe karşılık GERÇEK Türkçe kelimelerden kurulmalı; kelimeleri uydurma "
    "biçimde birleştirme ('Lightshadow City' -> 'Işıkgölge Şehri' doğru, 'Işıkölge' "
    "YANLIŞ). Kaynaktaki büyük harf, korunması için sebep DEĞİLDİR.\n"
    "- KİŞİ Mİ diye emin olamadığın adı KARAKTER say (is_character true): yanlış bir "
    "Türkçeleştirme kitap boyunca birebir uygulanır ve karakterin adını bozar.\n"
    '- Yanıtı SADECE şu JSON ile ver: {"terms": [{"source": "...", '
    '"is_character": true, "target": "..."}]}\n'
    "- source alanını sana verilen yazımla AYNEN geri ver ve listedeki HER ad için "
    "bir kayıt döndür; hiçbirini atlama."
)


# Karma seçenekte (Qwen + Gemma onarım) ad/terim çıkarıcısı. Kurallar çeviri talimatındaki
# detected_names/detected_terms kurallarının AYNISI: iki yol ayrışırsa sözlük ikiye bölünür.
TERIM_CIKARMA_INSTRUCTION = (
    "Sen İngilizce→Türkçe web roman çevirisinde özel ad çıkarıcısısın. Sana İngilizce KAYNAK ve "
    "başka bir çevirmenin TÜRKÇE ÇEVİRİSİ verilecek. Çeviriyi DEĞİŞTİRME; kaynakta geçen ve "
    "SÖZLÜKTE OLMAYAN özel adları aşağıdaki kurallarla listele. Kurallarda 'çeviride kullandığın' "
    "denen karşılık, verilen TÜRKÇE ÇEVİRİDE o ad için geçen karşılıktır.\n"
    + LAKAP_KURALI + GERCEK_AD_KURALI + LAKAP_AILE_KURALI
    + '- Yanıtı SADECE şu JSON ile ver: {"detected_names": ["..."], '
    '"detected_terms": {"İngilizce özel ad": "Türkçe karşılığı"}}\n'
    + SYSTEM_INSTRUCTION[SYSTEM_INSTRUCTION.index("- detected_names: "):].removesuffix(ROMAN_DILI)
)


def _terimleri_ayri_cikar(client_factory, models, kaynak: str, ceviri: str,
                          glossary: dict[str, str], asama: str = "terim_cikarma",
                          ) -> tuple[set[str], dict[str, str]] | None:
    """Yeni adları ayrı bir istekle çıkarır; başarısızlıkta None (çağıran kendi listesini korur).

    Kullanıcı isteği (2026-12-14): karma seçenekte terimleri Gemma çıkarsın. Ölçülen vaka 2166:
    Qwen sıradan sözcükleri (Knights, Squires, Throne room) özel ad sanıp sözlüğe önerdi, Gemma
    aynı bölümde yalnız gerçek adı (Gwyn) buldu. Çeviri metni Qwen'in, karşılık ondan okunur.
    """
    bilinen = sorted(_relevant_glossary(glossary, kaynak))
    okur = _OKUR_TERIM_NOTU.get()
    user = ((f"{okur}\n\n" if okur else "")
            + (f"SÖZLÜKTE OLANLAR (bunları yazma): {', '.join(bilinen)}\n\n" if bilinen else "")
            + f"İNGİLİZCE KAYNAK:\n{kaynak}\n\nTÜRKÇE ÇEVİRİ:\n{ceviri}")
    sistem = (TERIM_CIKARMA_INSTRUCTION.replace(_ESKI_OLCUT, _YENI_OLCUT)
              if terim_olcutu_acik() else TERIM_CIKARMA_INSTRUCTION)
    try:
        with api_durum.baglam(asama=asama):
            response, _model = _izli_uret(client_factory, models, user, system=sistem,
                                          max_tokens=MAX_OUTPUT_TOKENS)
        veri = json.loads((response.text or "").strip().strip("`").removeprefix("json"))
    except (TranslateError, ValueError, TypeError, AttributeError):
        return None
    adlar = veri.get("detected_names") if isinstance(veri, dict) else None
    terimler = veri.get("detected_terms") if isinstance(veri, dict) else None
    if not isinstance(adlar, list) or not isinstance(terimler, dict):
        return None
    adlar = {str(a).strip() for a in adlar} - {""} - set(glossary)
    terimler = {str(k).strip(): str(v).strip() for k, v in terimler.items()}
    return adlar, {k: v for k, v in terimler.items() if k and v and k not in glossary}


def classify_terms(
    terms: list[str],
    api_key: str = "",
    book_title: str = "",
    models: tuple[str, ...] | None = None,
) -> dict[str, dict]:
    """Sözlükte İngilizce korunan adları TOPLU sınıflandır (bakım aracı).

    `suggest_term`'ün liste hâli: `scripts/sozluk_gozden_gecir.py` bununla eski
    kayıtları gözden geçirir. Neden gerek var: `detected_names` süzgeci yalnız
    BUNDAN SONRA çevrilecek bölümleri korur; kitapların sözlüğüne çakılmış eski
    "X -> X" kayıtları (ölçüldü: bir kitapta 201 kaydın 173'ü) prompt'ta KURAL
    olmaya devam eder ve o adlar bir daha asla Türkçeleşmez.

    Döner: ``{kaynak: {"is_character": bool, "target": str}}`` — modelin karşılık
    vermediği ad listeye HİÇ girmez (kaydı olduğu gibi bırakmak, uydurma bir
    karşılıkla değiştirmekten yeğdir).
    """
    temiz = [t.strip() for t in terms if (t or "").strip()]
    if not temiz:
        return {}
    if not ceviri_anahtari_var_mi(api_key):
        raise TranslateError(ANAHTAR_YOK_MESAJI)
    user = (
        (f"KİTAP: {book_title}\n\n" if book_title else "")
        + "ADLAR:\n" + "\n".join(f"- {t}" for t in temiz)
    )
    response, _model = _izli_uret(
        _gemini_fabrikasi(api_key), models or secili_zincir(), user,
        system=CLASSIFY_INSTRUCTION, max_tokens=MAX_OUTPUT_TOKENS,
    )
    try:
        data = json.loads((response.text or "").strip().strip("`").removeprefix("json"))
    except (json.JSONDecodeError, TypeError, AttributeError):
        return {}
    # Model kaynağı yazım varyantıyla geri verebiliyor → fold ile eşle, ama sözlükteki
    # ÖZGÜN yazımı anahtar yap (set_term o yazımı güncellemeli).
    fold_map = {fold_term(t): t for t in temiz}
    out: dict[str, dict] = {}
    for kayit in data.get("terms") or []:
        if not isinstance(kayit, dict):
            continue
        kaynak = fold_map.get(fold_term(str(kayit.get("source") or "")))
        hedef = str(kayit.get("target") or "").strip()
        if not kaynak or not hedef:
            continue
        is_char = bool(kayit.get("is_character"))
        out[kaynak] = {"is_character": is_char, "target": kaynak if is_char else hedef}
    return out


def _split_by_markers(translation: str, n: int) -> list[str] | None:
    """``[[k]]`` işaretli çeviriyi paragraf listesine böler (1..n tam ve sıralıysa).

    Her segment, ``[[k]]`` ile bir sonraki işarete kadarki metin. 1..n işaretlerinin
    hepsi yoksa, bir paragraf boş kalırsa → None (çağıran hizalamasız akışa düşer).
    """
    if not translation:
        return None
    matches = list(MARKER_RE.finditer(translation))
    if not matches:
        return None
    parts: dict[int, str] = {}
    for i, m in enumerate(matches):
        k = int(m.group(1))
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(translation)
        seg = translation[start:end].strip()
        parts[k] = (parts[k] + "\n\n" + seg).strip() if k in parts else seg
    if set(parts) != set(range(1, n + 1)):
        return None
    out = [parts[k] for k in range(1, n + 1)]
    return None if any(not s for s in out) else out


KISMI_HIZALAMA_SINIRI = 1 / 3  # bozuk paragraf oranı bunu aşarsa bütün parça yeniden çevrilir


def _kismi_isaretler(translation: str, n: int) -> tuple[dict[int, str], list[int]] | None:
    """İşaretleri bozuk çeviride SAĞLAM paragraflar ve yeniden çevrilecek sıra numaraları (1..n).

    2026-12-14 (2167): tek bir eksik/birleşik işaret 68 paragrafın tamamını eşleşmesiz bırakıyor,
    kalite denetimi hiç koşmuyordu. Eksik işaretin metni çoğunlukla bir önceki paragrafa yapışır,
    o yüzden ondan önceki paragraf da onarılır; tekrar eden, sırası bozuk ya da aralık dışı işaret
    çevresiyle birlikte onarılır. İşaret hiç yoksa ya da bozukluk çok yaygınsa None.
    """
    matches = list(MARKER_RE.finditer(translation or ""))
    if not matches or n <= 0:
        return None
    parcalar: dict[int, list[str]] = {}
    bozuk: set[int] = set()
    onceki = 0
    for i, m in enumerate(matches):
        k = int(m.group(1))
        end = matches[i + 1].start() if i + 1 < len(matches) else len(translation)
        seg = translation[m.end():end].strip()
        if not 1 <= k <= n or k <= onceki:
            bozuk.update(x for x in (onceki, k) if 1 <= x <= n)
            continue
        parcalar.setdefault(k, []).append(seg)
        onceki = k
    for k in range(1, n + 1):
        segs = parcalar.get(k)
        if not segs or len(segs) > 1 or not segs[0]:
            bozuk.add(k)
            if not segs:
                j = max((x for x in parcalar if x < k), default=0)
                if j:
                    bozuk.add(j)
    if not bozuk or len(bozuk) > max(3, int(n * KISMI_HIZALAMA_SINIRI)):
        return None
    return {k: parcalar[k][0] for k in range(1, n + 1) if k not in bozuk}, sorted(bozuk)


def _strip_markers(text: str) -> str:
    return MARKER_RE.sub("", text or "").strip()


def _split_paragraphs(text: str, max_words: int = MAX_WORDS_PER_CHUNK) -> list[str]:
    """Paragraf sınırlarında böl; cümle ortasından asla bölme."""
    paragraphs = [p for p in text.split("\n\n") if p.strip()]
    chunks: list[str] = []
    current: list[str] = []
    current_words = 0

    for para in paragraphs:
        words = len(para.split())
        if current and current_words + words > max_words:
            chunks.append("\n\n".join(current))
            current, current_words = [para], words
        else:
            current.append(para)
            current_words += words

    if current:
        chunks.append("\n\n".join(current))
    return chunks or [text]


def _last_sentences(text: str, count: int = 2) -> str:
    sentences = re.split(r"(?<=[.!?…])\s+", text.strip())
    return " ".join(sentences[-count:]) if sentences else ""


def _tail_words(text: str, count: int) -> str:
    """Metnin son ``count`` kelimesi (bölümler arası bağlam için).

    Cümle sayısıyla değil kelimeyle ölçülür: bir bölümün sonu tek uzun cümle de
    olabilir, otuz kısa replik de — bağlam bütçesi ikisinde de aynı kalmalı."""
    words = (text or "").split()
    if not words:
        return ""
    return " ".join(words[-count:])


# Terim parçalama: aynı özel ad metinde farklı yazımlarla geçebiliyor
# ("Ore Empire" ~ "OreEmpire" ~ "Ore-Empire"). Deseni kelime PARÇALARINDAN kurup
# aralarına esnek ayırıcı koyarız; yoksa sözlükte kayıtlı terim süzmede kaybolur,
# prompt'a hiç girmez ve model o adı her bölümde yeniden çevirir (gerçek bulgu).
_TERM_SEP_RE = re.compile(r"[\s\-_'’.·]+")
# Ters yön: sözlükte BİTİŞİK kayıtlı terim ("OreEmpire") metinde ayrık geçebilir.
# İç büyük harf sınırından bölünür; tek parçalı ad ("Blackwater") bölünmez.
_CAMEL_RE = re.compile(r"[A-ZÇĞİÖŞÜ]?[a-zçğıöşü]+|[A-ZÇĞİÖŞÜ]+(?![a-zçğıöşü])|\d+")
_TERM_GLUE = r"[\s\-_'’]*"  # parçalar arası: hiç, boşluk, tire, alt çizgi…


def _term_parts(term: str) -> list[str]:
    """Terimi eşleştirilebilir kelime parçalarına ayırır (ayırıcı + CamelCase)."""
    parts = [p for p in _TERM_SEP_RE.split(term.strip()) if p]
    if len(parts) == 1:
        camel = _CAMEL_RE.findall(parts[0])
        # Eşitlik şartı: bölme kayıpsız olmalı, aksi halde ad bozulur.
        if len(camel) > 1 and "".join(camel) == parts[0]:
            return camel
    return parts


# Anahtarın SONUNDAKİ çoğul ekini isteğe bağlı kılmak için en az bu kadar kök kalmalı.
# Kısa köklerde ("Os" -> "O") eşleşme sıradan harflere bulaşırdı.
MIN_COGUL_KOK = 3


def _cogul_tekil_parcalari(parts: list[str]) -> list[str] | None:
    """Çoğul esnekliğinin SOYDUĞU biçim: son parçanın sonundaki `s` atılmış hâli.

    Esnetilemiyorsa None (`s` ile bitmiyor ya da kök `MIN_COGUL_KOK`'tan kısa).
    `_term_regex` ile `_tekili_kayitli_cogullar` bu TEK tanımı kullanır: ayrışırlarsa
    esnekliği kapatılan kayıt ile fiilen esnetilen biçim farklı şeyler olurdu.
    """
    if not parts or parts[-1][-1:].lower() != "s":
        return None
    kok = parts[-1][:-1]
    if len(kok) < MIN_COGUL_KOK:
        return None
    return parts[:-1] + [kok]


def _tekili_kayitli_cogullar(glossary: dict[str, str] | None) -> frozenset[str]:
    """Tekil biçimi sözlükte AYRICA kayıtlı olan çoğul kayıtlar: esneklikleri KAPALI.

    Çoğul esnekliği, tekili sözlükte OLMAYAN çoğul kayıt içindir (`tyrants` vakası).
    Tekil de kayıtlıysa tekil geçişin sahibi TEKİL kayıttır; çoğul kayıt onu da
    yakalarsa tekilin KOŞULUNU ezer. Ölçülen arıza (2026-09-23, sunucu): koşullu
    `Saint -> Aziz [gölgenin ADI ise İngilizce kalır]` yanında koşulsuz, otomatik
    eklenmiş `Saints -> Azizler`. Gölgenin adı geçen bölümlerde prompt'a koşulsuz
    çoğul satırı giriyor, adı DOĞRU koruyan çeviri de sahte `Saints` ihlali alıp
    gereksiz bir onarım isteği tetikliyordu: `Saints` bayrağı taşıyan 44 bölümün
    44'ünde çeviride gerçek bir "Saints" YOKTU. Koşulsuz çiftte de aynı sızıntı iki
    kez sayılıyordu (`Nightmare` + `Nightmares`). Etki alanı geniş: shadow-slave
    sözlüğünde tekili de kayıtlı 85 çoğul var.

    Sözlük başına BİR kez hesaplanıp `_terim_metinde`'ye geçirilir; kayıt başına
    sözlüğün tamamını katlamak paragraf döngüsünde karesel olurdu.
    """
    if not glossary:
        return frozenset()
    anahtarlar = {fold_term(k) for k in glossary if k}
    kume: set[str] = set()
    for kaynak in glossary:
        tekil = _cogul_tekil_parcalari(_term_parts(kaynak or ""))
        if tekil and fold_term("".join(tekil)) in anahtarlar:
            kume.add(kaynak)
    return frozenset(kume)


# Cumle ayirici: nokta/unlem/soru/uc-nokta + bosluk. Kisaltma ("Dr.") yanlis
# bolebilir ama koken cumlesi bir KUNYE bilgisidir, bir cumle bir fazla ya da
# eksik olmasi bilgiyi bozmaz — karmasik bir cumle ayirici bu is icin fazla.
_CUMLE_AYIRICI = re.compile(r"(?<=[.!?…])\s+")
# Kokene giden cumle kirpilir: sozluk ekraninda satir alti bir kunye satiri, alinti degil.
KOKEN_CUMLE_MAX = 300


def cumle_bul(metin: str, terim: str) -> str | None:
    """`terim`in metinde GECTIGI ilk cumle; yoksa None.

    Terim eslestirme `_term_regex` ile yapilir — sozlugun her yerinde kullanilan
    AYNI olcut. Duz `in` aramasi yazim varyantini (Ore-Imparatorlugu) kacirir ve
    kayitli bir terim icin koken cumlesi bulunamazdi.
    """
    metin = (metin or "").strip()
    terim = (terim or "").strip()
    if not metin or not terim:
        return None
    try:
        desen = _term_regex(terim)
    except re.error:
        return None
    for satir in metin.splitlines():
        for cumle in _CUMLE_AYIRICI.split(satir):
            c = cumle.strip()
            if c and desen.search(c):
                return c[:KOKEN_CUMLE_MAX]
    return None


_IES_UNSUZ = frozenset("bcdfghjklmnpqrstvwxz")


def _ies_koku(parca: str) -> str | None:
    """Ünsüz + `y` ile biten sözcüğün `-ies` çoğulu için kökü (`Memory` -> `Memor`).

    Desenin `s/es` kuyruğu bu çoğulu tanımıyordu (`Memories`, `Abilities`): kayıt
    yalnız çoğul geçen bölümde prompt'a girmiyor, denetim de eşleşme görmüyordu.
    Ölçüm (2026-10-19, canlı, shadow-slave): 11 terim, 883 geçiş, 272 bölüm; vaka
    #1040 `Memory -> Anı` varken "Memories" -> "Hatıra". Ünlü + `y` (`Day`, `Key`)
    `-ies` almaz, dokunulmaz."""
    if len(parca) >= 3 and parca[-1] in "yY" and parca[-2].lower() in _IES_UNSUZ:
        return parca[:-1]
    return None


@lru_cache(maxsize=2048)
def _term_regex(term: str, cogul_esnek: bool = False) -> re.Pattern[str]:
    """Terimi kelime-sınırlı, çekim ekine ve YAZIM VARYANTINA toleranslı arayan desen.

    ``Tier`` deseni ``Tier``, ``Tiers``, ``Tier's`` ile eşleşir; ``Tiernan`` ile
    eşleşmez. ``Ore Empire`` deseni ``OreEmpire`` ve ``Ore-Empire`` ile de eşleşir
    (parçalar arası ayırıcı serbest). Alfanümerik olmayan uçlarda ``\\b`` eşleşmeyi
    öldüreceğinden koşullu.

    ``cogul_esnek``: ANAHTARIN sonundaki çoğul ekini de isteğe bağlı yapar. Kuyruk
    eki (``s?``) çoğulu EKLİYOR ama ÇIKARMIYORDU, yani **çoğul kaydedilmiş bir terim
    tekilini asla yakalayamıyordu** — kayıt sözlükte durduğu hâlde prompt'a hiç
    girmiyordu. Ölçülen vaka (2026-08-23): ``tyrants -> Tiranlar`` kaydı varken metinde
    ``tyrant`` 22 kez tekil, 2 kez çoğul geçiyordu; 24 geçişin 22'si kaçtı ve model
    ``the Tyrant``ı serbestçe çevirdi.

    Gerçek sözlükte ölçüldü: ``s`` ile biten 53 kaydın 17'sinin kökü metinde geçiyor
    ve **17'si de meşru tekil/çoğul çifti** (``Evil Beast``/``Evil Beasts``,
    ``Hell Tank``/``Hell Tanks``) — bu veride yanlış eşleşme yok.

    Yine de VARSAYILAN KAPALI ve çağıran yalnız TÜRKÇE KARŞILIKLI ve tekili sözlükte
    AYRICA kayıtlı olmayan kayıtlarda açar (bkz. `_terim_metinde`,
    `_tekili_kayitli_cogullar`): risk sınıfı İngilizce korunan KİŞİ adlarıdır (``Nephis``
    -> ``Nephi``), ve orada yanlış eşleşmenin bedeli sıradan bir sözcüğü İngilizce
    bırakmaktır. Yalnız SON ``s`` düşürülür; ``es`` çoğulları (``Witches`` -> ``Witch``)
    kapsam dışıdır — fazla soymak gerçek bir kökü bozardı, eksik soymak yalnız
    fırsat kaçırır.
    """
    parts = _term_parts(term)
    if not parts:
        return re.compile(r"(?!)")  # hiçbir şeyle eşleşmeyen desen
    if cogul_esnek:
        # Kuyruktaki `s?` çoğulu geri getirir.
        parts = _cogul_tekil_parcalari(parts) or parts
    head = r"\b" if parts[0][:1].isalnum() else ""
    tail = r"(?:['’]s|es|s)?\b" if parts[-1][-1:].isalnum() else ""
    parcalar = [re.escape(p) for p in parts]
    kok = _ies_koku(parts[-1])
    if kok:
        parcalar[-1] = re.escape(kok) + "(?:y|ies)"
    core = _TERM_GLUE.join(parcalar)
    return re.compile(head + core + tail, re.IGNORECASE)


def _ingilizce_korunan(source: str, target: str) -> bool:
    """Kayıt fiilen "İngilizce korunacak" anlamına mı geliyor (`X -> X`)?

    Karşılaştırma `fold_term` ile: `Ore Empire -> OreEmpire` gibi bir kayıt da
    İngilizce korunuyor demektir. Bakım aracı (`scripts/sozluk_gozden_gecir.py`)
    da aynı ölçütü kullanıyor; iki yerde iki ayrı tanım olması, prompt'un ve
    raporun aynı kayıt için farklı karar vermesine yol açardı.
    """
    return fold_term(source) == fold_term(target or "")


def _cogul_esnek_mi(
    source: str, target: str, tekili_kayitli: frozenset[str] = frozenset()
) -> bool:
    """Bu kayıtta çoğul esnekliği açık mı? Desen de ön eleme de bu TEK karardan türer.

    Kapalı olduğu iki durum: İngilizce korunan kayıt (`Nephis` -> `Nephi` bulaşması)
    ve tekili sözlükte ayrıca kayıtlı çoğul (`_tekili_kayitli_cogullar`).
    """
    return not _ingilizce_korunan(source, target) and source not in tekili_kayitli


def _on_eleme_anahtari(
    source: str, target: str, tekili_kayitli: frozenset[str] = frozenset()
) -> str:
    """Ucuz ön elemenin katlanmış metinde arayacağı dizgi — desenle AYNI parçalardan.

    Ön eleme yalnız hız içindir ve sonucu DEĞİŞTİRMEMELİ: desenin eşleştiği her
    metinde bu dizgi de geçmeli. Esnek kayıtta desen tekili arar, dizgi de tekil
    olmalı. Tam anahtarı ("tyrants") aramak esnekliği prompt tarafında sessizce
    etkisiz bırakıyordu; ölçüm (2026-09-23, sunucu kopyası): 838 bölümün 115'inde
    124 kayıt prompt'a girmesi gerekirken girmedi, denetim ise onları eşleşmiş
    sayıyordu (`Warriors` 39 bölüm, `Trials` 24, `Return Scrolls` <- "Return Scroll").
    """
    if _cogul_esnek_mi(source, target, tekili_kayitli):
        tekil = _cogul_tekil_parcalari(_term_parts(source))
        if tekil:
            return fold_term("".join(tekil))
    parts = _term_parts(source)
    kok = _ies_koku(parts[-1]) if parts else None
    if kok:
        # Desen `Memor(?:y|ies)` arıyor; dizgi ikisinde de geçen kök olmalı.
        return fold_term("".join(parts[:-1]) + kok)
    return fold_term(source)


def _terim_metinde(
    source: str,
    target: str,
    text: str,
    tekili_kayitli: frozenset[str] = frozenset(),
) -> bool:
    """Terim metinde geçiyor mu — İngilizce korunan adda KÜÇÜK HARFLİ eşleşme sayılmaz.

    ``tekili_kayitli``: tekili sözlükte AYRICA kayıtlı çoğul kayıtlar
    (`_tekili_kayitli_cogullar`). Onlarda çoğul esnekliği kapalıdır — tekil geçişin
    sahibi tekil kayıttır. Sözlüğü dolaşan her çağıran bu kümeyi geçirmeli; prompt
    süzgeci ile uyum denetimi ayrışırsa prompt'a giren bir terim denetimden kaçar
    ya da tersine denetim prompt'ta olmayan bir kuralı arar.

    Sebep ölçüldü: `_term_regex` `IGNORECASE` arıyor ve İngilizce korunan tek
    kelimelik adların çoğu sıradan İngilizce kelime (`Dark`, `Blue`, `Sun`,
    `Rain`, `Wind`). Gerçek bölümlerde `Dark` 113, `Blue` 53, `Sun` 5 kez
    SIRADAN kelime olarak eşleşiyordu; her eşleşme "bu ad AYNEN İngilizce
    kalacak" kuralını prompt'a sokuyor ve model sıradan bir sıfatı çevirmiyor.

    Kural YALNIZ İngilizce korunan kayıtlara uygulanır çünkü kaybın yönü
    asimetrik: Türkçe karşılığı olan bir kayıt küçük yazıma uygulanınca doğru
    çeviri çıkar (zararsız), İngilizce korunan kayıt uygulanınca sıradan kelime
    İngilizce kalır (görünür bozukluk).

    Kaynağı TÜMÜYLE küçük harfli kayıt (gerçek örnek: `tls123 -> tls123`, bir
    kullanıcı adı) kural DIŞIDIR — orada büyük harf beklemek kaydı hiç
    eşleşmez hâle getirirdi.

    Düz "büyük-küçük harf duyarlı arama" DEĞİL: "SUNNY!" gibi tümü büyük harfli
    bağırma yazımı da geçerli bir geçiştir, elenmemeli.
    """
    korunan = _ingilizce_korunan(source, target)
    # Çoğul esnekliği YALNIZ Türkçe karşılıklı kayıtlarda: risk sınıfı İngilizce
    # korunan kişi adlarıdır (`Nephis` -> `Nephi`) ve orada yanlış eşleşme sıradan
    # bir sözcüğü İngilizce bıraktırır — pahalı yön.
    desen = _term_regex(source, _cogul_esnek_mi(source, target, tekili_kayitli))
    if not (korunan and not source.islower()):
        return bool(desen.search(text))
    return any(not m.group(0).islower() for m in desen.finditer(text))


def _denetlenebilir_terimler(
    glossary: dict[str, str] | None,
    kosullar: dict[str, str] | None,
    tekili_kayitli: frozenset[str] = frozenset(),
):
    """İhlali ÖLÇÜLEBİLEN sözlük kayıtları (kaynak, karşılık) olarak akar.

    Ölçüt TEK yerde durur: denetim (`sozluk_ihlalleri`) ile onarımın hedefini
    seçen tespit (`sozluk_ihlali_paragraflari`) ayrışırsa, onarım denetimin
    görmediği bir "ihlali" düzeltmeye kalkar ve doğru çeviriyi bozar.
    """
    for source, target in (glossary or {}).items():
        if not source or not target:
            continue
        # KOŞULLU kayıt ölçülemez: karşılık YALNIZ o bağlamda geçerlidir ve
        # koşulun sağlanıp sağlanmadığı deterministik olarak bilinemez. Gerçek
        # vaka (shadow-slave): `Saint -> Aziz [KOŞUL: rütbe anlamında]` kayıtlı
        # iken terim gölge kölesinin ADI olarak geçip İngilizce kaldığında bu
        # DOĞRU çeviridir — koşulu yok sayan denetim sahte bir ⚠ üretir ve
        # otomatik onarım özel adı zorla Türkçeleştirirdi.
        # YALNIZ yasak karşılık taşıyan kayıt koşullu DEĞİLDİR: yasak bir bağlam
        # kuralı değil, her bağlamda geçerli bir "bunu yazma"dır (`_gercek_kosul`).
        if _gercek_kosul((kosullar or {}).get(source)):
            continue
        if _ingilizce_korunan(source, target):
            continue
        # İngilizce korunan bir adın alternatif yazımı (`Night` -> `Nightingale`):
        # karşılık da İngilizce bir ad, kaçan bir TÜRKÇE karşılık yok. Gerçek vaka
        # (shadow-slave 972-975): `House of Night -> Night Hanedanı` doğru
        # uygulanmışken çevirideki `Night` sahte ⚠ üretti; onarım da onu
        # `Nightingale Hanedanı`na çevirmeye kalkabilirdi.
        if _ingilizce_korunan(target, glossary.get(target) or ""):
            continue
        if _terim_metinde(source, target, target, tekili_kayitli):
            continue  # karşılık kaynağı içeriyor: ölçülemez, sahte ihlal üretme
        yield source, target


def sozluk_ihlali_paragraflari(
    glossary: dict[str, str] | None,
    tr_paras: list[str],
    en_paras: list[str],
    kosullar: dict[str, str] | None = None,
) -> dict[int, dict[str, str]]:
    """İhlalin HANGİ paragraflarda olduğunu bulur: {indeks: {kaynak: karşılık}}.

    Onarımın ön koşulu: hizalama tuttuğunda i. Türkçe paragraf i. İngilizce
    paragrafa karşılık gelir, yani bozuk paragraf TAM olarak bilinir ve bölümün
    tamamı değil yalnız o paragraflar yeniden çevrilir.
    """
    if not glossary or not tr_paras or not en_paras:
        return {}
    tekili = _tekili_kayitli_cogullar(glossary)  # paragraf başına değil, bir kez
    out: dict[int, dict[str, str]] = {}
    for i, (tr, en) in enumerate(zip(tr_paras, en_paras)):
        ihlal = sozluk_ihlalleri(glossary, en, tr, kosullar, tekili_kayitli=tekili)
        if ihlal:
            out[i] = ihlal
    return out


def sozluk_ihlalleri(
    glossary: dict[str, str] | None,
    kaynak: str | None,
    ceviri: str | None,
    kosullar: dict[str, str] | None = None,
    tekili_kayitli: frozenset[str] | None = None,
) -> dict[str, str]:
    """Türkçe karşılığı kayıtlı olduğu hâlde çeviride İNGİLİZCE kalmış terimler.

    Zincir yalnız ERİŞİLEBİLİRLİĞE bakarak iniyor (kota dolunca bir alt halka) ve
    kaliteyi hiçbir yerde ölçmüyordu. Ölçüm (2026-08-30, Shadow Slave'in
    önbellekteki 110 bölümü): sözlük ihlali oranı 3.6-flash'ta %0,7 ·
    3.5-flash'ta %0,3 · **flash-lite'ta %23,9**. 109. bölümde `Saint -> Aziz`
    kaynakta 12 kez geçti, 12'si de İngilizce kaldı. Lite'ın çevirisi sessizce
    kalıcı önbelleğe yazılıp bir daha kontrol edilmiyordu.

    Denetim deterministiktir ve API çağırmaz — çeviriden sonra bedavaya koşar.
    Ölçüt, prompt'a hangi terimlerin girdiğini belirleyen ölçütle AYNI
    (`_terim_metinde`); ayrışırlarsa prompt'a giren bir terim denetimden kaçardı.

    DÖRT sınıf denetim dışıdır:
      * `X -> X` (İngilizce korunan karakter adları) — İngilizce kalmak ZORUNDA
      * bu bölümün kaynağında hiç geçmeyen kayıtlar
      * karşılığının İÇİNDE kaynağı geçen kayıtlar (`Ore Empire -> Ore Empire
        Krallığı`) — doğru çeviri bile deseni tetikler, ölçülemez
      * KOŞULLU kayıtlar (`[KOŞUL: ...]`) — karşılık yalnız o bağlamda geçerli,
        koşulun sağlanıp sağlanmadığı deterministik olarak ölçülemez

    Tekili sözlükte ayrıca kayıtlı ÇOĞUL kayıt tekil geçişi saymaz
    (`_tekili_kayitli_cogullar`): koşula uyularak korunan tekil ad çoğul kaydın
    sahte ihlali olurdu. ``tekili_kayitli`` verilmezse sözlükten hesaplanır.

    Döner: kaçan terimlerin {kaynak: karşılık} eşlemesi (boş = uyumlu).
    """
    if not glossary or not kaynak or not ceviri:
        return {}
    if tekili_kayitli is None:
        tekili_kayitli = _tekili_kayitli_cogullar(glossary)
    ihlal: dict[str, str] = {}
    for source, target in _denetlenebilir_terimler(glossary, kosullar, tekili_kayitli):
        if not _terim_metinde(source, target, kaynak, tekili_kayitli):
            continue
        if _terim_metinde(source, target, ceviri, tekili_kayitli):
            ihlal[source] = target
    # YASAK KARŞILIK (2026-11-10, canlı vaka 1642: `Saint -> Aziz` koşullu kayıtken "Saint
    # Cassia" -> "Azize Cassie"). Yasak bağlamdan bağımsız bir "bunu yazma"dır: KOŞULLU kayıtta
    # da denetlenir. Yalnız koşul taşıyan kayıtlara bakılır (yasak koşul metnindedir).
    for source, kosul in (kosullar or {}).items():
        target = glossary.get(source)
        if not target or source in ihlal:
            continue
        yasaklar = _yasak_bicimleri(kosul)
        if yasaklar and _terim_metinde(source, target, kaynak, tekili_kayitli) and any(
                _yasak_gecer(y, target, ceviri) for y in yasaklar):
            ihlal[source] = target
    return ihlal


def _yasak_bicimleri(kosul: str | None) -> list[str]:
    """Koşuldaki `YASAK KARŞILIK: "A", "B"` parçasından yasak biçimler."""
    yasak = _kosul_parcalari(kosul)[1]
    return [y.strip() for y in re.findall(r'"([^"]+)"', yasak) if y.strip()]


@lru_cache(maxsize=1024)
def _yasak_deseni(yasak: str) -> re.Pattern:
    return re.compile(rf"(?<!\w){re.escape(yasak)}(\w*)", re.IGNORECASE)


def _yasak_gecer(yasak: str, target: str, ceviri: str) -> bool:
    """Yasak biçim çeviride geçiyor mu.

    Yasak, kayıtlı karşılığın EKLİ hâline benziyorsa (`Azize` = `Aziz` + yönelme eki "-e")
    çıplak geçiş belirsizdir: "kudretli Azize bakakaldı" doğru Türkçedir. O zaman yalnız
    kesin biçimler sayılır: ek almış (`Azizesi`, `Azize'nin`) ya da bir adın önünde unvan
    olarak (`Azize Cassie`)."""
    belirsiz = yasak.lower().startswith(target.lower()) and yasak.lower() != target.lower()
    for m in _yasak_deseni(yasak).finditer(ceviri):
        if not belirsiz or m.group(1):
            return True
        sonra = ceviri[m.end():]
        if sonra[:1] in "'’" or re.match(r"\s+[A-ZÇĞİÖŞÜ]", sonra):
            return True
    return False


# ---------------------------------------------------------------------------
# KARŞILIK SAPMASI (2026-10-16, kör nokta taraması, plan Faz A2)
# ---------------------------------------------------------------------------
# `sozluk_ihlalleri` yalnız İngilizce KALAN terimi görür. Model terimi çevirip
# kayıttan FARKLI bir Türkçe karşılık yazdığında hiçbir denetim bunu görmüyordu.
# Ölçüm (SS sunucu kopyası, 991 hizalı bölüm): kayıt "Oyuk Dağı" iken 64 paragrafın
# 64'ünde başka karşılık; `Weaver's Mask` 50/50; İngilizce korunması kullanıcı
# kararı olan `Stone Saint` 79 bölümde Türkçeleşmiş. Bunları yalnız sonradan defter
# görüyordu ve o da öneri olarak.
#
# Kalibrasyonla elenen üç sahte sınıf (aynı ölçümde ham 2648 paragraf -> 630):
#   * Tek sözcüklü kaydın SIRADAN kullanımı (`lost`, cümle başı `Night`): tek
#     sözcük ancak cümle ORTASINDA büyük harfle geçince ad sayılır.
#   * Fiil kullanımı (`had Awakened`, `when I Ascended`): Türkçede doğal olarak fiil
#     olur; önündeki yardımcı/zamir sözcüğü bunu ayırır (`_FIIL_ONCESI`).
#   * Daha UZUN bir kaydın içinde geçiş (`Battle Master` içindeki `Master`, `Soul
#     Reaper` içindeki `Reaper`): sahibi uzun kayıttır.
# İngilizce korunan TEK sözcüklü adlar (kişi adları) denetim dışıdır: adın yerine
# zamir kullanmak meşru bir çeviri tercihidir (ölçümde `Sunny` dağınık 19 bölüm).
# Koşullu kayıtlar `_denetlenebilir_terimler` ile aynı gerekçeyle dışarıdadır.
_FIIL_ONCESI = frozenset("""
had have has having been being be to will would could should might must can did do
does i you he she we they it who that when once after before just finally never
already not
""".split())


@lru_cache(maxsize=16384)
def _kayit_deseni(source: str) -> re.Pattern:
    # Önbellek ŞART: denetim onarım kabulünde de koşuyor (paragraf x kayıt); `re`'nin
    # kendi 512'lik önbelleği ~1100 kayıtlı sözlükte sürekli boşalıyordu.
    kok = _ies_koku(source)
    govde = re.escape(kok) + "(?:y|ies)" if kok else re.escape(source)
    return re.compile(rf"(?<!\w){govde}(?!\w)", re.IGNORECASE)


@lru_cache(maxsize=8)
def _kapsayan_tablosu(kaynaklar: tuple[str, ...]) -> dict[str, tuple[re.Pattern, ...]]:
    sozcuk_dizini: dict[str, list[str]] = {}
    for o in kaynaklar:
        for w in set(o.lower().split()):
            sozcuk_dizini.setdefault(w, []).append(o)
    out: dict[str, tuple[re.Pattern, ...]] = {}
    for s in kaynaklar:
        ilk = s.lower().split()[0] if s.split() else ""
        sd = _kayit_deseni(s)
        uzun = [o for o in sozcuk_dizini.get(ilk, ()) if len(o) > len(s) and sd.search(o)]
        if uzun:
            out[s] = tuple(_kayit_deseni(o) for o in uzun)
    return out


def _kapsayan_kayitlar(glossary: dict[str, str]) -> dict[str, tuple[re.Pattern, ...]]:
    """{kaynak: [kaynağı İÇEREN daha uzun kayıtların desenleri]} — sözlük başına bir kez."""
    return _kapsayan_tablosu(tuple(sorted(s for s in glossary if s)))


def _ad_olarak_geciyor(source: str, en: str, kapsayanlar, en_kucuk: str | None = None) -> bool:
    """Kayıt bu İngilizce paragrafta AD/TERİM olarak geçiyor mu (karşılık sapması ölçütü)."""
    # Ön süzgeç desenle aynı kökü arar: "memory" dizgisi "memories"te geçmez.
    anahtar = (_ies_koku(source) or source).lower()
    if anahtar not in (en_kucuk if en_kucuk is not None else en.lower()):
        return False  # ucuz ön süzgeç: regex'e yalnız aday kalan kayıt girer
    ortu = [m.span() for d in (kapsayanlar or ()) for m in d.finditer(en)]
    cok_sozcuk = len(source.split()) > 1
    for m in _kayit_deseni(source).finditer(en):
        if any(a <= m.start() and m.end() <= b for a, b in ortu):
            continue
        if cok_sozcuk:
            return True
        if not m.group(0)[:1].isupper():
            continue
        once = en[: m.start()].rstrip(" \"'“‘(*[")
        if not once or once[-1] in ".!?:…":
            continue  # cümle başı: büyük harf ad kanıtı değil
        onceki = re.findall(r"[A-Za-z]+", once[-20:])
        if onceki and onceki[-1].lower() in _FIIL_ONCESI:
            continue
        return True
    return False


def karsilik_sapmalari(
    glossary: dict[str, str] | None,
    kaynak: str | None,
    ceviri: str | None,
    kosullar: dict[str, str] | None = None,
    tekili_kayitli: frozenset[str] | None = None,
    kapsayan: dict[str, list[re.Pattern]] | None = None,
    adaylar: tuple[list, list] | None = None,
) -> dict[str, str]:
    """Kaynakta AD olarak geçen kayıt, çeviride ne kayıtlı karşılığıyla ne İngilizce var.

    Paragraf düzeyinde anlamlıdır (bölüm düzeyinde aynı terimin başka paragraftaki
    doğru geçişi sapmayı maskeler). İngilizce kalmış terim BURADA sayılmaz — o
    `sozluk_ihlalleri`nin sınıfı; iki bayrak aynı geçişi iki kez saymaz.
    ``adaylar``: `_sapma_adaylari` çıktısı; paragraf döngüsünde bir kez hesaplanır.
    Döner {kaynak: karşılık}; boş = uyumlu.
    """
    from . import turkce_eslesme

    if not glossary or not kaynak or not ceviri:
        return {}
    if tekili_kayitli is None:
        tekili_kayitli = _tekili_kayitli_cogullar(glossary)
    if kapsayan is None:
        kapsayan = _kapsayan_kayitlar(glossary)
    terimler, korunanlar = adaylar or _sapma_adaylari(glossary, kosullar, tekili_kayitli)
    sapma: dict[str, str] = {}
    en_kucuk = kaynak.lower()
    for source, target in terimler:
        if not _ad_olarak_geciyor(source, kaynak, kapsayan.get(source), en_kucuk):
            continue
        if _terim_metinde(source, target, ceviri, tekili_kayitli):
            continue  # İngilizce kalmış: sozluk_ihlalleri'nin işi
        if not turkce_eslesme.karsilik_gecer(target, ceviri):
            sapma[source] = target
    for source, target in korunanlar:
        if not _ad_olarak_geciyor(source, kaynak, kapsayan.get(source), en_kucuk):
            continue
        if not turkce_eslesme.karsilik_gecer(target, ceviri):
            sapma[source] = target
    return sapma


def _sapma_adaylari(glossary, kosullar, tekili_kayitli) -> tuple[list, list]:
    """(Türkçe karşılıklı denetlenebilir kayıtlar, İngilizce KORUNAN çok sözcüklü adlar)."""
    terimler = list(_denetlenebilir_terimler(glossary, kosullar, tekili_kayitli))
    # İngilizce KORUNAN çok sözcüklü ad Türkçeleşmiş mi (Stone Saint vakası).
    korunanlar = [(s, t) for s, t in glossary.items()
                  if s and len(s.split()) >= 2 and not s.islower()
                  and _ingilizce_korunan(s, t or "")
                  and not _gercek_kosul((kosullar or {}).get(s))]
    return terimler, korunanlar


def karsilik_sapmasi_paragraflari(
    glossary: dict[str, str] | None,
    tr_paras: list[str],
    en_paras: list[str],
    kosullar: dict[str, str] | None = None,
) -> dict[int, dict[str, str]]:
    """{paragraf: {kaynak: karşılık}} — hizalı çeviride karşılık sapması olan paragraflar."""
    if not glossary or not tr_paras or not en_paras or len(tr_paras) != len(en_paras):
        return {}
    tekili = _tekili_kayitli_cogullar(glossary)
    kapsayan = _kapsayan_kayitlar(glossary)
    adaylar = _sapma_adaylari(glossary, kosullar, tekili)
    out: dict[int, dict[str, str]] = {}
    for i, (tr, en) in enumerate(zip(tr_paras, en_paras)):
        s = karsilik_sapmalari(glossary, en, tr, kosullar, tekili, kapsayan, adaylar)
        if s:
            out[i] = s
    return out


def _sayiyi_onar(
    client_factory, models, tr_paras, en_paras, sayisiz: dict[int, list[str]],
    glossary, used_models, new_names, new_terms, kosullar,
) -> None:
    """Sayı/ölçek uyumsuz paragrafları TEK turda yeniden çevir; `_sapmayi_onar` ile aynı
    kabul ilkesi (MQM-APE): uyumsuzluk azalmış, yeni sözlük ihlali / kalıntı / karşılık
    sapması gelmemiş, paragraf belirgin kısalmamış olmalı."""
    from . import sayi_denetimi

    deneme = list(tr_paras)
    if not _paragraflari_yeniden_cevir(client_factory, models, deneme, en_paras, sorted(sayisiz),
                                       glossary, used_models, new_names, new_terms, kosullar):
        return
    ihlal = sozluk_ihlali_paragraflari(glossary, deneme, en_paras, kosullar)
    kalinti = ingilizce_kalinti(deneme, en_paras, glossary)
    sapma_once = karsilik_sapmasi_paragraflari(glossary, tr_paras, en_paras, kosullar)
    sapma_sonra = karsilik_sapmasi_paragraflari(glossary, deneme, en_paras, kosullar)
    for i, eski in sayisiz.items():
        yeni = sayi_denetimi.uyumsuzluk(en_paras[i], deneme[i])
        if (len(yeni) < len(eski) and i not in ihlal and i not in kalinti
                and len(sapma_sonra.get(i, {})) <= len(sapma_once.get(i, {}))
                and len(deneme[i]) >= KARSILIK_ONARIM_MIN_UZUNLUK * len(tr_paras[i])):
            tr_paras[i] = deneme[i]


def _sayi_kunyesi(tr_paras, en_paras) -> dict[str, list[str]]:
    """Künye alanı; JSON anahtarı metin olsun diye paragraf no str (1'den başlar, künye dili)."""
    from . import sayi_denetimi
    return {str(i + 1): e for i, e in sayi_denetimi.paragraf_uyumsuzluklari(tr_paras, en_paras).items()}


def _bolum_sapmasi(glossary, tr_paras, en_paras, kosullar) -> dict[str, str]:
    """Paragraf sapmalarının bölüm düzeyi birleşimi (künye alanı)."""
    out: dict[str, str] = {}
    for s in karsilik_sapmasi_paragraflari(glossary, tr_paras, en_paras, kosullar).values():
        out.update(s)
    return out


def _sapmayi_onar(
    client_factory, models, tr_paras: list[str], en_paras: list[str], sapmali: dict[int, dict],
    glossary, used_models, new_names, new_terms, kosullar,
) -> dict[int, dict[str, str]]:
    """Sapmalı paragrafları TEK turda yeniden çevir; yeni hâli YALNIZ doğrulanırsa kabul et.

    MQM-APE ilkesi (Lu ve ark., 2025): bir hata ancak düzeltilmiş hâl gerçekten daha
    iyiyse düzeltilir. Ölçüt: o paragrafın sapması azalmış, yeni sözlük ihlali ya da
    İngilizce kalıntı gelmemiş ve paragraf belirgin kısalmamış. Aksi hâlde özgün
    paragraf kalır (sapma künyede görünür). Onarım sözlüğe yazmaz. Döner: kalan sapma."""
    deneme = list(tr_paras)
    if not _paragraflari_yeniden_cevir(client_factory, models, deneme, en_paras, sorted(sapmali),
                                       glossary, used_models, new_names, new_terms, kosullar):
        return sapmali
    ihlal = sozluk_ihlali_paragraflari(glossary, deneme, en_paras, kosullar)
    kalinti = ingilizce_kalinti(deneme, en_paras, glossary)
    yeni_sapma = karsilik_sapmasi_paragraflari(glossary, deneme, en_paras, kosullar)
    kalan: dict[int, dict[str, str]] = {}
    for i, eski in sapmali.items():
        yeni = yeni_sapma.get(i, {})
        if (len(yeni) < len(eski) and i not in ihlal and i not in kalinti
                and len(deneme[i]) >= KARSILIK_ONARIM_MIN_UZUNLUK * len(tr_paras[i])):
            tr_paras[i] = deneme[i]
            if yeni:
                kalan[i] = yeni
        else:
            kalan[i] = eski
    return kalan


# Onarılan paragraf özgününün en az bu oranı kadar uzun olmalı: tek terimi düzeltirken
# paragrafı özetleyen bir onarım (aynı model, aynı dikkat kayması) kabul edilmez.
KARSILIK_ONARIM_MIN_UZUNLUK = 0.85


# Türkçe'de KARŞILIĞI OLMAYAN İngilizce işlev sözcükleri. Çeviride birinin geçmesi
# o cümlenin (ya da bir parçasının) çevrilmeden kaldığının güçlü işaretidir.
# Liste bilerek DAR: Türkçe'de de var olan yazımlar ELENMİŞTİR. Ölçüm (2026-09-05,
# 21.411 gerçek paragraf) `not` ("not etmişti") ve `has` ("kendine has") yüzünden
# 126 sahte vaka üretmişti; `of` de Türkçe ünlem "Of!" ile çakıştığı için yok.
# Listeyi genişletirken ölçüt: sözcüğün Türkçe bir yazımı VAR MI — varsa girmez.
ISLEV_SOZCUKLERI = frozenset("""
the and but that with was were would could should they them their your from have
had been than then there what when which who will about into over just only even
still down this these those some more most much many very such how why where
while before after again once here never always said asked replied because though
although himself herself itself themselves yourself something nothing anything
everything someone everyone another being having going upon without within through
around against between among behind toward towards already almost enough perhaps
however therefore instead rather quite really actually simply finally suddenly
slowly quickly seemed looked thought knew felt make take took come came went know
think
""".split())

# İngilizce SAYI sözcükleri. AYRI bir sınıf, çünkü `ISLEV_SOZCUKLERI`'nin kuralı
# ("Türkçe yazımı olan sözcük girmez") bunları dışarıda bırakıyordu: `ten` Türkçede
# cilt demek. Oysa sızıntı gerçek ve PAHALI — yanlış kalan bir sayı cümlenin
# anlamını değiştirir (gerçek vaka, shadow-slave #201: `ten times` -> `ten kat`,
# model ölçü sözcüğünü çevirmiş, sayıyı bırakmış).
#
# Ölçüm (21.411 paragraf) bu sınıfın güvenle ayrılabileceğini gösterdi: sayı
# sözcüklerinin 112 geçişinin TAMAMI özel ad parçasıydı (`Solitary Nine`,
# `Ninth Heaven`, `Thousand Transformations`, `Hundred Flowers Pavilion`) ve hepsi
# BÜYÜK harfliydi; tek gerçek sızıntı küçük harfliydi.
SAYI_SOZCUKLERI = frozenset("""
one two three four five six seven eight nine ten eleven twelve thirteen fourteen
fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty
seventy eighty ninety hundred thousand million billion first second third fourth
fifth sixth seventh eighth ninth tenth dozen twice
""".split())

# Blok ölçütü: bu kadar aday token'dan azına BAKILMAZ. Ölçüm, kısa replikte
# (``"Sunny! Sunny! Uyan!"`` ~ ``"Sunny! Sunny! Wake up!"``) oranın DOĞRU çeviride
# bile 0,5-0,67'ye çıktığını gösterdi: özel ad + ünlem paragrafın tamamı oluyor.
KALINTI_MIN_TOKEN = 5
# Ölçülen dağılımda 0,7 ile 1,0 arasında HİÇ paragraf yok — eşik o boşluğa konur.
KALINTI_ORAN = 0.9

# ---------------------------------------------------------------------------
# KISALMA (ÖZETLEME) DENETİMİ — üçüncü kalite ölçütü (2026-09-28)
# ---------------------------------------------------------------------------
# Arıza: model çevirmek yerine ÖZETLİYOR — paragrafları birleştirip ayrıntıyı
# atıyor. Gerçek vaka: shadow-slave #787 (kullanıcı bildirimi, "çevirmek yerine
# özet atıyor").
#
# Bu arızayı MEVCUT denetimlerin HİÇBİRİ göremiyordu ve sebebi yapısal:
#   * `_split_by_markers`  yalnız YAPIYI doğrular (işaretler tam ve sıralı mı)
#   * `sozluk_ihlalleri`   yalnız KAYITLI terimlere bakar
#   * `ingilizce_kalinti`  yalnız İngilizce KALINTI arar
# Üçü de "metnin yarısı gitti mi" diye SORMUYOR. CLAUDE.md uzunluk oranını
# "birincil kalite ölçütü" ilan etmişti ama ölçüm yalnız çevrimdışı kıyas
# betiklerinde vardı — ÜRETİM yolunda hiç hesaplanmıyordu.
#
# Daha kötüsü: arıza KENDİ denetimini de kapatıyor. Model özetleyince işaretçiler
# tutmaz -> `aligned = False` -> `translate_chapter` içindeki İKİ onarım dalı da
# (`if aligned:`) tümden atlanır. Yani en bozuk bölüm, hiç denetlenmeyen bölümdür.
# Üstüne `source` NULL yazılır ve İngilizce kaynak saklanmadığı için hasar
# SONRADAN ölçülemez hâle gelir.
#
# Bu yüzden ölçüt HİZALAMADAN BAĞIMSIZ seçildi: düz karakter sayısı. Tam da
# hizalamanın öldüğü yerde çalışması gereken tek denetim bu.
#
# EŞİK NEREDEN GELİYOR: ölçülmüş model medyanları arasında GENİŞ bir boşluk var.
# Özetleyen `gemini-3-flash-preview` 0,436'da kaldı; ölçülen en kötü MEŞRU model
# (mistral-medium) 0,914, üretim medyanları 0,932-0,985 arası. 0,70 o boşluğun
# ortasına oturur.
#
# DÜRÜSTLÜK NOTU: bu sayı model MEDYANLARINDAN türetildi, bölüm bazlı bir
# dağılımdan DEĞİL — tek tek bölümler medyandan daha oynaktır (Türkçe bazı
# pasajlarda İngilizceden derli toplu çıkar). Eşik bilerek DÜŞÜK tutuldu: yanlış
# pozitif bir onarım turu PARA harcar (ücretli model seçiliyken), yanlış negatif
# ise yalnız bir fırsat kaçırır. `KALINTI_ORAN` eşiği gerçek bir dağılım
# boşluğuna oturtulmuştu; bunu da önbellek gerçek veriyle doldukça aynı yöntemle
# kalibre et.
KISALMA_ORANI = 0.70

_KALINTI_TOK = re.compile(r"[A-Za-z\u00c0-\u024f'\u2019]+")
# Cümle sonu sayılan işaretler: bunlardan sonra gelen BÜYÜK harf özel ad DEĞİLDİR.
_CUMLE_SONU = ".!?:;\u2026\"\u201c\u201d'\u2018\u2019(-[\u2014\u2013"


def _kalinti_normal(metin: str) -> str:
    return unicodedata.normalize("NFKC", metin or "").replace("\u2019", "'")


def _cumle_basinda(metin: str, konum: int) -> bool:
    """`konum`daki sözcük bir cümlenin BAŞINDA mı?

    Ayrım load-bearing: cümle başındaki büyük harf özel ad göstermez. Bu ayrım
    olmadan ``Was Neph...`` vakasındaki ``Was`` "özel ad" sayılıp elenirdi.
    """
    onc = metin[:konum].rstrip()
    return not onc or onc[-1] in _CUMLE_SONU


def _ozel_adlar(kaynak: str) -> set[str]:
    """Kaynakta CÜMLE BAŞI DIŞINDA büyük harfle geçen token'lar = özel ad."""
    kaynak = _kalinti_normal(kaynak)
    out: set[str] = set()
    for m in _KALINTI_TOK.finditer(kaynak):
        w = m.group(0)
        if w[:1].isupper() and not _cumle_basinda(kaynak, m.start()):
            out.add(w.lower())
    return out


def _sozluk_kapsami(ceviri: str, glossary: dict[str, str] | None) -> list[tuple[int, int]]:
    """Çeviride sözlük kaydıyla örtüşen aralıklar (İÇİNDEKİ işlev sözcüğü sızıntı değil).

    Gerçek vaka: ``Auro of the Nine`` sözlükte İngilizce korunuyor; içindeki
    ``the`` iki bölümde sahte sızıntı üretiyordu. YALNIZ işlev sözcüğü İÇEREN
    kayıtlar taranır — 300 kayıtlık bir sözlükte hepsini her paragrafta regex'e
    sokmak boşuna maliyet olurdu.
    """
    if not glossary:
        return []
    araliklar: list[tuple[int, int]] = []
    for kaynak in glossary:
        parcalar = _KALINTI_TOK.findall(kaynak or "")
        if not any(p.lower() in ISLEV_SOZCUKLERI for p in parcalar):
            continue
        for m in _term_regex(kaynak).finditer(ceviri):
            araliklar.append((m.start(), m.end()))
    return araliklar


def _blok_kalintisi(ceviri: str, kaynak: str) -> bool:
    """Paragrafın TAMAMI (ya da neredeyse tamamı) İngilizce mi?"""
    ozel = _ozel_adlar(kaynak)
    kaynak_kume = {w.lower() for w in _KALINTI_TOK.findall(_kalinti_normal(kaynak))}
    aday = [
        w.lower()
        for w in _KALINTI_TOK.findall(_kalinti_normal(ceviri))
        if w.lower() not in ozel
    ]
    if len(aday) < KALINTI_MIN_TOKEN:
        return False
    return sum(1 for w in aday if w in kaynak_kume) / len(aday) >= KALINTI_ORAN


def _sozcuk_kalintisi(
    ceviri: str, kaynak: str, glossary: dict[str, str] | None
) -> bool:
    """Paragrafın İÇİNDE tek tük İngilizce işlev sözcüğü kalmış mı?

    Blok ölçütü bunu göremez: ``...But sadece birkaç dakika sonra`` çevrilmiştir,
    yalnız baştaki bağlaç düşmemiştir — oran 13'te 1'dir.
    """
    ceviri_n = _kalinti_normal(ceviri)
    kaynak_kume = {w.lower() for w in _KALINTI_TOK.findall(_kalinti_normal(kaynak))}
    sozluk_anahtarlari = {(k or "").lower() for k in (glossary or {})}
    kapsam = _sozluk_kapsami(ceviri_n, glossary)
    eslesmeler = list(_KALINTI_TOK.finditer(ceviri_n))
    for sira, m in enumerate(eslesmeler):
        w = m.group(0)
        lw = w.lower()
        sayi = lw in SAYI_SOZCUKLERI
        if not sayi and lw not in ISLEV_SOZCUKLERI:
            continue
        # Kaynakta GEÇMİYORSA Türkçe bir sözcüktür, sızıntı değil.
        if lw not in kaynak_kume:
            continue
        # Sözlükte İngilizce korunan bir adın KENDİSİ (ör. `Song` adlı karakter).
        if lw in sozluk_anahtarlari:
            continue
        # Çok kelimeli bir sözlük kaydının İÇİNDE (`Auro of the Nine` -> `the`).
        if any(a <= m.start() and m.end() <= b for a, b in kapsam):
            continue
        # Çeviride BÜYÜK harfli ve cümle başında değilse özel adın parçasıdır
        # (`Glorious Will` -> `Will`). Cümle başındaki büyük harf ayırt etmez.
        if w[:1].isupper() and not _cumle_basinda(ceviri_n, m.start()):
            continue
        # SAYI sınıfına ÖZEL guard: sonraki sözcük büyük harfliyse ad başlangıcıdır
        # (`Nine Dragons Emperor`, `Ninth Heaven`). Cümle başındaki büyük harf
        # ayırt etmediği için yukarıdaki guard bu deseni göremiyor.
        #
        # İŞLEV sözcüklerine UYGULANAMAZ: gerçek vaka `Was Neph...` tam olarak bu
        # desendedir (sonraki sözcük büyük harfli bir kişi adı) ve aynı guard onu
        # sessizce elerdi. İki sınıfın guard'ları bilerek AYRIDIR.
        if sayi:
            sonraki = eslesmeler[sira + 1].group(0) if sira + 1 < len(eslesmeler) else ""
            if sonraki[:1].isupper():
                continue
        return True
    return False


def uzunluk_orani(ceviri: str, kaynak: str) -> float | None:
    """Türkçe çıktı / İngilizce kaynak KARAKTER oranı. Kaynak boşsa None.

    Projenin birincil kalite ölçütü. Hizalamaya İHTİYAÇ DUYMAZ — ölçüt düz
    karakter sayısıdır — ve bu bilerek böyle: özetleme hizalamayı öldürür, yani
    hizalama isteyen bir denetim tam da gerekli olduğu anda susardı.

    Neden karakter, kelime değil: Türkçe sondan eklemeli, aynı içeriği daha AZ
    kelimeyle ama benzer karakterle yazar. Kelime oranı bu yüzden meşru
    çevirilerde de düşük çıkar ve sahte alarm üretirdi.

    Oranın KENDİSİ döner, "kısa mı" kararı DEĞİL. Aynı ders `kullanim.py`de
    ödendi (token saklanır, maliyet değil): eşik ileride kalibre edilirse
    kaydedilmiş bir KARAR sessizce yanlışa dönerdi, kaydedilmiş bir ÖLÇÜM
    dönmez.
    """
    kaynak = (kaynak or "").strip()
    if not kaynak:
        return None
    return len((ceviri or "").strip()) / len(kaynak)


def kisalmis_mi(oran: float | None) -> bool:
    """Oran özetleme eşiğinin altında mı? None (ölçülemedi) kısalma SAYILMAZ.

    Karar TEK yerde durur: bayrağı üreten yol, onarımı tetikleyen yol ve okuyucu
    aynı ölçütü kullanmalı. Bu projede aynı kuralın iki yerde yaşaması defalarca
    sessiz ayrışmayla bitti (künye alanları, motor adı, sözlük ölçütü).
    """
    return oran is not None and oran < KISALMA_ORANI


def ingilizce_kalinti(
    tr_paras: list[str],
    en_paras: list[str],
    glossary: dict[str, str] | None = None,
) -> dict[int, str]:
    """Çevrilmeden İNGİLİZCE kalmış paragrafları bulur (indeks -> çeviri metni).

    Ölçülen arıza (2026-09-05, shadow-slave): hizalama TUTTUĞU hâlde tek tek
    paragraflar İngilizce dönüyordu ve boru hattında bunu gören hiçbir denetim
    yoktu. `_split_by_markers` yalnız YAPIYI doğruluyor (işaretler tam mı),
    `sozluk_ihlalleri` yalnız KAYITLI terimlere bakıyor — ikisi de "bu paragraf
    Türkçe mi" sorusunu sormuyordu. Sonuç kalıcı önbelleğe yazıldığı ve önbellek
    isabeti bir daha çeviri tetiklemediği için kullanıcı o paragrafı SONSUZA DEK
    İngilizce görüyordu.

    Denetim deterministiktir ve API çağırmaz — `sozluk_ihlalleri` gibi bedavaya
    koşar. İKİ ölçüt birleşir, çünkü arıza iki biçimde geliyor:
      * BLOK: paragrafın tamamı kaynakla aynı (``"But to me, it's a paradise."``)
      * SÖZCÜK: paragraf çevrilmiş ama cümle başındaki bağlaç/yardımcı fiil
        düşmemiş (``...But sadece birkaç dakika sonra``, ``Was Neph...``) ya da
        iki özel ad arasındaki bağlaç kalmış (``Sunny and Nephis``)

    Hizalama tutmayan bölümlerde ölçüt UYGULANAMAZ (hangi Türkçe paragrafın hangi
    İngilizce paragrafa karşılık geldiği bilinmiyor) ve boş döner.

    Kalibrasyon: 21.411 gerçek paragrafta 6 gerçek vaka, 0 yanlış pozitif.
    """
    if not tr_paras or len(tr_paras) != len(en_paras):
        return {}
    out: dict[int, str] = {}
    for i, (tr, en) in enumerate(zip(tr_paras, en_paras)):
        if not (tr or "").strip() or not (en or "").strip():
            continue
        if _blok_kalintisi(tr, en) or _sozcuk_kalintisi(tr, en, glossary):
            out[i] = tr
    return out


def _kalintiyi_onar(
    client_factory,
    models: tuple[str, ...],
    tr_paras: list[str],
    en_paras: list[str],
    kalinti: dict[int, str],
    glossary: dict[str, str],
    used_models: dict[str, None],
    new_names: set[str],
    new_terms: dict[str, str],
    kosullar: dict[str, str] | None = None,
) -> dict[int, str]:
    """Sızan paragrafları TEK turda yeniden çevirir; KALAN sızıntıyı döner.

    `tr_paras` YERİNDE güncellenir. Onarım yalnız sızan paragrafları gönderir:
    hizalama tuttuğu için hangilerinin çevrilmediği tam olarak bilinir ve tipik
    vaka 60 paragraflık bölümde 1 paragraftır — bölümün tamamını yeniden
    çevirmek her sızıntıyı tam bölüm maliyetine (ücretli model seçiliyken PARAYA)
    çıkarırdı.

    TEK tur bilinçlidir. Sızıntı modelin dikkat kaymasıdır ve kısa, odaklı bir
    istek onu çoğunlukla düzeltir; düzeltmiyorsa döngü kurmak maliyeti katlar.
    Onarılamayan sızıntı bayrak olarak yukarı taşınır ve okuyucuda görünür.
    """
    if not _paragraflari_yeniden_cevir(
        client_factory, models, tr_paras, en_paras, sorted(kalinti),
        glossary, used_models, new_names, new_terms, kosullar,
    ):
        return kalinti
    return ingilizce_kalinti(tr_paras, en_paras, glossary)


# ---------------------------------------------------------------------------
# ALFABE DENETİMİ — dördüncü kalite ölçütü (2026-10-23)
# ---------------------------------------------------------------------------
# Arıza: model doğru SÖZCÜĞÜ üretiyor ama YANLIŞ ALFABEDE. Cümlenin kalanı
# kusursuz Türkçe, içinde tek sözcük başka bir yazı sistemine kayıyor. Canlı
# önbellekte ve `ceviri_arsivi`nde ölçülen gerçek vakalar:
#     ss#1110  Saniyeninสี่'te biri        สี่ = Tayca "dört"
#     ss#1107  tespit할 hiçbir yöntemi     Korece fiil eki
#     ss#1116  dehşet கலந்த bir hayranlık  கலந்த = Tamilce "karışık"
#     ss#1093  "İyilik пе... lanet olsun"  Kiril
#     ss#957   o lanet bücür едва          Rusça "ancak"
# Sıklık 14/1384 bölüm (%1). Kaynakta o karakterler YOK: sızıntı modelden
# geliyor, kaynaktan değil.
#
# Bu arızayı MEVCUT denetimlerin HİÇBİRİ göremiyordu, sebebi yapısal:
#   * `ingilizce_kalinti` tokeni `_KALINTI_TOK`, yani YALNIZ Latin harf sınıfı —
#     Tayca/Korece/Tamilce bir sözcük token olarak bile EŞLEŞMİYOR.
#   * `sozluk_ihlalleri`  yalnız KAYITLI terimlere bakıyor.
#   * `uzunluk_orani`     düz karakter sayımı; tek sözcük oranı oynatmıyor.
#
# Ek aşamalar (cilalama/kalite) açıkken paragraf başka bir gerekçeyle modele
# ikinci kez gidiyor ve sözcük çoğu zaman ŞANS ESERİ düzeliyor — arşivdeki #1107
# ve #1110 taslakları tam olarak bunu gösteriyor (sızıntılı taslak değiştirilmiş,
# canlı sürüm temiz). Hepsi kapalıyken ikinci tur YOK: ilk taslak kalıcı
# önbelleğe yazılıyor ve önbellek isabeti bir daha çeviri tetiklemediği için
# kullanıcı o sözcüğü SONSUZA DEK yabancı alfabede görüyor. Denetim bu yüzden
# `ingilizce_kalinti` ile aynı yerde, aşama düğmelerinden BAĞIMSIZ koşar.
#
# Türkçe çeviride beklenen harfler Latin bloklarındadır: ASCII, Latin-1,
# Latin Ext-A/B (Türkçe ş ğ ı İ ö ü ç ile Avrupa dillerinin aksanlıları) ve
# Latin Extended Additional (Vietnamca özel adlar: Nguyễn). Dışındaki her harf
# yabancı bir yazı sistemidir. Noktalama, sayı ve birleşen aksan işaretleri
# `str.isalpha()` elemesinden geçmez, yani ölçüt yalnız HARFE bakar.
_LATIN_HARF = re.compile(r"[A-Za-zÀ-ɏḀ-ỿ]")
_ALFABE_TOK = re.compile(r"\S+")


def _yabanci_harfler(metin: str) -> set[str]:
    """Metindeki Latin DIŞI harfler."""
    return {ch for ch in metin if ch.isalpha() and not _LATIN_HARF.match(ch)}


def alfabe_kalintisi(
    tr_paras: list[str],
    en_paras: list[str],
) -> dict[int, str]:
    """Yabancı alfabeye kayan sözcükleri bulur (indeks -> sızan sözcükler).

    Deterministiktir ve API çağırmaz — `ingilizce_kalinti` gibi bedavaya koşar.
    `glossary` almaz: sözlük karşılıkları Türkçe/Latin yazılır, yabancı bir yazı
    sistemini meşrulaştıran bir kayıt yok.

    KAYNAKTA da geçen harf sızıntı SAYILMAZ: kaynak o yazı sistemini zaten
    taşıyorsa model onu sadakatle aktarmıştır. Gerçek vaka
    `reincarnation-of-the-strongest-sword-god`: İngilizce metnin kendisi
    Çinceden fan çevirisi ve 12 bölümünün kaynağında `叮`, `卜` gibi ses
    efektleri var (hiçbiri çeviriye sızmamıştı). Onarım turu orada işe yaramaz —
    model aynı karakteri yine getirir — ve her bölümde bir istek daha PARA
    harcardı.

    Hizalama tutmadıysa UYGULANAMAZ: hangi Türkçe paragrafın hangi İngilizce
    paragrafa karşılık geldiği bilinmiyor, "kaynakta da var mı" sorulamaz.
    """
    out: dict[int, str] = {}
    if len(tr_paras) != len(en_paras):
        return out
    for i, (tr, en) in enumerate(zip(tr_paras, en_paras)):
        if not (tr or "").strip() or not (en or "").strip():
            continue
        kaynakta = _yabanci_harfler(en)
        sizan = [t for t in _ALFABE_TOK.findall(tr) if _yabanci_harfler(t) - kaynakta]
        if sizan:
            out[i] = " ".join(sizan)
    return out


def _alfabeyi_onar(
    client_factory,
    models: tuple[str, ...],
    tr_paras: list[str],
    en_paras: list[str],
    kalinti: dict[int, str],
    glossary: dict[str, str],
    used_models: dict[str, None],
    new_names: set[str],
    new_terms: dict[str, str],
    kosullar: dict[str, str] | None = None,
) -> dict[int, str]:
    """Yabancı alfabeye kayan paragrafları TEK turda yeniden çevirir; KALANI döner.

    `tr_paras` YERİNDE güncellenir. Desen `_kalintiyi_onar` ile birebir aynı ve
    gerekçesi de aynı: tipik vaka 60 paragraflık bölümde 1 paragraf, bölümün
    tamamını yeniden çevirmek her sızıntıyı tam bölüm maliyetine çıkarırdı.
    TEK tur bilinçlidir — sızıntı modelin dikkat kaymasıdır, kısa ve odaklı bir
    istek onu çoğunlukla düzeltir; düzeltmiyorsa döngü kurmak maliyeti katlar.
    Onarılamayan sızıntı bayrak olarak yukarı taşınır ve okuyucuda görünür.
    """
    if not _paragraflari_yeniden_cevir(
        client_factory, models, tr_paras, en_paras, sorted(kalinti),
        glossary, used_models, new_names, new_terms, kosullar,
    ):
        return kalinti
    return alfabe_kalintisi(tr_paras, en_paras)


def _paragraflari_yeniden_cevir(
    client_factory,
    models: tuple[str, ...],
    tr_paras: list[str],
    en_paras: list[str],
    indeksler: list[int],
    glossary: dict[str, str],
    used_models: dict[str, None],
    new_names: set[str],
    new_terms: dict[str, str],
    kosullar: dict[str, str] | None = None,
) -> bool:
    """Verilen paragrafları TEK turda yeniden çevirir; `tr_paras` YERİNDE güncellenir.

    İki onarım yolunun (İngilizce kalıntı, sözlük ihlali) ORTAK gövdesi. Aynı
    işi iki yerde yazmak bu projede defalarca ayrışmayla sonuçlandı (künye
    alanları, motor adı): biri künyeye modeli yazmayı unutsa rozet onaran
    halkayı gizlerdi. Ölçüt her yolun KENDİsinde kalır, tur mekaniği burada.

    Döner: tur uygulandı mı (False = çağıran ölçtüğü hatayı olduğu gibi tutar).
    """
    hedef = [en_paras[i] for i in indeksler]
    # Bağlam: ilk bozuk paragraftan ÖNCEKİ Türkçe paragraf. Bağlamsız çevrilen
    # bir replik hitap düzeyini (sen/siz) ve kipi bölümün geri kalanından koparır.
    onceki = tr_paras[indeksler[0] - 1] if indeksler[0] else ""
    try:
        sonuc = _translate_chunk(
            client_factory, models, hedef, glossary,
            _last_sentences(onceki, 2), kosullar,
        )
    except Exception:
        # Onarım BEST-EFFORT: bölüm zaten çevrildi, yalnız bir paragrafı bozuk.
        # Hatayı yukarı sızdırmak BAŞARILI bir çeviriyi tümden kaybettirirdi.
        return False

    yeni = _split_by_markers(sonuc.get("translation") or "", len(hedef))
    if yeni is None:
        return False
    if sonuc.get("model"):
        used_models[sonuc["model"]] = None
    for ad in sonuc.get("detected_names") or []:
        if ad and ad not in glossary:
            new_names.add(ad)
    for kaynak, karsilik in (sonuc.get("detected_terms") or {}).items():
        if kaynak and karsilik and kaynak not in glossary:
            new_terms.setdefault(kaynak, karsilik)
    for sira, i in enumerate(indeksler):
        if yeni[sira].strip():
            tr_paras[i] = yeni[sira]
    return True


ANLAM_ONARIM_INSTRUCTION = (
    "Sen bir İngilizce -> Türkçe roman çevirisinin DÜZELTMENİSİN. Sana bir paragrafın "
    "İngilizce aslı, çevresindeki paragraflar (bağlam) ve mevcut Türkçe çevirisi "
    "verilecek. Paragrafta geçen bir kelimenin İKİ ANLAMI var ve hangisinin kastedildiği "
    "bağlamdan anlaşılır. Görevin YALNIZ bu kelimenin çevirisini denetlemek:\n"
    "- Bağlama bakarak her geçişte HANGİ anlamın kastedildiğine KENDİN karar ver.\n"
    "- Mevcut çeviri doğruysa HİÇBİR şeyi değiştirme ve {\"degisiklik\": false} döndür.\n"
    "- Yanlışsa YALNIZ o kelimenin karşılığını (gerekirse ekini) düzelt; paragrafın geri "
    "kalanını HARFİ HARFİNE koru, yeniden çevirme, kısaltma, üslubu değiştirme.\n"
    "- Yanıtı SADECE şu JSON ile ver: {\"degisiklik\": true, \"ceviri\": \"...\"} "
    "ya da {\"degisiklik\": false}."
)
# Onarım paragrafın geri kalanına dokunmamalı: ölçüt benzerlik. Model talimata
# rağmen paragrafı yeniden yazarsa onarım REDDEDİLİR, eski çeviri korunur.
ANLAM_ONARIM_MIN_BENZERLIK = 0.85
# Her işaretli paragraf AYRI bir model çağrısı. Ücretli model seçiliyken tavansız
# döngü, adın sık geçtiği bir bölümde onlarca ücretli çağrı demekti. Tavanı aşan
# paragraflar onarılmaz; `kalan` sayacında görünür.
ANLAM_ONARIM_MAX = 5


def _anlam_onarim_istemi(tanim: dict, kosul: str | None, en_paras: list[str], tr: str, i: int) -> str:
    onceki = en_paras[i - 1] if i > 0 else "(yok)"
    sonraki = en_paras[i + 1] if i + 1 < len(en_paras) else "(yok)"
    return (
        f'KELİME: "{tanim["kayit"]}"\n'
        f'ANLAM 1 (asıl): karşılığı "{tanim["taban_karsilik"]}"'
        + (f" — sözlük koşulu: {kosul}" if kosul else "") + "\n"
        f'ANLAM 2: {tanim["anlam_aciklama"]} — bu anlamda "{tanim["anlam_karsilik"]}" olarak AYNEN kalır\n\n'
        f"ÖNCEKİ PARAGRAF (bağlam): {onceki}\n\n"
        f"DENETLENECEK PARAGRAF (İngilizce): {en_paras[i]}\n\n"
        f"SONRAKİ PARAGRAF (bağlam): {sonraki}\n\n"
        f"MEVCUT TÜRKÇE ÇEVİRİ: {tr}"
    )


def _onarim_yaniti(metin: str | None) -> dict | None:
    ham = (metin or "").strip()
    if ham.startswith("```"):
        ham = ham.strip("`").removeprefix("json").strip()
    try:
        veri = json.loads(ham)
    except (json.JSONDecodeError, TypeError):
        return None
    return veri if isinstance(veri, dict) else None


def _anlam_denetle_ve_onar(
    client_factory, models: tuple[str, ...], tr_paras: list[str], en_paras: list[str],
    tanimlar: list[dict], bolum_no: int | None, kosullar: dict[str, str] | None,
    used_models: dict[str, None],
) -> dict:
    """Çift anlamlı ad: denetle -> yüksek güvenli ihlalde HEDEFLİ onar -> doğrula -> kabul/ret.

    Sınıflayıcı (`anlam_ayirici`) yalnız ADAY paragrafı seçer, KARAR VERMEZ: ölçülen
    (Vertex A/B, önbellek denetimi) onun da yanılabildiği ve modelin yanlış ipucuna
    uyduğu. Kararı onarım isteğindeki model İKİ ANLAMI ve yerel bağlamı görerek verir;
    "değişiklik yok" derse çeviri KORUNUR (yanlış alarm). Onarım ancak (1) aynı
    denetimden geçerse, (2) paragrafın geri kalanını korursa (benzerlik) kabul edilir.
    Bölümün tamamı YENİDEN GÖNDERİLMEZ; dize değiştirme (Saint -> Aziz) YAPILMAZ.
    `tr_paras` yerinde güncellenir. Döner: sayaçlar (künyeye yazılır, okura gösterilmez)."""
    import difflib
    import logging

    from . import anlam_ayirici

    metrik = {"saint_checks": 1, "saint_flags": 0, "saint_repairs_attempted": 0,
              "saint_repairs_accepted": 0, "saint_false_positive_or_rejected": 0, "kalan": 0}
    ihlaller = anlam_ayirici.anlam_ihlalleri(en_paras, tr_paras, tanimlar, bolum_no)
    tanim_ad = {t["kayit"]: t for t in tanimlar}
    for kayit, liste in ihlaller.items():
        tanim = tanim_ad[kayit]
        for x in liste:
            i = x["paragraf"]
            metrik["saint_flags"] += 1
            if metrik["saint_repairs_attempted"] >= ANLAM_ONARIM_MAX:
                continue  # tavan: kalan ihlaller onarılmadan `kalan`a sayılır
            metrik["saint_repairs_attempted"] += 1
            istem = _anlam_onarim_istemi(tanim, (kosullar or {}).get(kayit), en_paras, tr_paras[i], i)
            try:
                with api_durum.baglam(asama="anlam_onarimi"):
                    yanit, model = _izli_uret(
                        client_factory, models, istem, system=ANLAM_ONARIM_INSTRUCTION,
                        max_tokens=MAX_OUTPUT_TOKENS,
                    )
            except Exception:
                # BEST-EFFORT: bölüm zaten çevrildi; onarım hatası çeviriyi düşürmez.
                metrik["saint_false_positive_or_rejected"] += 1
                continue
            veri = _onarim_yaniti(getattr(yanit, "text", None))
            yeni = (veri or {}).get("ceviri") if (veri or {}).get("degisiklik") else None
            if not isinstance(yeni, str) or not yeni.strip():
                metrik["saint_false_positive_or_rejected"] += 1  # model: değişiklik yok
                continue
            gecici = list(tr_paras)
            gecici[i] = yeni.strip()
            hala = any(y["paragraf"] == i for y in anlam_ayirici.anlam_ihlalleri(
                en_paras, gecici, [tanim], bolum_no).get(kayit, []))
            benzerlik = difflib.SequenceMatcher(None, tr_paras[i], gecici[i]).ratio()
            if hala or benzerlik < ANLAM_ONARIM_MIN_BENZERLIK:
                metrik["saint_false_positive_or_rejected"] += 1
                continue
            tr_paras[i] = gecici[i]
            metrik["saint_repairs_accepted"] += 1
            if model:
                used_models[model] = None
    metrik["kalan"] = sum(len(v) for v in anlam_ayirici.anlam_ihlalleri(
        en_paras, tr_paras, tanimlar, bolum_no).values())
    if metrik["saint_flags"]:
        logging.getLogger(__name__).info("anlam denetimi bölüm %s: %s", bolum_no, metrik)
    return metrik


def metinde_gecen_terimler(glossary: dict[str, str] | None, metin: str) -> list[str]:
    """Sözlük kayıtlarından metinde GEÇENLERİN kaynakları (sıralı).

    "Bu bölümde geçen terimler" süzgeci için. Ölçüt prompt'a hangi terimlerin
    gireceğini belirleyen ölçütle AYNI (`_terim_metinde`) ve süzgeç eşiğinden
    bağımsızdır: küçük sözlükte de yalnız geçenler döner. Ucuz ön eleme `fold_term`.
    """
    if not glossary or not (metin or "").strip():
        return []
    katlanmis = fold_term(metin)
    tekili = _tekili_kayitli_cogullar(glossary)
    return sorted(
        s for s, t in glossary.items()
        if s
        and _on_eleme_anahtari(s, t, tekili) in katlanmis
        and _terim_metinde(s, t, metin, tekili)
    )


def turkcelesmis_kosullular(glossary: dict[str, str], kosullar: dict[str, str] | None,
                            en: str, tr: str) -> set[str]:
    """`en`de geçen, ama eldeki çeviride (`tr`) İngilizce kalmamış koşullu `X -> X` kayıtları.

    Bölüm çevirisi bütün sahneyi görüp koşulu çözmüştür; tek paragrafta model bunu göremiyor
    (2212, 2026-12-21: `Queen` 4 önerinin 4'ünde İngilizce kaldı). YASAK ya da ek anlam taşıyan
    kayıt sayılmaz: çıkarılsa okurun yasağı ve kayıtlı karşılığı da kaybolurdu."""
    adaylar = {}
    for s, t in glossary.items():
        kosul, yasak = _kosul_parcalari((kosullar or {}).get(s))
        if kosul and not yasak and EK_ANLAM_ISARETI not in kosul and _ingilizce_korunan(s, t):
            adaylar[s] = t
    return set(metinde_gecen_terimler(adaylar, en)) - set(metinde_gecen_terimler(adaylar, tr))


def _relevant_glossary(
    glossary: dict[str, str],
    text: str,
    tekili_kayitli: frozenset[str] | None = None,
) -> dict[str, str]:
    """Bu parçada fiilen geçen sözlük terimlerini süz (ek almış hâlleri dahil).

    Sözlüğün TAMAMINI her parçaya göndermek, metinde hiç geçmeyen terimlerin
    karşılıklarının komşu kelimelere sızmasına zemin hazırlıyor (gözlenen:
    ``Tier -> Kademe`` kaydı varken ``level`` de "kademe" çevrildi). Küçük
    sözlüklerde süzme yapılmaz: kazanç yok, düzensiz çoğul (``wolf/wolves``)
    yüzünden terim kaçırma riski var.

    Ön eleme `fold_term` üzerinden yapılır (boşluk/tire/kesme atılmış hâl). Düz
    ``term.lower() in text.lower()`` kontrolü, metinde ``OreEmpire`` yazan bir adı
    ``Ore Empire`` kaydıyla eşleştiremiyordu: terim daha regex'e VARMADAN eleniyor,
    sözlükte kayıtlı olmasına rağmen prompt'a girmiyordu. Aynı sınıf hata çoğul
    esnekliğinde tekrarlandı (ön eleme "tyrants" ararken desen "Tyrant" arıyordu);
    anahtar bu yüzden desenle aynı parçalardan gelir (`_on_eleme_anahtari`) ve ön
    eleme SONUCU DEĞİŞTİRMEZ — `tests/test_glossary_terms.py` bunu tutar.
    """
    if not glossary or len(glossary) < GLOSSARY_FILTER_MIN:
        return dict(glossary or {})
    if tekili_kayitli is None:
        tekili_kayitli = _tekili_kayitli_cogullar(glossary)
    folded = fold_term(text)  # metin de aynı indirgemeden geçer
    out: dict[str, str] = {}
    for source, target in glossary.items():
        term = (source or "").strip()
        # Ucuz ön eleme; anahtar desenle AYNI parçalardan (`_on_eleme_anahtari`).
        if not term or _on_eleme_anahtari(term, target, tekili_kayitli) not in folded:
            continue
        if _terim_metinde(term, target, text, tekili_kayitli):
            out[source] = target
    return out


def _translate_chunk(
    client_factory,
    models: tuple[str, ...],
    en_paras: list[str],
    glossary: dict[str, str],
    prev_tail: str,
    kosullar: dict[str, str] | None = None,
    anlam_ipucu_metni: str = "",
    geri_bildirim: str = "",
) -> dict:
    """Bir parçayı Gemini ile çevirir (model yedek zinciriyle).

    Dönen sözlükte ``model`` = bu parçayı FİİLEN çeviren model. Parça başına ayrı
    tutulur: uzun bölümde ilk parça kotayı bitirip sonraki parçalar bir alt halkaya
    düşebiliyor, tek bir "bölümün modeli" varsayımı yanlış olurdu.
    """
    user = _build_user_prompt(en_paras, glossary, prev_tail, kosullar, anlam_ipucu_metni)
    if geri_bildirim:
        user += ("\n\nÖNEMLİ — ÖNCEKİ DENEMEN REDDEDİLDİ: " + geri_bildirim
                 + " Bu kez bu hatayı yapmadan bütün paragrafları baştan çevir.")
    # Fabrika ÇAĞRILMADAN geçirilir: Gemini istemcisi ancak gerçekten bir Gemini
    # halkasına inilirse kurulur. Peşinen kurmak, çeviri yalnız Mistral'e gitse
    # bile GEMINI_API_KEY'i zorunlu kılıyordu.
    baglam = _ROMAN_URETIM.get()
    bellek = _BELLEK_METNI.get()
    ozet = _OZET_METNI.get()
    system = sistem_talimati()  # bayrak kapalıyken None: çağrı varsayılanı (bayt bayt eski)
    kartsiz = user  # ret yedeği: örnek bloğunun eklenmediği istem (önekler ikisine de eklenir)
    ornekler = _TERIM_ORNEKLERI.get()
    if ornekler:
        from . import terim_ornek
        blok = terim_ornek.metin(ornekler, en_paras)
        if blok:
            user = blok + "\n\n" + user  # ret alırsa parça örneksiz denenir
    okur = _OKUR_TERIM_NOTU.get() if baglam is None else None  # analizde çevirmen terim çıkarmaz
    for onek in (okur, bellek, ozet):
        if onek:
            user, kartsiz = onek + "\n\n" + user, onek + "\n\n" + kartsiz
    # Ad/terim listesini kullanan yoksa istenmez: analizde terimler analizden gelir, paragraf
    # önerisi sözlüğe yazmaz. 2026-12-19 canlı: tek paragrafta girişin ~%90'ı bölüm talimatıydı.
    terimsiz = baglam is not None or _HAFIF.get()
    if terimsiz:
        system = _terimsiz_talimat(system)
    if baglam is not None:
        user, kartsiz = baglam + "\n\n" + user, baglam + "\n\n" + kartsiz
    response, model = (_izli_uret(client_factory, models, user, system=system)
                       if system else _izli_uret(client_factory, models, user))
    out = _parse_response(response.text)
    if out.get("gecersiz"):
        ret = api_durum.ret_kaydet(model) or _ret_denemesi(model)
        # Örnek bloklu istem ret aldıysa parça bloksuz yeniden denenir (önce aynı model): eski
        # defter kartıyla 3.8 Flash SS 596'yı her denemede telif gerekçesiyle reddetmiş,
        # bloksuz istemi çevirmişti. Blok en kötü durumda bugünkü yola döner.
        if kartsiz != user:
            logging.getLogger(__name__).info("örnekli istem ret aldı (%s); parça örneksiz deneniyor", model)
        out, model = (_reti_asarak_uret(client_factory, models, model, kartsiz, [ret], system=system)
                      if system else _reti_asarak_uret(client_factory, models, model, kartsiz, [ret]))
    if terimsiz:
        # Terimsiz talimat ad/terim listesini YASAKLAR; alanın olmaması kusur değildir,
        # onarım tetiklenmemeli.
        out.pop("alan_eksik", None)
    out["model"] = model
    return out


def _ret_denemesi(model: str) -> dict:
    """Kaydı olmayan (Claude/NVIDIA) modelin reti geçiş özetine yine girsin."""
    return {"model": model, "sira": None, "sonuc": api_durum.RET, "kod": 200}


def _reti_asarak_uret(
    client_factory, models: tuple[str, ...], reddeden: str, user: str,
    retler: list[dict] | None = None,
    *, system: str | None = None,
) -> tuple[dict, str]:
    """Ret alan parçayı önce AYNI modelde, sonra zincirin kalanında yeniden çevirir.

    Sıra kullanıcı kararıdır (2026-09-29): ret alan model ATLANMAZ. Ölçülen iki
    vakada (vertex, shadow-slave #782/#787) ret rastgeleydi — aynı istek yeniden
    gönderilince ikisi de düzgün çevrildi. İkinci ret de gelirse YALNIZ bu parça
    zincirin sıradaki halkasına iner; zincirin kendisi değişmez, yani Claude gibi
    tek halkalı bir zincirde başka modele sessizce geçilmez.

    Zincir bunu KENDİSİ yapamaz: düşme yalnız HATADA olur, ret ise HTTP 200 + dolu
    metindir. Hiçbir halka çeviremezse ret metni KAYDEDİLMEZ, hata verilir —
    önbelleğe giren ret bir daha çeviri tetiklemezdi, hata ise tekrar denenebilir.

    Her ret API durum kaydına işlenir (`api_durum.ret_kaydet`) ve ret yüzünden
    tercih edilen modelden inildiyse bir GEÇİŞ olayı yazılır: künye rozetindeki
    "neden bu model?" bunu ancak böyle söyleyebilir.
    """
    retler = list(retler or [])
    tercih = models[0] if models else reddeden
    kalan = models[models.index(reddeden) + 1:] if reddeden in models else ()
    son_hata = None
    for model in (reddeden, *kalan):
        try:
            with api_durum.baglam(asama="ret_onarimi"):
                response, uretilen = (_izli_uret(client_factory, (model,), user, system=system)
                                     if system else _izli_uret(client_factory, (model,), user))
        except TranslateError as exc:
            son_hata = exc
            continue
        out = _parse_response(response.text)
        if not out.get("gecersiz"):
            if uretilen != tercih:
                api_durum.gecis_kaydet(tercih, uretilen, retler)
            return out, uretilen
        retler.append(api_durum.ret_kaydet(uretilen) or _ret_denemesi(uretilen))
    api_durum.gecis_kaydet(tercih, None, retler)
    if isinstance(son_hata, LimitDoldu):
        raise son_hata
    raise TranslateError(
        "Model çeviri yerine serbest metin döndürdü (ret) ve zincirde çeviren "
        "kalmadı. Bölümü biraz sonra yeniden deneyin."
        + (f" Son hata: {son_hata}" if son_hata else "")
    )


# `glossary.ceviri_kosullari` ek anlamları koşul metnine bu işaretle işler.
EK_ANLAM_ISARETI = "BAŞKA ANLAM:"
# `glossary.ceviri_kosullari` YASAK karşılıkları koşul metnine bu işaretle işler
# (glossary.YASAK_ISARETI ile AYNI; `tests/test_sozluk_kapi.py` tutar).
YASAK_ISARETI = "YASAK KARŞILIK:"
_KOSUL_AYIRICI = " ; "


def _kosul_parcalari(kosul: str | None) -> tuple[str, str]:
    """Koşul metnini (gerçek koşul, yasak parçası) olarak ayır."""
    gercek, yasak = [], []
    for parca in (kosul or "").split(_KOSUL_AYIRICI):
        parca = parca.strip()
        if not parca:
            continue
        (yasak if parca.startswith(YASAK_ISARETI) else gercek).append(parca)
    return _KOSUL_AYIRICI.join(gercek), " ".join(p[len(YASAK_ISARETI):].strip() for p in yasak)


def _gercek_kosul(kosul: str | None) -> str:
    """Koşulun bağlam kuralı kısmı (yasak parçası hariç). Boşsa kayıt KOŞULSUZDUR:
    uyum denetimine ve onarıma girer."""
    return _kosul_parcalari(kosul)[0]


def anlam_ipucu(en_paras: list[str], anlamlar: list[dict] | None, bolum_no: int | None) -> str:
    """Çift anlamlı ADLARIN bu parçadaki kesin sınıflanmış geçişleri için talimat bloğu.

    Genel mekanizma (kitaba özel kod yok): tanımlar sözlükte "bu bir ad" diye
    işaretlenmiş ek anlamlardan gelir. Yalnız KESİN sınıflanan paragraflar yazılır;
    belirsizler ("the Saint") sözlük koşuluna ve modele kalır. Parçada kesin geçiş
    yoksa boş döner — o zaman talimat bayt bayt aynıdır."""
    if not anlamlar:
        return ""
    from . import anlam_ayirici

    satirlar = []
    for a in anlamlar:
        isaret = anlam_ayirici.paragraf_isaretleri(en_paras, a["kayit"], bolum_no, a["ayirici"])
        if not isaret:
            continue
        anlam = sorted(i + 1 for i, s in isaret.items() if "anlam" in s)
        taban = sorted(i + 1 for i, s in isaret.items() if "taban" in s)
        parca = []
        if anlam:
            parca.append(", ".join(f"[[{n}]]" for n in anlam)
                         + f' → {a["anlam_aciklama"]}: "{a["anlam_karsilik"]}" yaz')
        if taban:
            parca.append(", ".join(f"[[{n}]]" for n in taban)
                         + f' → asıl anlam: "{a["taban_karsilik"]}" yaz')
        satirlar.append(f'- "{a["kayit"]}": ' + " | ".join(parca))
    if not satirlar:
        return ""
    return (
        "ÇİFT ANLAMLI ADLAR — aşağıdaki paragraflarda kelimenin hangi anlamda geçtiği "
        "metinden KESİN olarak belirlendi; o paragraflarda belirtilen karşılığı kullan "
        "(Türkçe ek gerekiyorsa getir). Listede olmayan geçişlerde sözlük koşuluna göre karar ver:\n"
        + "\n".join(satirlar)
    )


# SIRADAN KELİME İŞARETİ (2026-10-11, anlam/bağlam araştırması, `SOZLUK_SIRADAN`).
# Ölçülen sorun: Türkçe karşılıklı kayıt küçük harfli geçişte de prompt'a girer
# (`_terim_metinde`, bilerek: hiyerarşi adları kaynakta çoğunlukla küçük harflidir)
# ve "BİREBİR kullan" kuralı modeli sıradan kelimeye büyük harfli terimi basmaya
# itiyor: "armor" -> "Zırhları", "hope" -> "Umut'u", "Seven chains" -> "Yediler
# zincir". 8 bölümde 6 kolun her birinde küçük harfli 113 geçişin 7-18'i taştı;
# hakemin akış kopukluğu notlarının bir kısmı tam bu. Kayıt prompt'tan ATILMAZ
# (hiyerarşi adı küçük harfle de terimdir); yalnız modele "burada sıradan kelime
# olabilir" bilgisi verilir, karar bağlamla modelde kalır.
SIRADAN_ISARETI = "[sıradan kelime olabilir]"


def _siradan_olabilir(source: str, target: str, metin: str, kosullar: dict[str, str],
                      tekili: frozenset[str]) -> bool:
    """Büyük harfli kayıt bu metinde cümle ORTASINDA hiç büyük harfle geçmiyor mu?

    İngilizce korunan, koşullu ve kaynağı küçük harfli kayıtlar kapsam dışıdır:
    ilk ikisinin kendi kuralı var, sonuncusu zaten küçük harfli terimdir (`beast`).
    """
    if not source[:1].isupper() or _ingilizce_korunan(source, target):
        return False
    if _gercek_kosul(kosullar.get(source)):
        return False
    desen = _term_regex(source, _cogul_esnek_mi(source, target, tekili))
    gecisler = list(desen.finditer(metin))

    def terim_gibi(m) -> bool:
        # `_cumle_basinda` "[" sonrasını da cümle başı sayar; köşeli parantez içindeki
        # büyük harfli geçiş ("[Swift]" niteliği) ise tam olarak terim kullanımıdır.
        if m.group(0).islower():
            return False
        return metin[:m.start()].rstrip()[-1:] == "[" or not _cumle_basinda(metin, m.start())

    return bool(gecisler) and not any(terim_gibi(m) for m in gecisler)


def _build_user_prompt(
    en_paras: list[str],
    glossary: dict[str, str],
    prev_tail: str,
    kosullar: dict[str, str] | None = None,
    anlam_ipucu_metni: str = "",
) -> str:
    """Çeviri promptunu kurar. Bölümlerin SIRASI load-bearing — bkz. SON HATIRLATMA.

    ``kosullar``: {kaynak: koşul} — karşılığın HANGİ BAĞLAMDA geçerli olduğunu
    anlatan serbest metin. Karşılığın YERİNE GEÇMEZ, yanına ``[KOŞUL: ...]`` diye
    iliştirilir; `sozluk_ihlalleri` ve terim eşleştirme karşılığı olduğu gibi görür.
    """
    metin = "\n\n".join(en_paras)
    tekili = _tekili_kayitli_cogullar(glossary)
    relevant = _relevant_glossary(glossary, metin, tekili)
    kosullar = kosullar or {}
    # Bayrak kapalıyken prompt bayt bayt eskisi gibidir (ölçülmeden yayılmasın).
    siradan = (
        {s for s, t in relevant.items() if _siradan_olabilir(s, t, metin, kosullar, tekili)}
        if os.getenv("SOZLUK_SIRADAN", "0") != "0" else set()
    )

    turler = _SOZLUK_TURLERI.get() or {}  # yalnız SOZLUK_TERIM_OLCUTU açıkken dolu

    def _satir(s: str, t: str) -> str:
        # Koşul YALNIZ süzgeçten geçen (metinde fiilen geçen) terimler için yazılır;
        # geçmeyen bir terimin koşulu her istekte boşa token yakardı.
        kosul, yasak = _kosul_parcalari(kosullar.get(s))
        etiket = _tur_etiketi(turler.get(s))
        # İngilizce kalan KOŞULLU kayıtta `X -> X` eşlemesi yazılmaz, satır koşulla başlar.
        # 2201 (2026-12-20): `Queen -> Queen [KOŞUL: unvan olarak Kraliçe]` satırında 3 model
        # 12 denemenin 12'sinde "Queen için!" yazdı; bu biçimle 8/12, koşula ters örnek de
        # eklenince DeepSeek ve Gemma 16/16 (545'teki "the noble Queen" istisnası korundu).
        if kosul and _ingilizce_korunan(s, t):
            return (
                f'{s}: YALNIZ koşul sağlanınca İngilizce "{t}" kalır; koşul dışında sözcüğü '
                f"bağlama göre Türkçeye çevir  [KOŞUL: {kosul}]"
                + (f"  [{etiket}]" if etiket else "")
                + (f"  [YASAK: {yasak}]" if yasak else "")
            )
        return (
            f"{s} -> {t}"
            + (f"  [{etiket}]" if etiket else "")
            + (f"  [KOŞUL: {kosul}]" if kosul else "")
            + (f"  [YASAK: {yasak}]" if yasak else "")
            + (f"  {SIRADAN_ISARETI}" if s in siradan else "")
        )

    glossary_str = (
        "\n" + "\n".join(_satir(s, t) for s, t in relevant.items())
        if relevant
        else "(boş)"
    )
    # EK ANLAM açıklaması YALNIZ bu istekteki sözlükte ek anlamlı bir terim varsa
    # eklenir (2026-09-16). Sistem talimatına konsaydı HER isteğin prompt'u —
    # ölçülmeden — değişirdi; böyle yapınca ek anlam tanımlamamış kitapların
    # prompt'u bayt bayt aynı kalır. Koşul metni `glossary.ceviri_kosullari`'dan gelir.
    if any(EK_ANLAM_ISARETI in (kosullar.get(s) or "") for s in relevant):
        glossary_str += (
            f"\n(Koşulda {EK_ANLAM_ISARETI} \"X\" — <bağlam> geçen kelimenin birden çok "
            "kayıtlı karşılığı vardır: cümlenin bağlamı hangi koşula uyuyorsa O karşılığı "
            "yaz; hiçbirine uymuyorsa bağlama göre normal çevir.)"
        )
    # YASAK açıklaması da YALNIZ bu istekte yasak taşıyan bir terim varsa eklenir
    # (2026-10-06, `sozluk_kapi`): yasak tanımlamamış kitapların prompt'u bayt bayt
    # aynı kalır — ölçülmemiş bir prompt değişikliği HER isteğe yayılmaz.
    if any(_kosul_parcalari(kosullar.get(s))[1] for s in relevant):
        glossary_str += (
            "\n([YASAK: \"X\"] taşıyan terimin karşılığı olarak X ASLA yazılmaz: X başka "
            "bir kavramın karşılığıdır ve ikisi okurda karışır. Sözlükteki karşılığı kullan.)"
        )
    if any(_tur_etiketi(turler.get(s)) for s in relevant):
        glossary_str += (
            "\n(Satırdaki [kişi], [yer], [rütbe] gibi etiket karşılığın HANGİ anlam için kayıtlı "
            "olduğunu söyler ve çeviriye YAZILMAZ. Kaynak aynı sözcüğü o anlamda değil gündelik "
            "anlamıyla kullanıyorsa (yön olarak 'south', ünlem olarak 'Well') sözlük karşılığını "
            "zorlama, cümleye uyan sıradan Türkçesini yaz.)"
        )
    if siradan:
        glossary_str += (
            f"\n({SIRADAN_ISARETI} işaretli kayıt bu metinde cümle ortasında hiç büyük harfle "
            "geçmiyor. Kelime orada gündelik anlamıyla (sıfat, isim, fiil, sayı, deyim) "
            "kullanılmışsa sözlük karşılığını UYGULAMA: cümleye uyan sıradan Türkçesini yaz ve "
            "büyük harf kullanma. Kelime orada yine o dünyanın terimiyse (canavar/insan rütbe "
            "ve sınıf adı, ör. \"Fallen monster\"; köşeli parantez içindeki ad; kişi ya da yer "
            "adı) karşılığını aynen uygula.)"
        )
    numbered = "\n\n".join(f"[[{i + 1}]] {p}" for i, p in enumerate(en_paras))
    user = (
        f"SÖZLÜK — YALNIZ bu terimler için geçerli (kaynak -> karşılık); kaynağı "
        f"görünce karşılığını yaz, cümle gerektiriyorsa Türkçe ekini getir; "
        f"listede OLMAYAN kelimelere bu karşılıkları UYGULAMA: {glossary_str}\n\n"
        + (f"{anlam_ipucu_metni}\n\n" if anlam_ipucu_metni else "")
        + f"ÖNCEKİ ÇEVİRİNİN SONU (sadece bağlam, tekrar çevirme): "
        f"{prev_tail or '(yok)'}\n\n"
        f"ÇEVRİLECEK METİN (her paragraf [[n]] ile numaralı; işaretleri koru):\n{numbered}"
    )
    # SÖZLÜK hatırlatması metnin SONUNA da konur. Ölçülen sorun: uzun bölümlerde
    # (1500+ kelime) model, promptun başındaki sözlüğü "unutup" korunması gereken
    # özel adları Türkçeleştiriyordu (gerçek bulgu: 26 terimin 23'ü tek turda kayıp
    # → "Lightshadow City" yerine uydurma "Işıkölge"). Talimat metne en yakın yerde
    # tekrarlanınca kural görüş alanında kalıyor.
    if relevant:
        # Hatırlatma listesi DAİMA süzülür — `_relevant_glossary` eşiğin altındaki
        # sözlükleri hiç süzmüyor (`GLOSSARY_FILTER_MIN`), o yüzden buradaki liste
        # bölümde geçmeyen adları da kapsıyordu. Ölçüm: 30 terimlik bir kitapta
        # HER bölümde 18 ad "AYNEN İngilizce kalacak" diye dayatılıyordu, geçip
        # geçmediklerine bakılmadan — süzgecin önlemek için var olduğu kirlenmenin
        # ta kendisi. Ana SÖZLÜK listesi eşiğin altında olduğu gibi kalır (düzensiz
        # çoğul yüzünden terim kaçırma riski); dar tutulan yalnız ZORLAYICI kısım.
        # Koşullu kayıt girmez: "Queen ... ASLA Türkçeye çevrilmeyecek" koşulla ("unvan olarak
        # Kraliçe") çelişiyordu (2201, 2026-12-20). Tek başına kaldırmak yetmedi (0/12); asıl
        # düzelten yukarıdaki satır biçimi, bu cümle onunla çelişmesin diye çıktı.
        korunacak = [
            s
            for s, t in relevant.items()
            if _ingilizce_korunan(s, t) and not _kosul_parcalari(kosullar.get(s))[0]
            and _terim_metinde(s, t, metin, tekili)
        ]
        user += (
            "\n\nSON HATIRLATMA — SÖZLÜK KURALI HÂLÂ GEÇERLİDİR: yukarıdaki sözlükte "
            "verilen karşılıkları BİREBİR kullan."
        )
        if siradan:
            user += f" ({SIRADAN_ISARETI} işaretli kayıtlarda sözlükteki not geçerlidir.)"
        if korunacak:
            user += (
                " Şu adlar İngilizce yazımıyla AYNEN kalacak (yalnız Türkçe eki "
                "eklenebilir), ASLA Türkçeye çevrilmeyecek ve ASLA birleştirilip "
                "uydurma bir kelime yapılmayacak: " + ", ".join(korunacak) + "."
            )
        # Qwen kişi adı ya da kısaltma gibi görünen kaydı (2167: NQSC, Wake of Ruin) sistemdeki
        # öncelik kuralına rağmen İngilizce bırakıyordu; terim metnin yanında adıyla anılır.
        # Kullanıcı kararı (2026-12-14): bütün modellerde. Koşullu ve sıradan işaretli kayıt
        # girmez: onları her yerde zorlamak yanlış olur.
        cevrilecek = [
            f"{s} -> {t}" for s, t in relevant.items()
            if not _ingilizce_korunan(s, t) and s not in siradan
            and not _kosul_parcalari(kosullar.get(s))[0]
            and _terim_metinde(s, t, metin, tekili)
        ]
        if cevrilecek:
            user += (
                " Şu terimler bu metinde geçiyor; kişi adı, unvan ya da kısaltma gibi "
                "görünseler bile İngilizce BIRAKILMAZ, sözlükteki karşılığıyla yazılır: "
                + "; ".join(cevrilecek) + "."
            )
        # Sıradan işaretli kayıt karşılığa zorlanmaz ama İngilizce de kalmaz: iki okuması da
        # Türkçedir. 2205'te (2026-12-20) yalnız cümle başında geçen "Nightingale" işaretlenip
        # yukarıdaki listeden düşünce Gemma lakap kuralıyla 5/6 İngilizce bıraktı; bununla 6/6.
        if siradan:
            user += (
                " Şu terimler de İngilizce BIRAKILMAZ: terim ya da ad olarak geçiyorsa sözlükteki "
                "karşılığıyla, gündelik anlamıyla geçiyorsa sıradan Türkçesiyle yazılır: "
                + "; ".join(f"{s} -> {t}" for s, t in relevant.items() if s in siradan) + "."
            )
    return user


class _KodluHata(Exception):
    """HTTP durumunu `genai_errors.APIError.code` ile AYNI alanda taşır.

    Böylece `_tek_anahtarla_uret`'teki TEK düşme/tekrar mantığı Claude için de
    aynen çalışır; ikinci bir kural kümesi doğmaz.
    """

    def __init__(self, code: int | None, detay: str = "") -> None:
        super().__init__(f"HTTP {detay or code}")
        self.code = code


class _MetinYanit:
    """`response.text` sözleşmesini karşılayan asgari sarmalayıcı.

    Yanıt nesnesi zincirin geri kalanına Gemini'ninkiyle aynı yüzeyle ulaşır —
    `_parse_response` sağlayıcıyı bilmez ve bilmemeli.
    """

    __slots__ = ("text", "finish_reason", "usage_metadata")

    def __init__(self, text: str, finish_reason: str | None = None, usage: dict | None = None) -> None:
        self.text = text
        self.finish_reason = finish_reason
        # OpenAI biçimli `usage`, `_token_sayilari`'nın okuduğu Gemini adlarıyla.
        self.usage_metadata = SimpleNamespace(
            prompt_token_count=usage.get("prompt_tokens") or 0,
            candidates_token_count=usage.get("completion_tokens") or 0,
        ) if usage else None


# Sunucu 2 GB: her Claude Code süreci yüzlerce MB tutar, aynı anda tek süreç çalışır.
_ABONELIK_KILIDI = threading.Lock()
# Alt sürece YALNIZ bunlar geçer. Uygulamanın API anahtarları özellikle dışarıda: Claude Code
# `ANTHROPIC_API_KEY` görürse aboneliği bırakıp ücretli API'ye geçer.
_ABONELIK_ORTAMI = ("HOME", "PATH", "LANG", "USERPROFILE", "SYSTEMROOT", "APPDATA", "LOCALAPPDATA", "TEMP")


def _abonelik_hatasi(mesaj: str, limit: bool = False) -> _Retryable:
    """Beklemeyle açılmayan hata: tekrarlanmaz, yedek varsa ona geçilir, yoksa okur bunu görür."""
    hata = _Retryable()
    hata.acik_mesaj = hata.detay = mesaj
    hata.limit = limit
    return hata


def _abonelik_programi(ad: str) -> str | None:
    return shutil.which(ad) or shutil.which(ad, path=os.path.expanduser("~/.local/bin"))


def _abonelik_calistir(ad: str, komut: list[str], girdi: str, ek_ortam: dict) -> dict:
    """Abonelik programını sırayla çalıştırır, JSON yanıtını döndürür."""
    if choom := shutil.which("choom"):
        # Bellek biterse çekirdek uygulamayı değil bu süreci kapatsın.
        komut = [choom, "-n", "1000", "--", *komut]
    ortam = {a: os.environ[a] for a in _ABONELIK_ORTAMI if a in os.environ} | ek_ortam
    try:
        with _ABONELIK_KILIDI:
            api_durum.iptal_kontrol()  # sırada beklerken iptal edildiyse limitten yemesin
            surec = subprocess.run(komut, input=girdi, capture_output=True, text=True, encoding="utf-8",
                                   env=ortam, cwd=tempfile.gettempdir(), timeout=ABONELIK_SURE_SN)
    except subprocess.TimeoutExpired as exc:
        raise _abonelik_hatasi(f"{ad} {ABONELIK_SURE_SN // 60} dakikada yanıt vermedi.") from exc
    try:
        veri = json.loads(surec.stdout)
    except ValueError:
        veri = None
    if not isinstance(veri, dict):
        raise _abonelik_hatasi(f"{ad} yanıt vermeden kapandı (çıkış kodu {surec.returncode}).")
    return veri


# Roman metni güvenilmez girdidir: içindeki bir cümle ajana sunucuda dosya okutamasın, komut
# çalıştıramasın. Yasak `agy` ayarında durur; ayar yoksa Gemini hiç çalıştırılmaz.
_AGY_YASAKLARI = {f"{arac}(*)" for arac in (
    "read_file", "write_file", "read_url", "execute_url", "download_url", "command", "mcp")}
# Yasaklar web aramasını ve alt ajanı kapsamıyor (ölçüldü); bu ajan tanımı araçların tümünü kaldırır.
_AGY_AJANI = """---
name: ceviri
description: Novel Çevirmen için araçsız metin yanıtı
tools: []
excludeDefaultComponents: true
---
Yalnız iletideki talimata uy ve istenen biçimde yanıt ver.
"""


def _agy_uret(model: str, user: str, system: str) -> _MetinYanit:
    """Antigravity CLI'yi (`agy`) araçsız, tek yanıtlık çalıştırır; Google AI Pro kotasından harcar."""
    program = _abonelik_programi("agy")
    if not program:
        raise _abonelik_hatasi("Gemini aboneliği bu sunucuda bağlı değil: Antigravity CLI kurulu değil.")
    try:
        with open(os.path.expanduser("~/.gemini/antigravity-cli/settings.json"), encoding="utf-8") as f:
            ayar = json.load(f)
        izinler = ayar["permissions"]
        guvenli = (_AGY_YASAKLARI <= set(izinler["deny"]) and not izinler.get("allow")
                   and not ayar.get("useG1Credits"))
        ajan = os.path.expanduser("~/.gemini/config/agents/ceviri/agent.md")
        os.makedirs(os.path.dirname(ajan), exist_ok=True)
        with open(ajan, "w", encoding="utf-8") as f:
            f.write(_AGY_AJANI)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        guvenli = False
    if not guvenli:
        raise _abonelik_hatasi("Gemini çalıştırılmadı: Antigravity ayarında araç yasağı eksik ya da ek kredi açık.")
    # Sistem istemi bayrağı yok, ikisi tek metin gider. SSH_CONNECTION: sunucuda anahtarlık yok ve
    # `agy` giriş dosyasına yalnız SSH oturumunda bakıyor (ölçüldü); servis SSH dışında çalışır.
    veri = _abonelik_calistir(
        "Gemini", [program, "--agent", "ceviri", "--model", CLAUDE_MODELLER[model]["agy"],
                   "--output-format", "json", "--no-server"],
        f"{system}\n\n{user}", {"SSH_CONNECTION": "127.0.0.1"})
    # `agy` her isteğin sohbetini diske yazar (~0,6 MB) ve kapatma bayrağı yok: birikmesin.
    if re.fullmatch(r"[0-9a-f-]{36}", kimlik := str(veri.get("conversation_id") or "")):
        kok = os.path.expanduser("~/.gemini/antigravity-cli")
        for ek in ("", "-wal", "-shm"):
            with contextlib.suppress(OSError):
                os.remove(f"{kok}/conversations/{kimlik}.db{ek}")
        shutil.rmtree(f"{kok}/brain/{kimlik}", ignore_errors=True)
    metin = str(veri.get("response") or "").strip()
    if veri.get("status") != "SUCCESS":
        hata = str(veri.get("error") or veri.get("status"))[:200]
        if re.search(r"\b50[0234]\b|unavailable|overloaded", hata, re.I):
            raise _KodluHata(503, hata)  # geçici: geri çekilerek yeniden denenir
        raise _abonelik_hatasi(f"Gemini aboneliği hatası: {hata}", limit=bool(
            re.search(r"quota|usage limit reached|RESOURCE_EXHAUSTED|\b429\b", hata, re.I)))
    if veri.get("denied_actions"):
        raise _abonelik_hatasi("Gemini çeviri yerine araç kullanmaya çalıştı; yanıt kaydedilmedi.")
    metin = re.sub(r"^```(?:json)?\s*|\s*```$", "", metin)
    # `agy` bitiş nedenini bildirmiyor: kapanmamış JSON kesilmiş yanıttır, kurtarılırsa son kaybolur.
    if metin[:1] in ("{", "[") and metin[-1:] != {"{": "}", "[": "]"}[metin[0]]:
        raise _abonelik_hatasi("Gemini'nin yanıtı yarıda kesildi; eksik metin kaydedilmedi.")
    kullanim_ = veri.get("usage") or {}
    return _MetinYanit(metin, "STOP", {"prompt_tokens": kullanim_.get("input_tokens") or 0,
                                       "completion_tokens": kullanim_.get("output_tokens") or 0})


def _abonelik_uret(model: str, user: str, system: str, max_tokens: int) -> _MetinYanit:
    """Claude Code'u (`claude -p`) araçsız, tek yanıtlık çalıştırır; abonelik limitinden harcar."""
    anahtar = abonelik_anahtari()
    program = _abonelik_programi("claude")
    if not anahtar or not program:
        raise _abonelik_hatasi(
            "Claude aboneliği bu sunucuda bağlı değil: "
            + (f".env dosyasında {ABONELIK_ANAHTAR_ENVI} yok." if not anahtar else "Claude Code kurulu değil.")
        )
    komut = [program, "-p", "--model", model.removeprefix(ABONELIK_ONEKI), "--effort", "medium",
             "--system-prompt", system, "--tools", "", "--safe-mode", "--strict-mcp-config",
             "--no-session-persistence", "--output-format", "json"]
    veri = _abonelik_calistir("Claude", komut, user, {
        ABONELIK_ANAHTAR_ENVI: anahtar, "DISABLE_AUTOUPDATER": "1",
        # Claude Code kesintide kendisi 11 kez dener (~3 dk); tekrar burada yapılır.
        "CLAUDE_CODE_MAX_RETRIES": "1",
        # Düşünme de bu tavandan yer.
        "CLAUDE_CODE_MAX_OUTPUT_TOKENS": str(max(max_tokens, 16384))})
    metin = str(veri.get("result") or "")
    if veri.get("is_error"):
        kod = veri.get("api_error_status")
        if kod == 429 or (kod is None and "limit" in metin.lower()):
            raise _abonelik_hatasi(f"Claude kullanım limiti doldu: {metin[:200]}", limit=True)
        if isinstance(kod, int) and kod >= 500:
            raise _KodluHata(503, str(kod))
        raise _abonelik_hatasi(f"Claude Code hatası: {metin[:200] or kod}")
    if (veri.get("num_turns") or 1) > 1:
        # Tavan dolunca Claude Code devam ister ama `result` yalnız son parçayı taşır (ölçüldü):
        # kabul edilseydi metnin başı sessizce kaybolurdu.
        raise _abonelik_hatasi("Claude'un yanıtı çıkış sınırına sığmadı; eksik metin kaydedilmedi.")
    kullanim_ = veri.get("usage") or {}
    bitis = veri.get("stop_reason")
    return _MetinYanit("" if bitis == "refusal" else metin, "STOP" if bitis == "end_turn" else bitis, {
        "prompt_tokens": sum(kullanim_.get(ad) or 0 for ad in (
            "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")),
        "completion_tokens": kullanim_.get("output_tokens") or 0})


def _claude_uret(model: str, user: str, system: str, max_tokens: int) -> _MetinYanit:
    """Claude ile üret; kullanılan tokenları GÖSTERGE deposuna yazar.

    Akış (`messages.stream`) kullanılır: `max_tokens` bu projede 32.768 ve SDK bu
    büyüklükte akışsız istekte HTTP zaman aşımına düşebiliyor.

    Düşünme ("extended thinking") KAPALI: düşünme çıktısı da ÇIKIŞ tokenı olarak
    faturalanıyor ve çeviri mekanik bir iş. Sonnet 5'te parametre hiç verilmezse
    adaptif düşünme AÇIK gelir, yani kapatmak açıkça yapılmalı. `temperature` da
    `temperature` HİÇ gönderilmez (Gemini yolunda 0.3): SDK'nın akış yardımcısı
    örnekleme parametrelerini kabul etmiyor (`stream()` imzasında yok) ve Sonnet 5
    zaten onları 400 ile reddediyor. Kopyalamaya çalışmak `TypeError` veriyordu —
    ölçülen vaka, bu entegrasyonun ilk gerçek çağrısı.
    """
    if CLAUDE_MODELLER[model].get("agy"):
        return _agy_uret(model, user, system)
    if model.startswith(ABONELIK_ONEKI):
        return _abonelik_uret(model, user, system, max_tokens)
    import anthropic  # tembel: Claude seçilmedikçe bağımlılık yüklenmesin

    bedrock = model.startswith(BEDROCK_ONEKI)  # aynı Messages API, AWS kredisinden
    anahtar = bedrock_anahtari() if bedrock else claude_anahtari()
    if not anahtar:
        atla = _Retryable()
        atla.anahtarsiz = True
        raise atla

    bilgi = CLAUDE_MODELLER[model]
    govde: dict = {
        "model": model.removeprefix(BEDROCK_ONEKI),
        "max_tokens": max_tokens,
        "system": system,
        "messages": [{"role": "user", "content": user}],
    }
    if bilgi.get("dusunme") is not None:
        govde["thinking"] = bilgi["dusunme"]
    if bilgi.get("efor"):
        govde["output_config"] = {"effort": bilgi["efor"]}
        # Düşünme bu tavandan yer; kısa istekler (Öner 512) yanıta yer kalmadan kesilmesin.
        govde["max_tokens"] = max(max_tokens, 8192)

    client = (anthropic.AnthropicBedrockMantle(api_key=anahtar, aws_region="us-east-1")
              if bedrock else anthropic.Anthropic(api_key=anahtar))
    try:
        with client.messages.stream(**govde) as akis:
            yanit = akis.get_final_message()
    except anthropic.APIStatusError as exc:
        kod = exc.status_code
        if kod == 429 or kod >= 500:
            raise _KodluHata(503, str(kod)) from exc  # geri-çekilmeli tekrar
        if kod in (401, 403) and not bedrock:
            # Kurulum hatası: "modeller meşgul" demek yanlış teşhis olurdu ve
            # kullanıcıyı beklemeye iterdi. Zinciri BİLEREK öldürür.
            raise TranslateError(
                f"Claude anahtarı reddedildi (HTTP {kod}). CLAUDE_API_KEY doğru mu?"
            ) from exc
        # Bedrock'ta 403 = hesapta model erişimi kapalı (2026-12-14 ölçüldü): zincir
        # sıradaki modele geçer, denetim düşmez.
        raise _KodluHata(404, str(kod)) from exc
    except anthropic.APIConnectionError as exc:
        raise _KodluHata(503, "ağ") from exc

    giris = getattr(yanit.usage, "input_tokens", 0) or 0
    cikis = getattr(yanit.usage, "output_tokens", 0) or 0
    # TOKEN saklanır, maliyet DEĞİL: fiyat sağlayıcının elinde ve değişir; doları
    # kaydetseydik fiyat değiştiği gün geçmiş kayıtlar sessizce yanlışa dönerdi.
    # Bedrock harcaması gösterge yerine AWS'nin ölçtüğü krediden görünür (`aws_kredi`).
    if not bedrock:
        kullanim.ekle(model, giris, cikis)
    bitis = getattr(yanit, "stop_reason", None)
    # Ret (Fable 5.2 güvenlik sınıflandırıcısı): HTTP 200, metin YARIM kalabilir.
    # Yarım çeviri başarı sayılmasın diye metin atılır -> engellenmiş yanıt yolu.
    metin = "" if bitis == "refusal" else "".join(
        b.text for b in yanit.content if getattr(b, "type", "") == "text"
    )
    return _MetinYanit(metin, "STOP" if bitis == "end_turn" else bitis,
                       {"prompt_tokens": giris, "completion_tokens": cikis})


# Düşünme BÜTÇESİNİ (ve `minimal` düzeyini) HTTP 400 ile REDDEDEN modeller (API
# model kimliği, Vertex öneki YOK). Gemini 4 Argon düşünmeyi yalnız
# `thinking_level` LOW/MEDIUM/HIGH ile kabul ediyor (resmî belge, 2026-10-21).
#
# Neden şimdiden: bütçe bugün İKİ yoldan gidebiliyor — `GEMINI_DUSUNME_BUTCESI`
# (bu belge "ara bütçe denenecekse" diye açık bir öneri taşıyor) ve karakter
# defterinin `_DUSUNME_AYARI`'sı (`DEFTER_DUSUNME` sayıysa bütçe, `minimal`
# düzey gönderir; defter varsayılan olarak bir Vertex modeli kullanıyor). Argon
# 400 alınca `_vertex_uret` bunu "sıradaki model"e çevirir: çeviride okuma
# SESSİZCE ücretsiz 3.6'ya iner, defterde ise tek halkalı çağrı düşer. Kullanıcı
# Argon seçtiğini sanırken hiçbir istek Argon'a ulaşmaz ve sebep hiçbir yerde
# okunmaz. Koruma desteklenmeyen alanı ATAR, modeli kendi varsayılanında bırakır.
_DUSUNME_BUTCESI_REDDEDENLER = frozenset({
    "gemini-4-argon", "gemini-4-carbon", "gemini-4-hydrogen", "gemini-4-neon",
})
_GECERSIZ_DUSUNME_DUZEYLERI = frozenset({"minimal"})
# `minimal` düzeyini reddedenler; 3.1 Pro bütçeyi kabul ediyor ama `minimal` 400
# veriyor (sunucu yoklaması 2026-11-20). `DEFTER_DUSUNME=minimal` bu yoldan gelir.
_MINIMAL_DUZEYI_REDDEDENLER = _DUSUNME_BUTCESI_REDDEDENLER | {"gemini-3.1-pro-preview"}
# Ters yön: 2.5 ailesi `thinking_level`'ı 400 ile REDDEDER ("Thinking level is not
# supported for this model", 2.5-flash'ta ölçüldü 2026-11-20) — defter varsayılan
# olarak `low` düzeyi yolluyor, yani 2.5 seçiliyken defterin her çağrısı düşüyordu.
# 2.5 Pro ayrıca düşünmeyi kapatamaz: bütçe 0 da atılır, model kendi ayarında kalır.
# Vertex'te 2.5 Pro için ikisi de doğrulandı (sunucu, 2026-11-20).
_DUSUNME_DUZEYI_REDDEDENLER = frozenset({"gemini-2.5-flash", "gemini-2.5-pro"})
_DUSUNMEYI_KAPATAMAYANLAR = frozenset({"gemini-2.5-pro"})
# Düşünme ayarı hiç gönderilmeyenler: Gemma bütçeyi, `low` ve `medium`u 400 ile reddediyor,
# yalnız `minimal` ve `high` geçiyor (yoklama 2026-12-11). `minimal` denendi, kullanıcı
# kaliteyi düşük buldu; ayarsız hâli `high` kadar düşünüyor (883 / 1030 düşünme tokeni).
_DUSUNME_AYARI_OLMAYANLAR = frozenset({"gemma-4-31b-it", "gemma-4-26b-a4b-it"})
# Her çağrıda düşünmesiz (kullanıcı isteği 2026-12-19): bütçe 0 gider, çağrı başına ayar açamaz.
# Helium bütçe 0'ı kabul ediyor, yoklamada 0 düşünme tokeni (öteki Gemini 4'ler 400 verir).
_DUSUNMESIZ_GEMINI = frozenset({"gemini-4-helium"})


def _dusunme_alanlari(model: str | None) -> dict | None:
    """Bu çağrıya gidecek `ThinkingConfig` alanları; None = hiç gönderme.

    Öncelik eskisiyle aynı: çağrı başına ayar (`_DUSUNME_AYARI`) > global bütçe."""
    if model in _DUSUNME_AYARI_OLMAYANLAR:
        return None
    if model in _DUSUNMESIZ_GEMINI:
        return {"thinking_budget": 0}
    ayar = _DUSUNME_AYARI.get()
    alanlar = (
        dict(ayar) if ayar
        else {"thinking_budget": GEMINI_DUSUNME_BUTCESI}
        if GEMINI_DUSUNME_BUTCESI is not None
        else None
    )
    if alanlar and model in _DUSUNME_BUTCESI_REDDEDENLER:
        alanlar.pop("thinking_budget", None)
    if alanlar and model in _MINIMAL_DUZEYI_REDDEDENLER:
        if str(alanlar.get("thinking_level", "")).lower() in _GECERSIZ_DUSUNME_DUZEYLERI:
            alanlar.pop("thinking_level")
    if alanlar and model in _DUSUNME_DUZEYI_REDDEDENLER:
        alanlar.pop("thinking_level", None)
    if alanlar and model in _DUSUNMEYI_KAPATAMAYANLAR and alanlar.get("thinking_budget") == 0:
        alanlar.pop("thinking_budget")
    return alanlar or None


def _ornekleme(model: str | None) -> dict:
    """Örnekleme ayarı. Gemma 4: Google'ın model kartı her kullanım için temperature 1.0,
    top_p 0.95 öneriyor (kullanıcı isteği, 2026-12-14); ötekiler eskisi gibi 0.3."""
    if "gemma" in (model or "").lower():
        return {"temperature": 1.0, "top_p": 0.95}
    return {"temperature": 0.3}


def _gemini_yapilandirmasi(
    system: str, max_tokens: int, model: str | None = None
) -> types.GenerateContentConfig:
    """Gemini çağrı ayarları — AI Studio ve Vertex yolu AYNI ayarı kullanır.

    İki kopya olsaydı biri güncellenip öteki unutulurdu (düşünme bütçesi tam da
    böyle bir ayar) ve "aynı model" iki yolda farklı çevirirdi.

    ``model`` API model kimliğidir (Vertex öneki YOK). Verilmezse davranış
    eskisiyle birebir aynıdır; yalnız düşünme bütçesini reddeden modellerde o
    alan atılır (`_dusunme_alanlari`)."""
    alanlar = _dusunme_alanlari(model)
    sure = _GEMINI_ISTEK_SURELERI.get(model)
    return types.GenerateContentConfig(
        system_instruction=system,
        response_mime_type="application/json",
        **_ornekleme(model),
        max_output_tokens=max_tokens,
        safety_settings=SAFETY_SETTINGS,
        thinking_config=types.ThinkingConfig(**alanlar) if alanlar else None,
        # Yalnız süre: SDK istek ayarını istemcininkiyle birleştirir, tek deneme kuralı kalır.
        http_options=types.HttpOptions(timeout=sure) if sure else None,
    )


_VERTEX_ISTEMCI: dict[tuple[str, str, int], genai.Client] = {}


def _vertex_uret(model: str, user: str, system: str, max_tokens: int):
    """Vertex AI ile üret (bkz. VERTEX bölümü); tokenları harcama göstergesine yazar.

    Hatalar Claude/NVIDIA yollarındaki sözleşmeyle çevrilir, böylece
    `_tek_anahtarla_uret`'teki TEK düşme mantığı aynen çalışır:
      * 429 / 5xx -> 503 (geçici; geri-çekilmeli tekrar, sonra sıradaki model).
        429 bilerek çevrilir: o dal Gemini ANAHTAR havuzunu soğutur.
      * 401 / 403 -> izin yok (beklemek açmaz); sıradaki model.
      * başka 4xx -> 404 (sıradaki model).
    Proje ayarlı değilse ya da kimlik bulunamazsa (VM dışı) halka ANAHTARSIZ sayılır.
    """
    proje = vertex_projesi()
    if not proje:
        atla = _Retryable()
        atla.anahtarsiz = True
        raise atla
    konum = (os.getenv(VERTEX_KONUM_ENV) or "global").strip()
    try:
        # Süre model başına (bkz. argon kaydı); istemci süreyle birlikte önbelleklenir.
        sure_ms = VERTEX_MODELLER[model].get("zaman_asimi_ms", GEMINI_ISTEK_ZAMAN_ASIMI_MS)
        istemci = _VERTEX_ISTEMCI.get((proje, konum, sure_ms))
        if istemci is None:
            istemci = genai.Client(
                vertexai=True,
                project=proje,
                location=konum,
                http_options=types.HttpOptions(
                    timeout=sure_ms,
                    retry_options=types.HttpRetryOptions(attempts=1),
                ),
            )
            _VERTEX_ISTEMCI[(proje, konum, sure_ms)] = istemci
        api_modeli = VERTEX_MODELLER[model]["model"]
        yanit = istemci.models.generate_content(
            model=api_modeli,
            contents=user,
            config=_gemini_yapilandirmasi(system, max_tokens, api_modeli),
        )
    except genai_errors.APIError as exc:
        kod = getattr(exc, "code", None) or 0
        # `asil_kod`: API durum kaydı Google'ın FİİLEN döndürdüğü kodu yazsın —
        # içerideki 503/404 çevirisi yalnız düşme kuralı içindir.
        if kod == 429 or kod >= 500:
            hata = _KodluHata(503, f"vertex {kod}")
            hata.asil_kod = kod
            raise hata from exc
        if kod in (401, 403):
            atla = _Retryable()
            atla.anahtar_red = atla.erisimsiz = True
            atla.kod = kod
            atla.detay = f"{model}: Vertex izni yok (HTTP {kod})"
            raise atla from exc
        hata = _KodluHata(404, f"vertex {kod}")
        hata.asil_kod = kod
        raise hata from exc
    except Exception as exc:
        # Kimlik bulunamadı (VM dışında, `google.auth` DefaultCredentialsError):
        # bu kurulumda Vertex yok demektir — zincir ölmesin, halka atlansın.
        if type(exc).__module__.startswith("google.auth"):
            atla = _Retryable()
            atla.anahtarsiz = True
            raise atla from exc
        raise
    giris, cikis = _token_sayilari(yanit)
    kullanim.ekle(model, giris, cikis)
    return yanit


def _akisli_uret(model: str, user: str, system: str, max_tokens: int) -> _MetinYanit:
    """NVIDIA, SandBase, OrcaRouter, Cohere, Experiential Labs, Cloudflare, OpenAI, OpenRouter ya da Bedrock'un OpenAI uyumlu ucuyla, AKIŞLI üret (bkz. NVIDIA bölümü).

    Hatalar Claude yolundaki sözleşmeyle `_KodluHata`'ya çevrilir, böylece
    `_tek_anahtarla_uret`'teki TEK düşme mantığı aynen çalışır:
      * 429 / 5xx / taşıma / süre aşımı -> 503 (geçici). 429 bilerek 503'e
        çevrilir: 429 dalı Google'ın kota gövdesini ayrıştırıp anahtarı
        soğutur, burada ikisi de anlamsız.
      * 401 / 403 -> anahtar reddi (beklemek açmaz).
      * başka 4xx -> 404 (erişim yok; sıradaki modele).
    """
    if _sandbase_modeli(model):
        saglayici, url, oneki, modeller = "sandbase", SANDBASE_URL, SANDBASE_ONEKI, SANDBASE_MODELLER
        anahtar = sandbase_anahtari()
    elif _orca_modeli(model):
        saglayici, url, oneki, modeller = "orca", ORCA_URL, ORCA_ONEKI, ORCA_MODELLER
        anahtar = orca_anahtari()
    elif _cohere_modeli(model):
        saglayici, url, oneki, modeller = "cohere", COHERE_URL, COHERE_ONEKI, COHERE_MODELLER
        anahtar = cohere_anahtari()
    elif _explabs_modeli(model):
        saglayici, url, oneki, modeller = "explabs", EXPLABS_URL, EXPLABS_ONEKI, EXPLABS_MODELLER
        anahtar = explabs_anahtari()
    elif _cloudflare_modeli(model):
        saglayici, oneki, modeller = "cloudflare", CLOUDFLARE_ONEKI, CLOUDFLARE_MODELLER
        url = CLOUDFLARE_URL.format(hesap=cloudflare_hesabi())
        anahtar = cloudflare_anahtari()
    elif _openai_modeli(model):
        saglayici, url, oneki, modeller = "openai", OPENAI_URL, OPENAI_ONEKI, OPENAI_MODELLER
        anahtar = openai_anahtari()
    elif _openrouter_modeli(model):
        saglayici, url, oneki = "openrouter", OPENROUTER_URL, OPENROUTER_ONEKI
        modeller = {**OPENROUTER_MODELLER, **OPENROUTER_UCRETLI_MODELLER}
        anahtar = openrouter_anahtari()
        # kilit: soneksiz ad yalnız kilitli ücretli kayıttaysa gider (tek sağlayıcı + fiyat tavanı)
        if not model.endswith(":free") and model not in OPENROUTER_UCRETLI_MODELLER:
            raise _KodluHata(404, f"openrouter: {model} ücretsiz değil, istek atılmadı")
    elif _bedrock_modeli(model):
        saglayici, url, oneki, modeller = "bedrock", BEDROCK_URL, BEDROCK_ONEKI, BEDROCK_MODELLER
        anahtar = bedrock_anahtari()
    else:
        saglayici, url, oneki, modeller = "nvidia", NVIDIA_URL, "", NVIDIA_MODELLER
        anahtar = nvidia_anahtari()
    if not anahtar:
        atla = _Retryable()
        atla.anahtarsiz = True
        raise atla

    govde = {
        "model": model.removeprefix(oneki),
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
        "stream": True,
    }
    bilgi = modeller[model]
    govde["model"] = bilgi.get("api_model", govde["model"])  # seçenek adı ≠ API'deki model adı
    # API adına bakılır: "qwen...+gemma-onarim" seçeneği Qwen'dir, Gemma ayarı almamalı.
    govde.update(_ornekleme(govde["model"]))
    url = bilgi.get("url", url)
    if bilgi.get("dusunme"):
        govde["reasoning_effort"] = bilgi["dusunme"]
    govde.update(bilgi.get("ek_govde", {}))

    if saglayici in ("bedrock", "openrouter", "cloudflare", "openai"):
        # Akışlı yanıt token sayısını yalnız istenince son parçada verir (Bedrock 2026-12-14,
        # OpenRouter 2026-12-15, Cloudflare 2026-12-17 yoklandı; OpenAI'de belgeli). Öteki
        # sağlayıcılarda denenmedi; reddedebilirler.
        govde["stream_options"] = {"include_usage": True}
    kota_gunu, ayrilan = None, 0
    if saglayici == "openai":
        giris = (len(system) + len(user)) // 3  # ~3 karakter/token: girişi büyük tahmin eder
        # Düşünme kapalı: yanıt yalnız görünen metindir ve bu işlerin hiçbiri (çeviri, denetim, onarım)
        # girişinin iki katını yazmaz. 32K tavan tek paragraflık onarımı ~35K ayırtıyordu; 2191'de
        # (2026-12-18) günün 25K boş kotası varken GPT-5.2 reddedildi. Ayrılan pay bu tavanı izler.
        tavan = min(max_tokens, 2 * giris + 1024)
        govde.pop("max_tokens")
        govde["max_completion_tokens"] = tavan  # GPT-5.x `max_tokens`ı reddeder; tavan düşünmeyi de kapsar
        ayrilan = giris + tavan
        kota_gunu = openai_kota.ayir(bilgi["kota"], ayrilan)
        if not kota_gunu:
            hata = _KodluHata(503, "openai: günlük ücretsiz kota dolmak üzere, istek atılmadı (03:00'te yenilenir)")
            hata.gunluk_kota = True
            raise hata
    parcalar: list[str] = []
    bitis = None
    kullanim_verisi = None
    son_tarih = time.monotonic() + NVIDIA_TOPLAM_SURE_SN
    try:
        with httpx.stream(
            "POST",
            url,
            headers={"Authorization": f"Bearer {anahtar}"},
            json=govde,
            timeout=httpx.Timeout(NVIDIA_OKUMA_ZAMAN_ASIMI_SN, connect=15.0),
        ) as yanit:
            kod = yanit.status_code
            if kod != 200:
                yanit.read()
                if kota_gunu:
                    openai_kota.duzelt(kota_gunu, bilgi["kota"], -ayrilan)  # reddedilen istek üretmez, faturalanmaz
                if kod in (401, 403):
                    atla = _Retryable()
                    atla.anahtar_red = atla.erisimsiz = True
                    atla.detay = f"{model}: {saglayici} anahtarı reddedildi (HTTP {kod})"
                    raise atla
                if kod == 429 or kod >= 500:
                    # Cloudflare 3036 = günlük ücretsiz kota bitti (3040 geçici kapasite): sebep söylensin.
                    gunluk = saglayici == "cloudflare" and "3036" in yanit.text
                    hata = _KodluHata(503, f"{saglayici} {kod}" + (
                        ": günlük ücretsiz kota (10.000 Neuron) doldu, 03:00'te yenilenir" if gunluk else ""))
                    hata.asil_kod = kod  # geçiş özeti gerçek kodu söylesin (429 ≠ 503)
                    hata.gunluk_kota = gunluk
                    raise hata
                raise _KodluHata(404, f"{saglayici} {kod}: {yanit.text[:200]}")
            for satir in yanit.iter_lines():
                if time.monotonic() > son_tarih:
                    raise _KodluHata(503, f"{saglayici} toplam süre aşıldı")
                if not satir.startswith("data:"):
                    continue
                veri = satir[5:].strip()
                if veri == "[DONE]":
                    break
                try:
                    parca = json.loads(veri)
                except ValueError:
                    continue
                if isinstance(parca.get("usage"), dict):
                    kullanim_verisi = parca["usage"]
                secim = (parca.get("choices") or [{}])[0]
                if secim.get("finish_reason"):
                    bitis = secim["finish_reason"]
                delta = secim.get("delta") or {}
                if delta.get("content"):
                    parcalar.append(delta["content"])
    except httpx.HTTPError as exc:
        # OpenAI payı burada İADE EDİLMEZ: kopan akışın üretilen kısmı faturalanmış olabilir.
        raise _KodluHata(503, f"{saglayici} ağ: {type(exc).__name__}") from exc
    if kota_gunu and kullanim_verisi:
        gercek = (kullanim_verisi.get("prompt_tokens") or 0) + (kullanim_verisi.get("completion_tokens") or 0)
        if gercek:
            openai_kota.duzelt(kota_gunu, bilgi["kota"], gercek - ayrilan)
    return _MetinYanit("".join(parcalar), "STOP" if bitis == "stop" else bitis, kullanim_verisi)


def _generate_with_fallback(
    client_factory,
    models: tuple[str, ...],
    user: str,
    system: str = SYSTEM_INSTRUCTION,
    max_tokens: int = MAX_OUTPUT_TOKENS,
):
    """Model yedek zincirini sırayla dener; hepsi başarısızsa TranslateError fırlatır.

    İKİ BOYUTLU düşme var ve sırası load-bearing:
      1. KOTA (429) → aynı MODELDE sıradaki ANAHTAR (`_generate_once_with_retry`).
         Model sabit kalmalı: kota bir kalite kusuru değil, kaliteden ödün vermek
         için sebep de değil.
      2. Başka her arıza → sıradaki MODEL (burası).

    ``client_factory`` çağrılabilir bir FABRİKADIR, kurulmuş istemci değil: Gemini
    istemcisi ancak gerçekten kullanılacağı anda kurulur.

    ``system``/``max_tokens`` varsayılanları bölüm çevirisidir; terim önerisi gibi
    kısa işler kendi talimatını ve daha küçük bir tavanı geçer.

    Döner: ``(response, model)`` — FİİLEN çeviren modelin adı künyeye kadar taşınır.
    Yalnız `response` dönseydi zincirin hangi halkasının çevirdiği kaybolurdu; kalite
    şikâyetlerinde "bunu hangi model çevirdi" sorusu tahminle cevaplanıyordu.

    Zincirin ilk halkası dışında bir modele inilirse (ya da zincir tükenirse) NEDENİ
    kaydedilir (`api_durum.gecis_kaydet`): hangi anahtar hangi sonucu verdi. 2026-09-18'e
    kadar bu bilgi hiçbir yerde yoktu ve "3.6 seçiliyken neden 3.5?" sorusu tahminle
    cevaplanıyordu. İlk halka başarılıysa geçiş kaydı OLUŞMAZ.
    """
    # Wayfinder sahte halkadır: bölüm çevirisi dışında esas adayın zinciri kullanılır.
    models = tuple(m for m in models if m != WAYFINDER_MODELI)
    # Ofset istek başına BİR kez alınır ve zincirdeki BÜTÜN modellere aynısı
    # uygulanır: aynı isteğin 3.6'da #2, 3.5'te #4'ten başlaması izi okunamaz
    # kılardı ve kotayı da daha eşit dağıtmazdı.
    baslangic = _sonraki_baslangic(
        max(1, getattr(client_factory, "anahtar_sayisi", 1)),
        models[0] if models else None,
    )
    last_exc: Exception | None = None
    blocked = False
    # Her halka ANAHTARSIZLIKTAN mı düştü? Öyleyse "modeller meşgul" demek yanlış
    # teşhis olur — kullanıcının yapması gereken beklemek değil, anahtar ayarlamak.
    anahtarsiz = True
    # Aynı sınıf ikinci bir yanlış teşhis: her halka 404'ten düştüyse sorun MEŞGUL
    # OLMAK değil ERİŞİMDİR (model bu anahtarların projesine sunulmuyor ya da ad
    # artık geçerli değil). "Biraz sonra tekrar deneyin" demek kullanıcıyı saatlerce
    # beklemeye iter, oysa beklemek bunu ASLA açmaz — gerçek vaka 2026-09-15:
    # 3.x halkalarının ikisi de 404 verirken kullanıcı "kotanın dolması imkânsız,
    # 5 anahtarım var" diye arıza aradı ve mesaj onu kota tarafına yönlendirdi.
    # Reddedilen anahtar (401/403) aynı aileden: beklemek onu da açmaz.
    modelsiz = True
    yok_goruldu = red_goruldu = False
    with api_durum.cagri() as denemeler:
        dusenler: list[str] = []  # canlı durum: bu çağrıda düşen modeller
        for model in models:
            # Yeni model: önceki modelin anahtar/hata bilgisi taşınmaz.
            api_durum.canli_guncelle(dusenler=list(dusenler), anahtar=None, hatalar=[], son_hata=None)
            try:
                yanit = _generate_once_with_retry(
                    client_factory, model, user, system, max_tokens, baslangic
                )
            except _Retryable as exc:
                last_exc = exc
                dusenler.append(model)
                if not (gemini_modeli(model) or _vertex_modeli(model) or _bedrock_modeli(model)
                        or _openrouter_modeli(model) or _cloudflare_modeli(model)
                        or _openai_modeli(model)):
                    # Kayda girmeyen halkanın denemesi burada yazılır; yazılmazsa geçiş özeti
                    # "Gemma → 3.6" der ama NEDENİ boş kalır (2026-12-11 vakası). Kayda girenler
                    # (Bedrock, OpenRouter) her isteği zaten yazar; yeniden yazmak çift satırdı.
                    denemeler.append({"model": model, "sira": 0, "kod": getattr(exc, "kod", None), "sonuc": (
                        "anahtar yok" if getattr(exc, "anahtarsiz", False)
                        else api_durum.ANAHTAR if getattr(exc, "anahtar_red", False)
                        else api_durum.GECICI if getattr(exc, "gecici", False)
                        else api_durum.ERISIM if getattr(exc, "yok", False) or getattr(exc, "erisimsiz", False)
                        else api_durum.DIGER)})
                blocked = blocked or getattr(exc, "blocked", False)
                if not getattr(exc, "anahtarsiz", False):
                    anahtarsiz = False
                if getattr(exc, "erisimsiz", False) or getattr(exc, "yok", False):
                    yok_goruldu = yok_goruldu or getattr(exc, "yok", False)
                    red_goruldu = red_goruldu or getattr(exc, "anahtar_red", False)
                else:
                    modelsiz = False
                continue
            if models and model != models[0]:
                api_durum.gecis_kaydet(models[0], model, list(denemeler))
            return yanit, model
        hata = _zincir_hatasi(
            models, anahtarsiz, modelsiz, blocked, yok_goruldu, red_goruldu, last_exc
        )
        if denemeler:
            api_durum.gecis_kaydet(models[0], None, list(denemeler))
    raise hata from last_exc


def _zincir_hatasi(
    models, anahtarsiz, modelsiz, blocked, yok_goruldu, red_goruldu, last_exc
) -> TranslateError:
    """Zincir tükendiğinde kullanıcıya gidecek DÜRÜST mesaj.

    Her dal "kullanıcı bu mesaja uyarsa ne yapar" sorusuyla yazıldı: beklemek
    yalnız GEÇİCİ arızada doğru cevaptır.
    """
    if mesaj := getattr(last_exc, "acik_mesaj", ""):
        return (LimitDoldu if getattr(last_exc, "limit", False) else TranslateError)(mesaj)
    if anahtarsiz and models and not blocked:
        return TranslateError(ANAHTAR_YOK_MESAJI)
    if modelsiz and models and not blocked:
        if red_goruldu and not yok_goruldu:
            return TranslateError(
                "Anahtarların hiçbiri kabul edilmedi (HTTP 401/403 ya da geçersiz "
                "anahtar). Beklemek bunu açmaz — .env'deki Gemini anahtarlarını "
                "kontrol edin; hangisinin çalıştığını `scripts/kota_durum.py` yazar."
            )
        if red_goruldu:
            return TranslateError(
                "Zincirdeki modeller bu anahtarlarla kullanılamıyor: bazı anahtarlar "
                "reddedildi (401/403), bazılarında model sunulmuyor (404): "
                + ", ".join(models)
                + ". Beklemek bunu açmaz; `scripts/kota_durum.py` anahtar-model "
                "erişimini yazar."
            )
        return TranslateError(
            "Zincirdeki modellerin hiçbiri bu anahtarlarda sunulmuyor (HTTP 404): "
            + ", ".join(models)
            + ". Anahtarlar sağlam — beklemek bunu açmaz. Hangi anahtarın hangi "
            "modele eriştiğini `scripts/kota_durum.py` yazar; okuyucunun ayarlar "
            "panelinden erişilebilen bir model seçin."
        )
    if blocked:
        return TranslateError(
            "Bu bölümün içeriği hiçbir model tarafından çevrilemedi (içerik filtresi); "
            "metin engellenmiş olabilir."
        )
    detay = getattr(last_exc, "detay", "")
    return TranslateError(
        "Tüm modeller şu anda meşgul (geçici). Biraz sonra tekrar deneyin."
        + (f" Son hata — {detay}" if detay else "")
    )


def _generate_once_with_retry(
    client_factory,
    model: str,
    user: str,
    system: str = SYSTEM_INSTRUCTION,
    max_tokens: int = MAX_OUTPUT_TOKENS,
    baslangic: int = 0,
):
    """Tek modelde ANAHTARLARI SIRAYLA dener; hepsi tükenirse _Retryable.

    Döngü ``baslangic`` indeksinden başlar ve havuzu dolanır (rotasyon), ama
    süre bütçesi içinde tüm anahtarları gezer. Bütçe dolarsa yeni deneme
    başlatmadan yedek modele geçer; devam eden başarılı yanıt korunur.

    Anahtar döngüsü DÖRT hata sınıfında döner, çünkü dördünde de başka bir
    anahtar İŞE YARAR:
      - 429 kota → başka anahtar (ayrı projedense) çalışır  → sıradaki anahtar,
        ve bu anahtar soğumaya alınır (kota kalıcıdır, tekrar denemek boşa gider)
      - 500/503/taşıma → ÖLÇÜLDÜ (2026-09-09): 503 tek bir anahtarda çıkarken
        diğerleri AYNI ANDA açık dönüyor  → sıradaki anahtar, havuz tükenirse
        geri-çekilmeli tur tekrarı. SOĞUTMA YOK: arıza geçici, anahtar sağlam.
      - 404 erişim → model erişimi PROJE başınadır (ölçüldü 2026-09-06)
                                                          → sıradaki anahtar
      - 401/403 anahtar reddi → yalnız O anahtar geçersiz  → sıradaki anahtar
    Kalan sınıflarda anahtar değiştirmek yalnız maliyeti ikiye katlar:
      - boş/engellenmiş → içerik filtresi deterministik            → sıradaki model
      - anahtar yok → hiçbir indekste anahtar yok                  → sıradaki model

    Havuzun TAMAMI yalnız erişim/red verdiyse fırlatılan istisna ``erisimsiz``
    taşır: zincir o zaman "meşgul" değil "erişim yok / anahtar reddedildi" der.
    """
    if _claude_modeli(model):
        # Claude'un TEK anahtari var. Gemini anahtar havuzu uzerinde donmek ayni
        # istegi bosuna tekrarlar ve her tekrar PARA harcardi.
        return _tek_anahtarla_uret(
            client_factory, 0, model, user, system, max_tokens
        )
    if _vertex_modeli(model):
        # Tek kimlik (VM servis hesabı): Gemini anahtar havuzunda dönmek anlamsız.
        return _tek_anahtarla_uret(
            client_factory, 0, model, user, system, max_tokens
        )
    if _nvidia_modeli(model) or _sandbase_modeli(model) or _orca_modeli(model) or _cohere_modeli(model) or _explabs_modeli(model) or _openrouter_modeli(model) or _bedrock_modeli(model) or _cloudflare_modeli(model) or _openai_modeli(model):
        # Tek anahtar, TEK deneme: başarısız bir NVIDIA denemesi dakikalar
        # sürebiliyor (ölçüm: 600 sn zaman aşımları). Toplu çeviri kendi
        # geri-çekilmeli tekrarını zaten yapıyor. İstisna: modeli `tekrar` diyen sağlayıcı.
        return _tek_anahtarla_uret(
            client_factory, 0, model, user, system, max_tokens,
            (OPENROUTER_MODELLER.get(model) or OPENROUTER_UCRETLI_MODELLER.get(model)
             or BEDROCK_MODELLER.get(model) or {}).get("tekrar", 1)
        )
    sayi = max(1, getattr(client_factory, "anahtar_sayisi", 1))
    # TEK TUR, HER ANAHTAR BİR KEZ (2026-12-11, kullanıcı kararı): hata veren anahtardan
    # sıradakine geçilir, havuz bitince sıradaki MODELE inilir. Başlangıç istekten isteğe
    # döner (`_sonraki_baslangic`), yani 15 anahtar dönüşümlü kullanılır. Eskiden 60 sn'lik
    # deneme bütçesi turu kesiyordu (Gemma'nın 503'ü 25–38 sn: 15 anahtardan 2–3'ü
    # deneniyordu) ve tur geri-çekilerek 3 kez tekrarlanıyordu; ikisi de kalktı.
    # İki istisna: kota soğumasındaki anahtar istek atılmadan geçilir (429'u az önce
    # yedi), ve SÜRE AŞIMI (504) öteki anahtarlarda denenmez — model o isteği o sürede
    # bitiremiyor, anahtar değiştirmek açmaz ve her deneme dakikalar sürer.
    son: Exception | None = None
    # Havuzda görülen sonuç sınıfları: yalnız erişim/red ise zincir "meşgul"
    # DEMEMELİ. Tek bir kota/geçici/soğuma bile beklemenin işe yarayabileceğini
    # gösterir.
    siniflar: set[str] = set()
    # Bu çağrıda 503/taşıma veren anahtarlar. Model HİÇ çeviremeden çıkılırsa
    # bunlar o modelde soğumaya alınır; 503 de günlük kotadan sayıldığı için
    # ısrar etmek kotayı yakıyor.
    gecici_indeksler: set[int] = set()
    deneme_siniri = MODEL_DENEME_SINIRI.get(model)
    deneme = 0
    hatalar: list[str] = []  # canlı durum: "#3 503" gibi, okur hangi anahtarın düştüğünü görür
    for adim in range(sayi):
        if son is not None and deneme_siniri and deneme >= deneme_siniri:
            break
        indeks = (baslangic + adim) % sayi
        if _sogumada(indeks, model):
            # Bu anahtar bu modelde az önce 429 yedi; boşuna gitme. Sebep yine
            # de TAŞINIR: zincir tükenirse mesaj "meşgul" değil "kota" demeli.
            siniflar.add("soguma")
            # İstek ATILMADI: sayaca girmez, ama geçişin nedeni olabilir.
            api_durum.atlama_kaydet(
                _anahtar_kimligi(client_factory, indeks), indeks + 1, model
            )
            if son is None:
                son = _Retryable()
                # Sebep AYIRT EDİLİR: "kota soğumasında" diyen bir mesaj,
                # yoğunluktan soğuyan anahtarda kullanıcıyı arızayı kota
                # tarafında aramaya iter (ölçülen vaka 2026-09-21).
                neden = (
                    "yoğunluk" if _SOGUMA_SEBEBI.get((indeks, model)) == "gecici"
                    else "kota"
                )
                son.detay = (
                    f"{model}: anahtar #{indeks + 1} {neden} soğumasında"
                )
            continue
        deneme += 1
        if sayi > 1:
            api_durum.canli_guncelle(anahtar=indeks + 1, havuz=sayi, hatalar=hatalar[-4:])
        try:
            # Tek anahtarlı kurulumda geçecek başka anahtar yok: orada geri-çekilmeli tekrar kalır.
            yanit = _tek_anahtarla_uret(
                client_factory, indeks, model, user, system, max_tokens,
                1 if sayi > 1 else MAX_RETRIES,
            )
        except _Retryable as exc:
            son = exc
            hatalar.append(f"#{indeks + 1} " + (
                "kota" if getattr(exc, "kota", False)
                else str(getattr(exc, "kod", None) or "geçici") if getattr(exc, "gecici", False)
                else "erişim yok"))
            if getattr(exc, "kota", False):
                siniflar.add("kota")
                _sogut(indeks, model, getattr(exc, "kota_sn", None))
                continue  # KOTA → sıradaki anahtar, model aynı kalır
            if getattr(exc, "gecici", False):
                # GEÇİCİ (500/503/taşıma) → sıradaki anahtar. SOĞUTMA YOK burada:
                # 503 alan anahtar ölçümde kısa süre sonra AÇIK dönüyor.
                siniflar.add("gecici")
                gecici_indeksler.add(indeks)
                if getattr(exc, "kod", None) == 504:
                    break  # süre aşımı: öteki anahtarlar da bitiremez
                continue
            if getattr(exc, "yok", False) or getattr(exc, "anahtar_red", False):
                # 404 / 401-403 → sıradaki ANAHTAR. Soğutma YOK (kota değil).
                # Havuz tükenirse zincir sıradaki MODELe iner.
                siniflar.add("yok" if getattr(exc, "yok", False) else "red")
                continue
            raise  # engellenmiş / anahtarsız → sıradaki model
        else:
            # Model çevirdi: geçmiş doygunluk cezası taşınmaz, sonraki
            # tökezleme yine en kısa aralıkla denenir.
            _GECICI_SAYAC.pop(model, None)
            return yanit
    _gecici_sogut(gecici_indeksler, model)
    son = son or _Retryable()
    if siniflar and siniflar <= {"yok", "red"}:
        son.erisimsiz = True
        son.yok = "yok" in siniflar
        son.anahtar_red = "red" in siniflar
    raise son


def _tek_anahtarla_uret(
    client_factory,
    indeks: int,
    model: str,
    user: str,
    system: str,
    max_tokens: int,
    tekrar_sayisi: int = MAX_RETRIES,
):
    """Tek model + TEK anahtar: geçici hatada üstel geri-çekilmeyle yeniden dener.

    ``tekrar_sayisi`` çağırandan gelir: anahtar havuzu varsa 1 (sıradaki anahtar
    zaten yeni bir deneme), tek anahtarlı kurulumda `MAX_RETRIES`.

    Her GERÇEK Gemini çağrısı burada TEK kez kaydedilir (`api_durum.istek_kaydet`):
    sonuç sınıfı, HTTP kodu, süre, token, kota ayrıntısı. Anahtarsızlık bir çağrı
    değildir ve kaydedilmez. Claude'un kendi harcama göstergesi var (`kullanim`).
    """
    # Kayıt Gemini ANAHTAR x model tablosudur: Claude ve NVIDIA çağrısı oraya
    # yazılsaydı Gemini anahtarı #1'in satırına düşerdi. Vertex (2026-09-29)
    # kendi sabit kimliğiyle ve SIRA 0 ile yazılır: anahtarı yok, "Anahtar 1"
    # satırına karışmamalı ve panelde ayrı kart olarak durur.
    vertex = _vertex_modeli(model)
    bedrock = _bedrock_modeli(model)
    openrouter = _openrouter_modeli(model)
    cloudflare = _cloudflare_modeli(model)
    openai = _openai_modeli(model)
    kaydet = gemini_modeli(model) or vertex
    # Bedrock, OpenRouter, Cloudflare ve OpenAI yalnız kayda girer; anahtar reddi dalı Gemini/Vertex'e özgü kalır.
    kayit_acik = kaydet or bedrock or openrouter or cloudflare or openai
    kimlik = (api_durum.VERTEX_KIMLIGI if vertex else api_durum.BEDROCK_KIMLIGI if bedrock
              else api_durum.OPENROUTER_KIMLIGI if openrouter
              else api_durum.CLOUDFLARE_KIMLIGI if cloudflare
              else api_durum.OPENAI_KIMLIGI if openai
              else _anahtar_kimligi(client_factory, indeks))
    sira = 0 if vertex or bedrock or openrouter or cloudflare or openai else indeks + 1

    def _kayit(sonuc: str, bas: float, kod: int | None = None, **kw) -> None:
        if kayit_acik:
            api_durum.istek_kaydet(
                kimlik, sira, model, sonuc, kod,
                int((time.monotonic() - bas) * 1000), **kw,
            )

    delay = 2.0
    for attempt in range(max(1, tekrar_sayisi)):
        bas = time.monotonic()
        api_durum.canli_guncelle(model=model, deneme=attempt + 1)
        try:
            if not gemini_modeli(model):
                uret = (
                    _claude_uret if _claude_modeli(model)
                    else _vertex_uret if _vertex_modeli(model)
                    else _akisli_uret
                )
                response = uret(model, user, system, max_tokens)
                if not (response.text or "").strip():
                    _kayit(api_durum.BOS, bas, 200)
                    atla = _Retryable()
                    atla.blocked = True
                    raise atla
                if kayit_acik:
                    giris, cikis = _token_sayilari(response)
                    _kayit(api_durum.BASARI, bas, 200, giris=giris, cikis=cikis,
                           bitis=_bitis_nedeni(response))
                return response
            try:
                client = client_factory(indeks)
            except TranslateError as exc:
                # Anahtar yok → bu halka KULLANILAMAZ, ama zincir ölmesin. `anahtarsiz`
                # işareti, zincirin TAMAMI anahtarsızlıktan düşerse dürüst hata mesajı
                # üretilmesini sağlar ("modeller meşgul" demek yanlış teşhis olurdu).
                atla = _Retryable()
                atla.anahtarsiz = True
                raise atla from exc
            bas = time.monotonic()
            response = client.models.generate_content(
                model=model,
                contents=user,
                config=_gemini_yapilandirmasi(system, max_tokens, model),
            )
        except (genai_errors.APIError, _KodluHata) as exc:
            code = getattr(exc, "code", None)
            # Kayda giden kod: Vertex içerideki çeviriden ÖNCEKİ kodu taşır.
            kayit_kodu = getattr(exc, "asil_kod", None) or code
            if code in FALLBACK_CODES:
                atla = _Retryable()
                # Bayraklar çağıranın "sıradaki anahtar mı, sıradaki model mi"
                # kararını verir. İKİSİ de sıradaki ANAHTARI dener, ama sebepleri
                # ayrı: 429 kotadır (anahtar soğumaya alınır), 404 erişimdir
                # (soğutma yok — anahtar sağlam, o modeli görmüyor).
                atla.kota = code == 429
                # 404 bir dönem "model yok, ikinci anahtar da aynı cevabı verirdi"
                # sayılıp o modeli TÜMDEN iptal ediyordu. Varsayım ÖLÇÜMLE çürüdü
                # (2026-09-06, `scripts/kota_durum.py`): 3. anahtar
                # `gemini-2.5-flash`a 404 verirken 1. ve 2. anahtar AÇIK dönüyordu —
                # model erişimi PROJE başınadır, yani ANAHTAR başına değişir. Eski
                # kural tek bir 404'te o modeldeki kalan bütün SAĞLAM anahtarları
                # iptal ediyordu; zincirin iki halkası da aynı anahtarda 404 alınca
                # çeviri TÜMDEN duruyordu (5 anahtarın 4'ü çalışırken).
                atla.yok = code == 404
                if atla.kota:
                    # Soğuma süresi kotanın TÜRÜNDEN gelir (günlük mü dakikalık
                    # mı); tek sabit süre günlük kotada anahtarı dakikada bir
                    # boşuna denetiyordu.
                    atla.kota_sn = _kota_soguma_suresi(exc)
                    kota = kota_ayrintisi(exc)
                    sinif = {
                        "gunluk": api_durum.KOTA_GUNLUK,
                        "dakikalik": api_durum.KOTA_DAKIKALIK,
                    }.get(kota["tur"], api_durum.KOTA_BELIRSIZ)
                    _kayit(sinif, bas, code, kota=kota, soguma_sn=atla.kota_sn)
                else:
                    _kayit(api_durum.ERISIM, bas, kayit_kodu)
                # Sebep TAŞINIR: "tüm modeller meşgul" tek başına teşhis edilemez bir
                # mesajdı ve yapılandırma hatasını geçici arıza gibi gösteriyordu.
                atla.detay = f"{model} (anahtar #{indeks + 1}): {exc}"
                raise atla from exc
            if code in RETRY_CODES:
                _kayit(api_durum.KOTA_GUNLUK if getattr(exc, "gunluk_kota", False) else api_durum.GECICI,
                       bas, kayit_kodu)
                # Süre aşımı (Vertex 504) aynı modelde tekrarlanmaz: model o isteği o
                # sürede bitiremiyor; argonda 3 deneme ~15 dk ve 3 ücretli çağrıydı.
                if attempt < tekrar_sayisi - 1 and kayit_kodu != 504:
                    api_durum.canli_guncelle(son_hata=f"HTTP {kayit_kodu}")
                    time.sleep(delay)
                    delay *= 2
                    continue
                atla = _Retryable()
                # GEÇİCİ → sıradaki ANAHTAR. "Sunucu arızası, anahtar fark etmez"
                # varsayımı ölçümle çürüdü (2026-09-09): 503 tek bir anahtarda
                # çıkarken diğerleri AYNI ANDA açık dönüyor.
                atla.gecici = True
                atla.kod = kayit_kodu
                atla.detay = f"{model} (anahtar #{indeks + 1}): {exc}"
                raise atla from exc
            if kaydet and anahtar_reddi_mi(code, exc):
                # ANAHTAR reddedildi (iptal/geçersiz/izinsiz) → sıradaki ANAHTAR
                # (2026-09-18, kullanıcı kararı). Eskiden bu dal çeviriyi TÜMDEN
                # öldürüyordu: rotasyon açıkken tek bir iptal edilmiş anahtar her
                # beş bölümden birini çevrilemez kılardı, dört anahtar sağlamken.
                # 404 dersinin aynısı — arıza ANAHTARA bağlı, modele değil.
                # Soğutma YOK: kota değil. Tur tekrarı da YOK: beklemek açmaz.
                # (Claude'da 401/403 `_claude_uret`te kurulum hatası sayılır.)
                _kayit(api_durum.ANAHTAR, bas, code)
                atla = _Retryable()
                atla.anahtar_red = True
                atla.detay = (
                    f"{model} (anahtar #{indeks + 1}): anahtar reddedildi (HTTP {code})"
                )
                raise atla from exc
            _kayit(api_durum.DIGER, bas, kayit_kodu)
            raise TranslateError(f"Çeviri hatası: {exc}") from exc
        except (_Retryable, TranslateError) as exc:
            # Kendi sinyalimiz — aşağıdaki dala düşmesin. Vertex'in izin reddi
            # `_vertex_uret`te `_Retryable` olarak doğar ve buraya gelir; Gemini
            # yolunda bu dala yalnız anahtarsızlık (çağrı DEĞİL) düşer.
            if getattr(exc, "anahtar_red", False):
                _kayit(api_durum.ANAHTAR, bas, getattr(exc, "kod", None))
            raise
        except httpx.HTTPError as exc:
            # TAŞIMA katmanı: bağlantı koptu, TLS, okuma zaman aşımı. Bunlar
            # `APIError` DEĞİLDİR ve bir dönem hiçbir dala girmeyip zinciri tümden
            # öldürüyordu — bölüm çevrilmiyor, kullanıcı ham bir istisna görüyordu.
            # Ölçülen vaka (2026-09-02): `gemini-3.6-flash` 81 sn sonra
            # `RemoteProtocolError`. Sunucu tarafı 503 ile aynı sınıf arızadır
            # (geçici, anahtar fark etmez) → aynı muamele: geri-çekilmeli tekrar,
            # sonra sıradaki model. Tek motor kaldığından bu yolun dayanıklılığı
            # artık çevirinin TAMAMININ dayanıklılığıdır.
            _kayit(api_durum.BAGLANTI, bas)
            # Okuma zaman aşımı da tekrarlanmaz (yukarıdaki 504 kuralı); kopan bağlantı tekrarlanır.
            if attempt < tekrar_sayisi - 1 and not isinstance(exc, httpx.TimeoutException):
                time.sleep(delay)
                delay *= 2
                continue
            atla = _Retryable()
            atla.gecici = True  # 503 ile aynı sınıf: sıradaki ANAHTAR denenir
            if isinstance(exc, httpx.TimeoutException):
                atla.kod = 504  # süre aşımı: havuz öteki anahtarlarda denemez
            atla.detay = f"{model} (anahtar #{indeks + 1}): {type(exc).__name__}"
            raise atla from exc
        # Yanıt geldi ama boş/engellenmiş olabilir (finish_reason PROHIBITED_CONTENT/
        # SAFETY/RECITATION → HTTP 200, metin yok). Bu deterministiktir; aynı modelde
        # tekrar denemek beyhude → sıradaki modele düş (başka model çevirebilir).
        try:
            txt = response.text or ""
        except Exception:  # bazı engellenmiş yanıtlarda .text istisna fırlatır
            txt = ""
        if txt.strip():
            giris, cikis = _token_sayilari(response)
            _kayit(api_durum.BASARI, bas, 200, giris=giris, cikis=cikis,
                   bitis=_bitis_nedeni(response))
            return response
        _kayit(api_durum.BOS, bas, 200)
        exc = _Retryable()
        exc.blocked = True
        raise exc


def _bitis_nedeni(response) -> str | None:
    """Yanıtın bitiş nedeni (STOP, length, MAX_TOKENS...): sınıra dayanan yanıt sonradan görülsün."""
    neden = getattr(response, "finish_reason", None)
    if neden is None:
        aday = (getattr(response, "candidates", None) or [None])[0]
        neden = getattr(aday, "finish_reason", None)
    return None if neden is None else str(getattr(neden, "name", neden))


def _token_sayilari(response) -> tuple[int, int]:
    """Gemini yanıtının (giriş, çıkış) tokenları; yoksa (0, 0).

    Çıkışa düşünme tokenları da eklenir: kotadan ve TPM'den onlar da düşer.
    """
    meta = getattr(response, "usage_metadata", None)
    if meta is None:
        return 0, 0

    def _sayi(ad: str) -> int:
        deger = getattr(meta, ad, None)
        return deger if isinstance(deger, int) else 0

    return (
        _sayi("prompt_token_count"),
        _sayi("candidates_token_count") + _sayi("thoughts_token_count"),
    )


def _BOS_AYRISTIRMA() -> dict:
    return {
        "translation": "",
        "detected_names": [],
        "detected_terms": {},
    }


# Yanıtta bunlardan HİÇBİRİ yoksa model ad/terim bildirimini atlamıştır (`alan_eksik`).
# "Alan var ama boş" meşrudur (bölümde yeni ad yok); "alan yok" değildir: shadow-slave
# #1021'de yanıt yalnız `translation` taşıdı ve öldürülen Dehşet'in adı sözlüğe hiç
# önerilmedi. Eski şema alanları da sayılır, onları okuyoruz.
_TERIM_ALANLARI = frozenset({"detected_names", "detected_terms",
                             "detected_guilds", "detected_places"})


def _parse_response(raw: str | None) -> dict:
    if not raw:
        return _BOS_AYRISTIRMA()
    text = raw.strip()
    # Bazı modeller JSON'u ```json ... ``` çitiyle sarar; temizle.
    if text.startswith("```"):
        text = text.strip("`")
        if text[:4].lower() == "json":
            text = text[4:]
        text = text.strip()
    try:
        data = json.loads(text)
        # Eski şema (detected_guilds/detected_places) da okunur: tek "diğer özel
        # adlar" kutusuna genişletildi, ama model kimi zaman eski alan adlarını
        # üretiyor — o yanıtları düşürmek terimi sessizce kaybettirirdi.
        terimler = _esleme(data.get("detected_terms"))
        for eski in ("detected_guilds", "detected_places"):
            for kaynak, hedef in _esleme(data.get(eski)).items():
                terimler.setdefault(kaynak, hedef)
        out = {
            "translation": _ceviri_metni(data.get("translation", "")),
            "detected_names": _liste(data.get("detected_names")),
            "detected_terms": terimler,
        }
        if isinstance(data, dict) and not _TERIM_ALANLARI.intersection(data):
            out["alan_eksik"] = True
        return out
    except (json.JSONDecodeError, TypeError, AttributeError):
        out = _BOS_AYRISTIRMA()
        # RET (2026-09-28, ölçüldü): istek JSON modunda gidiyor, yani ne JSON ne
        # "translation" alanı ne [[n]] işaretçisi taşıyan yanıt bir ÇEVİRİ DEĞİLDİR —
        # modelin serbest metinle verdiği cevaptır ("birebir çevirmek yerine özetini
        # sunabilirim"). `_extract_translation` bu durumda ham metni döndürüyordu ve
        # ret önbelleğe çeviri diye yazılıyordu (vertex, shadow-slave #782/#787).
        # İşaretçili düz metin meşru kalır: hizalanabilir, yani gerçekten çeviridir.
        if '"translation"' not in text and not _ISARETCI_VAR.search(text):
            out["gecersiz"] = True
            return out
        if not any(f'"{alan}"' in text for alan in _TERIM_ALANLARI):
            out["alan_eksik"] = True
        # DİZİ biçimi (2026-10-09, vertex/gemini-3.8-flash, shadow-slave #950): model
        # "translation"ı metin yerine paragraf DİZİSİ döndürdü ve JSON bozuktu; eski kurtarma
        # dizinin içinden kuyruğa kadar her şeyi aldı, detected_terms JSON'u çeviriye sızdı.
        dizi = _dizi_cevirisi(text)
        if dizi is not None:
            out["translation"] = dizi
            out["detected_names"] = _liste(_kurtar_alan(text, "detected_names", "[", "]"))
            out["detected_terms"] = _esleme(_kurtar_alan(text, "detected_terms", "{", "}"))
            return out
        # JSON bozuk/yarım: ham basmak yerine 'translation' alanını ayıklamayı dene.
        out["translation"] = _extract_translation(text)
        return out


def _ceviri_metni(deger) -> str:
    """`translation` dizi gelirse paragrafları boş satırla birleştir ([[n]] işaretçileri içeride)."""
    if isinstance(deger, list):
        return "\n\n".join(str(x).strip() for x in deger if isinstance(x, str) and x.strip())
    return deger if isinstance(deger, str) else ""


_JSON_DIZGI = re.compile(r'"((?:\\.|[^"\\])*)"')


def _dizi_cevirisi(text: str) -> str | None:
    """Bozuk JSON'da `"translation": [ ... ]` dizisini ayıkla; dizi yoksa None."""
    m = re.search(r'"translation"\s*:\s*\[', text)
    if not m:
        return None
    son = re.search(r'\]\s*(?:,\s*"detected_|\}\s*\Z)', text[m.end():])
    govde = text[m.end():m.end() + son.start()] if son else text[m.end():]
    try:
        return _ceviri_metni(json.loads("[" + govde + "]"))
    except (json.JSONDecodeError, TypeError):
        parcalar = []
        for d in _JSON_DIZGI.finditer(govde):
            try:
                parcalar.append(json.loads('"' + d.group(1) + '"'))
            except json.JSONDecodeError:
                parcalar.append(d.group(1))
        return _ceviri_metni(parcalar)


def _kurtar_alan(text: str, ad: str, ac: str, kapa: str):
    m = re.search(r'"' + ad + r'"\s*:\s*' + re.escape(ac), text)
    if not m:
        return None
    k = text.find(kapa, m.end())
    try:
        return json.loads(ac + text[m.end():k] + kapa) if k >= 0 else None
    except json.JSONDecodeError:
        return None


_ISARETCI_VAR = re.compile(r"\[\[\d+\]\]")


def _liste(deger) -> list[str]:
    """Model bazen tek string, bazen null döndürür; her hâlde listeye indir."""
    if isinstance(deger, str):
        return [deger] if deger.strip() else []
    if not isinstance(deger, list):
        return []
    return [d for d in deger if isinstance(d, str) and d.strip()]


def _esleme(deger) -> dict[str, str]:
    """``detected_terms`` eşlemesini temizle (kaynak -> karşılık).

    Model kimi zaman sözlük yerine düz liste döndürür; o durumda karşılık
    bilinmediği için kayıt ATILIR — yanlış karşılıkla sözlüğü kirletmektense
    terimi hiç eklememek yeğdir (sözlük prompt'ta KURALdır, öneri değil).
    """
    if not isinstance(deger, dict):
        return {}
    out: dict[str, str] = {}
    for kaynak, hedef in deger.items():
        if not isinstance(kaynak, str) or not isinstance(hedef, str):
            continue
        k, h = kaynak.strip(), hedef.strip()
        if k and h:
            out[k] = h
    return out


def _extract_translation(text: str) -> str:
    """Bozuk/yarım JSON'dan çeviri metnini kurtar; olmazsa ham metni döndür."""
    match = re.search(
        r'"translation"\s*:\s*"(.*?)"\s*,\s*"detected_names"', text, re.DOTALL
    )
    if match:
        captured = match.group(1)
    else:
        match = re.search(r'"translation"\s*:\s*"(.*)$', text, re.DOTALL)
        if not match:
            return text
        # Yalnız-çeviri biçiminde (roman bağlamı) arkadan gelen anahtar yok: metni
        # sona kadar almak nesnenin kapanışını (`"}`) son paragrafa yapıştırıyordu.
        captured = re.sub(r'"\s*\}\s*$', "", match.group(1))
    try:
        return json.loads('"' + captured + '"')  # \n, \" gibi kaçışları çöz
    except json.JSONDecodeError:
        return captured.replace("\\n", "\n").replace('\\"', '"').rstrip('"')


def kural_oner(kaynak: str, eski: str, yeni: str, api_key: str | None = None, models=None) -> dict:
    """Kabul edilen paragraf düzeltmesinden kitap kuralı öner ("Bunu kural yap", 2026-12-14).

    Model önerir, `kalip_kurali.kural_dogrula` bu örnekte sınar; tutmazsa sorunla bir kez
    yeniden sorulur. Dönüş: {"kural": dict|None, "neden": str|None, "model": str|None}.
    Kayıt yapılmaz: okur onaylarsa ayrı uçla yazılır."""
    from . import ceviri_kalite
    models = models or secili_zincir()
    client_factory = _gemini_fabrikasi(api_key)
    veri = {"kaynak": kaynak, "eski": eski, "yeni": yeni}
    neden, model = None, None
    for _ in range(2):
        with api_durum.baglam(asama="kural_onerisi"):
            yanit, model = _izli_uret(client_factory, models, json.dumps(veri, ensure_ascii=False),
                                      system=kalip_kurali.KURAL_ONERI_TALIMATI, max_tokens=4096)
        try:
            cevap = ceviri_kalite.yanit_coz(yanit)
        except ceviri_kalite.KaliteHatasi:
            neden = "model çözülebilir bir yanıt vermedi"
            continue
        kural = cevap.get("kural") if isinstance(cevap, dict) else None
        if not isinstance(kural, dict):
            return {"kural": None, "neden": (cevap or {}).get("neden") or "genel bir kural çıkmadı",
                    "model": model}
        neden = kalip_kurali.kural_dogrula(kural, kaynak, eski, yeni)
        if neden is None:
            return {"kural": {k: kural.get(k) for k in ("desen", "gerekli", "yasak", "aciklama")},
                    "neden": None, "model": model}
        veri = {**veri, "onceki_deneme": kural, "sorun": neden}
    return {"kural": None, "neden": neden, "model": model}


def paragraf_onar(en_paras: list[str], tr_paras: list[str], sira: int, glossary=None,
                  kosullar=None, api_key: str | None = None, models=None,
                  book_slug: str | None = None) -> dict:
    """Okuyucunun istediği TEK paragrafın hedefli onarım önerisi (Ö4, kabul/atla).

    Çeviri yolundaki kalite katmanının aynısı (`ceviri_kalite.denetle_ve_onar`, aynı
    kabul denetimleri: sözlük ihlali, İngilizce kalıntı, yeni karşılık sapması) yalnız bu
    paragrafa uygulanır; komşu paragraflar bağlam olarak gider. Sonuç KAYDEDİLMEZ —
    okuyucu kabul ederse ayrı uçla yazılır. Seçili zincir kullanılır (ücretsiz seçim
    ücretli modele geçmez). Dönüş: {"aday": str|None, "kalan": [...], "model": ...}."""
    from . import ceviri_kalite
    if not (0 <= sira < len(en_paras)) or len(en_paras) != len(tr_paras):
        raise ValueError("Paragraf hizalı değil.")
    glossary = dict(glossary or {})
    models = models or secili_zincir()
    client_factory = _gemini_fabrikasi(api_key)
    ilgili = _relevant_glossary(glossary, en_paras[sira])
    kosul = {k: v for k, v in (kosullar or {}).items() if k in ilgili}

    onarim = paragraf_onarim_zinciri(models)

    def uret(user, system, asama, zincir=None):
        if zincir is None:  # yedek tur kendi zincirini verir
            zincir = onarim if asama == "kalite_onarimi" else models
        with api_durum.baglam(asama=asama):
            return _izli_uret(client_factory, zincir, user, system=system,
                              max_tokens=MAX_OUTPUT_TOKENS)
    yedek = yedek_zinciri(onarim)  # son tur, onarımı yapan zincirle kıyaslanır

    en, tr = [en_paras[sira]], [tr_paras[sira]]

    def kabul(yeni):
        return not (sozluk_ihlali_paragraflari(glossary, yeni, en, kosullar)
                    or ingilizce_kalinti(yeni, en, glossary))

    # denetle_ve_onar listeyi YERİNDE günceller: kopya verilir, değişmediyse öneri yok.
    calisma = list(tr)
    ozet = ceviri_kalite.denetle_ve_onar(
        calisma, en, ilgili, kosul, uret, kabul, okur=kalip_kurali.geri_bildirim(book_slug),
        yedek_uret=(lambda u, s_, a: uret(u, s_, a, yedek)) if yedek else None)
    aday = calisma[0] if calisma[0].strip() != tr[0].strip() else None
    return {"aday": aday, "kalan": ozet.get("supheli") or [],
            "model": ozet.get("onarim_modeli"), "durum": ozet.get("durum")}

