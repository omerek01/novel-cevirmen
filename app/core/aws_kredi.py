"""AWS kredisi göstergesi: kalan ücretsiz plan kredisini AWS'nin KENDİ API'sinden okur.

Bedrock'taki Gemma çevirileri ve sunucunun kendisi (EC2) aynı krediden harcar; rakam
AWS'nin ölçümüdür, tahmin değil. AWS bu rakamı günde birkaç kez günceller: çeviriden
hemen sonra düşmeyebilir. Anahtar `novellink-bedrock` IAM kullanıcısınındır; izni yalnız
Bedrock çağrısı ve `freetier:GetAccountPlanState`.

boto3 yerine elle SigV4: tek bir çağrı için büyük bir bağımlılık eklemeye değmez.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import time
from datetime import datetime, timezone

import httpx

ANAHTAR_ID_ENV = "AWS_KREDI_ANAHTAR_ID"
GIZLI_ENV = "AWS_KREDI_GIZLI_ANAHTAR"
_HOST = "freetier.us-east-1.api.aws"
_ONBELLEK_SN = 600  # her ayar açılışında AWS'ye gitmesin; rakam zaten seyrek değişiyor
_son: tuple[float, dict] | None = None


def _hmac(anahtar: bytes, metin: str) -> bytes:
    return hmac.new(anahtar, metin.encode(), hashlib.sha256).digest()


def imzali_basliklar(anahtar_id: str, gizli: str, host: str, bolge: str, servis: str,
                     basliklar: dict, govde: bytes, amz_tarih: str) -> dict:
    """AWS SigV4 imzası, `POST /` ve boş sorgu için. `basliklar` küçük harfli olmalı."""
    b = {**basliklar, "host": host, "x-amz-date": amz_tarih}
    imzali = ";".join(sorted(b))
    kanonik = "\n".join(["POST", "/", "", "".join(f"{k}:{b[k]}\n" for k in sorted(b)),
                         imzali, hashlib.sha256(govde).hexdigest()])
    kapsam = f"{amz_tarih[:8]}/{bolge}/{servis}/aws4_request"
    imzalanacak = "\n".join(["AWS4-HMAC-SHA256", amz_tarih, kapsam,
                             hashlib.sha256(kanonik.encode()).hexdigest()])
    k = _hmac(("AWS4" + gizli).encode(), amz_tarih[:8])
    for parca in (bolge, servis, "aws4_request"):
        k = _hmac(k, parca)
    imza = hmac.new(k, imzalanacak.encode(), hashlib.sha256).hexdigest()
    return {**b, "authorization": f"AWS4-HMAC-SHA256 Credential={anahtar_id}/{kapsam}, "
                                  f"SignedHeaders={imzali}, Signature={imza}"}


def durum() -> dict:
    """{kalan, bitis, plan}; anahtar tanımsızsa {yok: True}; okunamazsa {hata}."""
    global _son
    anahtar_id, gizli = os.environ.get(ANAHTAR_ID_ENV), os.environ.get(GIZLI_ENV)
    if not (anahtar_id and gizli):
        return {"yok": True}
    if _son and time.time() - _son[0] < _ONBELLEK_SN:
        return _son[1]
    govde = b"{}"
    basliklar = imzali_basliklar(
        anahtar_id, gizli, _HOST, "us-east-1", "freetier",
        {"content-type": "application/x-amz-json-1.0",
         "x-amz-target": "AWSFreeTierService.GetAccountPlanState"},
        govde, datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    try:
        r = httpx.post(f"https://{_HOST}/", headers=basliklar, content=govde, timeout=10)
    except httpx.HTTPError as e:
        return {"hata": f"AWS'ye ulaşılamadı ({type(e).__name__})"}
    if r.status_code != 200:
        return {"hata": f"AWS HTTP {r.status_code}: {r.text[:120]}"}
    d = r.json()
    bitis = d.get("accountPlanExpirationDate")  # JSON 1.0 protokolünde zaman epoch saniyesi
    if isinstance(bitis, (int, float)):
        bitis = datetime.fromtimestamp(bitis, timezone.utc).date().isoformat()
    veri = {"kalan": (d.get("accountPlanRemainingCredits") or {}).get("amount"),
            "bitis": str(bitis)[:10] if bitis else None,
            "plan": d.get("accountPlanType")}
    _son = (time.time(), veri)
    return veri
