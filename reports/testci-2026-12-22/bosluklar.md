# Test boşlukları (2026-12-22)
Ölçüt: "mevcut takım" = varsayılan Python + Node testleri. "bozma" = kopyada satır bozuldu, eski takım yine geçti.
| Puan | Davranış | Bozulursa | Durum |
|---|---|---|---|
| 10 | Üç indirme yolu çevrilmemiş bölümü istemez | "İndir" ücretli çeviri başlatır | kapatıldı (bozma) |
| 9 | Yeniden çeviri işi: kaldığı yerden sürme, durdurma, beklerken durdurma | aynı bölüme iki kez ödeme, durdurunca harcamanın sürmesi | kapatıldı (bozma) |
| 9 | sw.js: bölüm kopyası saklama, sürüm geçişinde taşıma | çevrimdışı bölümler kaybolur | kapatıldı (bozma) |
| 8 | /media klasör dışına çıkmaz | veritabanı indirilebilir | kapatıldı (bozma) |
| 7 | İptal ucu ve birleşik kitabı eski adresinden silme | iptal çalışmaz / kitap silinmez | kapatıldı (bozma) |
| 6 | otoIndirmeTur bayat kopyayı tazeler | eski çeviri okunur | kaldı (varsayılan takım yakalamadı; tarayıcı testinde kitap sayfası yolu var) |
| 6 | server.kalip_otomatik -> translate.kural_oner (gövdesi hiç koşmuyor) | yanlış kural kaydı | kaldı |
| 6 | glossary.bekleme_karari (gövdesi hiç koşmuyor; çağıranı bulunamadı, ölü kod olabilir) | - | kaldı |
| 5 | /api/import/paste: yeni kitap / olmayan kitap dalları | metin yanlış kitaba | kaldı |
| 5 | anlam_nobeti._kuyruga, profil_cikarim.arka_planda arka plan kuyrukları | sessizce hiç çalışmaz | kaldı |
| 4 | 50 MB yükleme sınırı | bellek dolar | kaldı |
