# Beş Türkçe cümle kuralı: çeviri talimatı mı, cilalama mı? (2026-12-22)

**Sonuç: ikisinde de ölçülebilir iyileşme yok; kurallar hiçbir yere eklenmedi.** Yalnız 1. ve
4. kuralın uygulanışı sayıldı. Çeviri talimatında model bu ikisini belirgin biçimde uygulamadı.
Cilalamada 1. kuralı kısmen uyguladı ama kör hakem kurallı metni belirgin biçimde daha iyi
bulmadı. Tek bölümlük deneme olduğu için bu bir ipucudur, kanıt değil.

## Denenen kurallar

`yucezerey/turkish-anti-ai-skill`'den (MIT) uyarlandı; tam metin `deney.py` içinde
(`KURAL_CEVIRI`, `KURAL_CILA`).

1. Aynı öznenin eylemlerini "ve" yerine ulaç ekleriyle bağla.
2. Yeni ya da vurgulanan bilgiyi yüklemin önüne al.
3. Bir ismin önüne ikiden fazla iç içe yan cümle yığma.
4. Gereksiz "kendi"yi at.
5. "... şey X'ti" kalıbını çöz.

## Kurulum

- Bölüm: Shadow Slave 2213 (37 paragraf, savaş sahnesi, az diyalog), canlı DB'den salt okunur.
- Model: `openrouter/google/gemma-4-31b-it` (canlıda seçili model), temperature 1.0. 7 istek, 7'si
  de ilk denemede geldi, hepsini Parasail yanıtladı; toplam 0,027 $.
- T0 = canlının 2026-12-21'de bu bölüm için gönderdiği istem ve aldığı ham yanıt (kayıttan).
  T0b = aynı istem yeniden (gürültü ölçüsü). T1, T1b = aynı istem + beş kural (iki örnek).
- P0, P0b = T0 metnine bugünkü cilalama talimatı. P1, P1b = aynı metin, talimat + beş kural.
- Bütün yanıtlar uygulamanın kendi `translate_chapter` yolundan geçti; kalite katmanı ve ek onarım
  istekleri kapalıydı. Kolların hiçbirinde sözlük ihlali ya da İngilizce kalıntı yok.
- Hakem: üç ayrı Claude ajanı 165 paragraf çiftini paylaştı (her çifte tek hakem). X/Y sırası
  rastgele; hakemler deneyi, kolları ve kuralları bilmiyordu. Yalnız noktalama ya da harf
  büyüklüğü farkı olan paragraflar sorulmadı.

## Kurallar uygulandı mı? (kaba sayım, 1000 sözcükte)

| Kol | "ve" | ulaç | "kendi" | 25+ sözcüklü cümle | T0'dan farklı paragraf |
|---|---:|---:|---:|---:|---:|
| T0 | 27,8 | 19,2 | 7,5 | 10 | – |
| T0b | 30,3 | 26,0 | 6,5 | 8 | 32 |
| T1 | 26,9 | 23,7 | 6,5 | 11 | 33 |
| T1b | 27,2 | 26,1 | 7,6 | 6 | 32 |
| P0 | 26,3 | 21,9 | 3,3 | 8 | 23 |
| P0b | 27,3 | 21,9 | 4,4 | 9 | 23 |
| P1 | 24,4 | 26,7 | 3,3 | 8 | 22 |
| P1b | 23,1 | 33,0 | 2,2 | 8 | 27 |

- Çeviri talimatı: T1/T1b değerleri T0 ile T0b arasındaki oynamadan ayrılmıyor.
- Cilalama, 1. kural: kısmen uygulandı. T0'da aynı öznenin eylemlerini bağlayan 9 "ve"den P1
  3'ünü, P1b 5'ini ulaca çevirdi; kuralsız P0 1'ini, P0b hiçbirini (Denetçi'nin elle sayımı).
- Cilalama, 4. kural: "kendi"yi bugünkü cilalama zaten yarıya indiriyor (T0 7; P0 3, P0b 4).
  Kuralla P1 3, P1b 2; ek katkı belirsiz.
- 2. ve 3. kuralın uygulanıp uygulanmadığı ölçülmedi.

## Hakem (a kazandı / b kazandı / eşit, işaret testi p)

| Çift | Anlam | Akıcılık |
|---|---|---|
| T1:T0 (çeviri talimatı, iki örnek) | 11 / 10 / 45 (1,000) | 13 / 14 / 39 (1,000) |
| P1:P0 (cilalama, iki örnek) | 8 / 5 / 32 (0,581) | 8 / 6 / 31 (0,791) |
| T0b:T0 (gürültü ölçüsü) | 6 / 3 / 23 (0,508) | 9 / 4 / 19 (0,267) |
| P1:T0 (kurallı cilalama : cilasız, bir örnek) | 4 / 2 / 16 (0,688) | 9 / 0 / 13 (0,004) |

- P1:P0 akıcılığı örnekler arasında yön değiştiriyor: ilk örnekte 5-1, ikincide 3-5.
- Kurallı cilalamada iki kayıp görüldü: 6. paragrafta (P1) iki betimleme sadeleşti, 11.
  paragrafta (P1b) bir nitelik düştü. İkisi de tek örnekte oldu, öteki örnek korudu; kuralsız
  cilalama da benzer kayıplar verdi. Kurala bağlanamaz.
- P1:T0'daki 9-0 tek örnekten geliyor (P1b sorulmadı) ve cilalama turunun kendisine işaret ediyor
  olabilir. 2026-10-13 ölçümü aynı yöndeydi (12 bölüm, akıcılık 41-13) ama orada cilalama + kalite
  katmanı canlıyla kıyaslanmıştı, eski talimat ve başka modelle. Kuralsız cilalama cilasız metinle
  bu denemede kıyaslanmadı, yani kazancın kaynağı burada ayrışmıyor.

## Sınırlar

Tek bölüm, tek model, kol başına iki örnek; yalnız büyük bir fark görülebilirdi. 5. kural
sınanmadı: bölümün İngilizcesinde bu kalıp yok. Ona benzeyen iki Türkçe cümleden biri (12.
paragraf) hiçbir kolda değişmedi; öteki (17. paragraf) kuralsız T0b'de de, kurallı T1, T1b ve
P1b'de de değişti, yani kurala bağlanamaz. İşaret testi paragrafları bağımsız sayar, oysa aynı
çeviriden gelirler; p değerleri yol göstericidir. Hakem önceki raporlardakinden (`gemini-2.5-pro`)
farklı, sonuçlar onlarla doğrudan kıyaslanamaz. Kalite katmanı kapalıydı; canlıdaki son metin
ölçülmedi.

## Yeniden koşma

`deney.py kuru` isteksiz prova yapar. `deney.py kos --kol ... --onayli N` ücretli istek atar.
`deney.py olc` ve `topla` sayımları ve hakem özetini üretir. Ham veri ve yan yana okuma sayfası
(`ham/yanyana.html`) roman metni içerir, git'e eklenmez.
