"""AWS kredisi göstergesi: elle SigV4 ve yanıt çözümü."""
import httpx

from core import aws_kredi


def test_sigv4_aws_test_vektoruyle_ayni():
    """AWS SigV4 test takımının `post-vanilla` örneği."""
    b = aws_kredi.imzali_basliklar(
        "AKIDEXAMPLE", "wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY", "example.amazonaws.com",
        "us-east-1", "service", {}, b"", "20150830T123600Z")
    assert b["authorization"].endswith(
        "SignedHeaders=host;x-amz-date, "
        "Signature=5da7c1a2acd57cee7505fc6676e4e544621c30862966e37dddb68e92efbe5d6b")


def test_anahtar_yoksa_aws_ye_gitmez(monkeypatch):
    monkeypatch.delenv(aws_kredi.ANAHTAR_ID_ENV, raising=False)
    monkeypatch.delenv(aws_kredi.GIZLI_ENV, raising=False)
    monkeypatch.setattr(httpx, "post", lambda *a, **k: (_ for _ in ()).throw(AssertionError))
    assert aws_kredi.durum() == {"yok": True}


def test_kalan_kredi_ve_bitis_cozulur(monkeypatch):
    monkeypatch.setenv(aws_kredi.ANAHTAR_ID_ENV, "AKIDTEST")
    monkeypatch.setenv(aws_kredi.GIZLI_ENV, "gizli")
    monkeypatch.setattr(aws_kredi, "_son", None)
    giden = {}

    def sahte_post(url, headers, content, timeout):
        giden.update(headers)
        return httpx.Response(200, json={
            "accountPlanType": "FREE",
            "accountPlanRemainingCredits": {"amount": 199.750465, "unit": "USD"},
            "accountPlanExpirationDate": 1812615850.184})

    monkeypatch.setattr(httpx, "post", sahte_post)
    assert aws_kredi.durum() == {"kalan": 199.750465, "bitis": "2027-06-10", "plan": "FREE"}
    assert giden["x-amz-target"] == "AWSFreeTierService.GetAccountPlanState"
    assert "Credential=AKIDTEST/" in giden["authorization"]
