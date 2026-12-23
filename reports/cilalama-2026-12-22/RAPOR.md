# Türkçe cilalama: ne daha iyi yapılabilir? (2026-12-22)

**Sonuç: bugünkü cilalama cilasız metinden iyi bulundu (üç kitap); talimat kalsın.** Denenen iki doğrulama adımından yenisi,
iyi değişiklikleri çok daha az geri alıyor ama doğrulamasız cilalamaya katkısı küçük. Parça yaması bugünkü yöntemi geçemedi.
Cilalama modeli ayrı seçilebilir yapıldı (`cilalama_modeli`). 2026-12-22'de canlıda açıldı, model Sonnet 5.6 (abonelik).

## Bugünkü durum
- `core/ceviri_cilala.py`: tek istekle bütün bölüm yeniden yazdırılır, sonra kod boy, ad, sözlük, İngilizce kalıntı denetler.
  Ardından gelen kalite denetimi açıksa cilalama öncesi metni de alır ve kaybolan anlamı arar. Boşluk akıcılıkta:
  cilalı paragraf eskisinden kötü okunuyorsa onu geri alan adım yok.
- Bu çalışmadan önce ayrı model ayarı yoktu, cilalama çeviri zincirini kullanıyordu.

## Dış kaynak
[MELT, WMT 2026](https://aclanthology.org/2026.wmt-main.25.pdf) (30 sayfanın ilk 9'u okundu): bul, düzelt, doğrula, geçmezse geri al. Beş
dilde kazancın en çok doğrulamadan geldiğini, tekrar tekrar yeniden yazmanın aşırı düzeltmeye yol açabildiğini bildiriyor.
Türkçe ve roman metni içermiyor.

## Deney
- Shadow Slave 2217 (Gemma, G), 2218-2219 (Opus, O), aynı iki bölüm Neon (N): 5 çeviri, 222 paragraf. Kalite denetimi öncesi metin.
- T: cilasız. B: bugünkü talimat. C: parça yaması + doğrulama. D: B + doğrulama. Düzelten ve doğrulayan: Sonnet 5.6 (abonelik).
- Uygulamanın sözlük/ad/kalıntı denetimleri koşulmadı, yalnız boy denetimi (B) uygulandı.
- Hakemler: Opus 5.6 ve Gemini 4 Neon; X/Y sırası rastgele, kollar gizli. Yalnız değişen paragraflar soruldu.
- D ayrıca yargılanmadı: B:T kararlarının doğrulamadan geçen altkümesidir. Doğrulayıcı hakem kararlarını görmedi.

| Kazanan-kaybeden (cilasıza karşı) | Değişen | Akıcılık, Opus | Akıcılık, Neon | Anlam, Opus | Anlam, Neon |
|---|---:|---|---|---|---|
| B, bugünkü | 62 | 50-8 | 48-4 | 15-2 | 23-2 |
| D, bugünkü + doğrulama | 45 | 41-2 | 41-0 | 12-2 | 19-1 |
| C, parça yaması | 44 | 43-1 | 40-1 | 10-6 | 12-3 |

- C:B doğrudan (Opus hakem, 71 çift): akıcılık 33-31, anlam 6-18. Bu yüzden C önerilmiyor.
- Doğrulama 17 değişikliği reddetti. Bunlar net kazançtı: akıcılık Opus hakem 9-6, Neon 7-4; anlam 3-0, 4-1. Yani doğrulama
  kayıpları azaltır (akıcılıkta 8 -> 2 ve 4 -> 0), toplam kazancı artırdığı gösterilmedi.
- Doğrulayan da düzelten de Sonnet 5.6: ayrı istek, ama bağımsız model değil. Opus hakemin anlam kaybı dediği iki paragrafı (N18/2, N18/8)
  ve bir kötüleşmeyi (O18/0, "felaket saçan savaş") kabul etti. Denetçi, kabul edilen 45 değişiklikte ağır anlam hatası bulmadı.

Çeviriyi yapana göre akıcılık (Opus hakem), B -> D: Gemma 27-1 -> 24-1; Neon 14-2 -> 10-0; Opus 9-5 -> 7-1.
Cilalama Gemma metninde 54 paragrafın 29'unu, Opus'ta 84'ün 17'sini, Neon'da 84'ün 16'sını değiştirdi.

Neon kendi metnini cilalayınca (84 paragrafın 32'si değişti): cilasıza karşı akıcılık 19-6, anlam 3-2;
Sonnet cilasına karşı akıcılık 10-13, anlam 4-5. Aralarında fark gösterilemedi; Neon iki kat çok yere dokundu.

Süre (bilgisayarda): cilalama 31-40 sn, doğrulama 10-22 sn. Çıktı ortalama 5.800 + 2.000 token. Limit yüzdesi ölçülmedi.

## İyi değişikliği geri almayan doğrulama (ikinci deney)
Eski doğrulama iki nedenle iyi değişikliği geri alıyordu: "belirgin daha iyi değilse reddet" ölçütü ve bütün paragrafı geri alması.
Yeni biçim (`cumle.py`, `W2`): Sonnet eski ve yeni cümleyi kör (X/Y) karşılaştırır; yalnız eskisini seçtiği cümle geri alınır, eşitse yeni kalır.

Geliştirme (ilk deneyin 62 paragrafı, Opus hakem): dört seçenek denendi (iki talimat, Sonnet ya da Opus), W2 + Sonnet seçildi.
Geri alınan 17 -> 9; akıcılıkta aslında iyi olan 9 -> 1; yakalanan kötüleşme 6/8 -> 6/8. Seçim bu veriyle yapıldığı için iyimserdir.

Sınama (görülmemiş): Renegade Immortal 17-19, RSSG 1878 ve 1880; 188 paragraf, 126'sı cilalandı. Metinler kayıtlı eski çeviriler.
RSSG'de 16 paragrafta kayıtlı çeviri güncel sözlüğe uymuyordu ("Canavar İmparatoru" / sözlük "Beast Emperor"); cilalama sözlüğe
uyunca Neon hakem bunların 10'unu, Opus 6'sını kötüleşme saydı (Opus 6'sını da iyileşme). Bu ayrım sonuç görüldükten sonra yapıldı, iki sayım da veriliyor.

| Akıcılık, cilasıza karşı (iyi-kötü) | Opus, hepsi | Neon, hepsi | Opus, ad farkı hariç | Neon, ad farkı hariç |
|---|---|---|---|---|
| Doğrulamasız cilalama | 103-12 | 102-12 | 97-6 | 97-2 |
| Eski doğrulama | 91-1 | 91-0 | 86-1 | 87-0 |
| Yeni doğrulama | 101-10 | 100-10 | 95-4 | 95-0 |
| Yeni : eski, doğrudan | 11-11 | 10-11 | 10-1 | 10-0 |

Yeni doğrulama 144 değişiklik parçasının 5'ini geri aldı. Doğrulamasız cilalamaya katkısı küçük: hakem başına 2 kötüleşme
ve 2 iyileşme gitti. Kötüleşme yakalamada zayıf: Opus hakemin 12 kötüsünden 2'sini yakaladı, eskisi 11'ini (ad farkı hariç 6'da 2 ve 5).
Eskisine üstünlüğü yalnız ad farkı ayrılınca görünüyor; bütün veride ikisi başa baş. Bedeli bölüm başına bir istek, 14-19 sn.

## Öneri
1. Cilalamayı doğrulamasız, ayrı seçilen modelle (Sonnet 5.6) kullanmak. Canlı kodda doğrulama yok; yalnız sözlük, ad, boy, kalıntı denetimi geri alır.
2. Doğrulama şimdilik eklenmesin: yenisi az yakalıyor, eskisi iyi değişikliği de geri alıyor.
   Opus çevirisinde cilalamanın kazancı küçük ve belirsiz (ilk deney 9-5); ikinci deneyin girdileri bugünkü modellerin çevirisi değil.
3. Kalite denetimi açıkken son metin üzerinde kıyas ve kullanıcının kör okuması hâlâ yapılmadı.

## Sınırlar
C ile D doğrudan kıyaslanmadı; C:B kıyasını yalnız Opus hakem yaptı ve orada yalnız C doğrulanmıştı. Hakemler anlamda 106 çiftin 77'sinde uyuştu.
İlk deney tek kitap, art arda üç bölüm; ikinci deney iki kitap, beş bölüm; kol başına tek örnek. Paragraflar bağımsız değil. Hakemler insan değil; Opus hakem, Sonnet
düzelticiyle aynı ailedendir. Kalite denetimi kapalıydı: son metindeki etki ölçülmedi. İki hakem akıcılıkta 106 çiftin 86'sında aynı kararı verdi.

Ham veri (`ham/`) roman metni içerir, git'e eklenmez. Sayımlar: `ozet.py`, `ozet_d.py`, `dogrula_b.py`.
Betikler `ham/` içeriğini kendi klasörlerinde arar. Neon'un kendi cilası (E kolu) satır içi betikle ölçüldü; yanıtlar `ham/ecN*.json`, `ham/y_HE.json`.
