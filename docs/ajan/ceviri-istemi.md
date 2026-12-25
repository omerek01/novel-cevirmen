# Çeviri istemi (prompt) kuralları

> `CLAUDE.md`'den ayrıldı (2026-12-26). "Aşağıda/yukarıda" denen konu bu klasördeki başka bir dosyada olabilir.

- **Sözlük prompt'ta İKİ kez geçer; sıra load-bearing**: liste başta, kısa bir "SON
  HATIRLATMA" çevrilecek METNİN ARDINDAN. Ölçülen sorun: 1500 kelimelik bölümde model
  baştaki sözlüğü unutup korunması gereken 26 adın 23'ünü Türkçeleştiriyordu (uydurma
  "Işıkölge" böyle çıktı); hatırlatma sona eklenince ihlal 4 turda da 0'a indi. Prompt'u
  yeniden düzenlerken hatırlatmayı metnin ÖNÜNE çekme — etki yakınlıktan geliyor.
- **Sözlük karşılığı prompt'ta KURALDIR, öneri değil**: model onu birebir uygular. Garip
  bir Türkçe çıktı gördüğünde ÖNCE `glossary` tablosuna bak — otomatik eklenen kayıtlar
  daima `X -> X` (İngilizce korunur, `merge_names`), farklı bir karşılık gören her satır
  ELLE eklenmiştir. Gerçek bulgu: "Lightshadow City"nin "ışık gölge şehri" çıkmasının
  sebebi model değil, `lightshadow city -> ışık gölge şehri` kaydıydı.
- **Deyimler prompt'ta AYRI ve ÖRNEKLİ madde ister**: "akıcı, birebir değil" genel
  maddesi kalıpları tutmuyor. Gerçek bulgu (bölüm 1862): `turn the tables on them` →
  "masaları onlara karşı çevirecekti". Kural artık örnekli ve modele bir ÖLÇÜT veriyor
  ("bağlamı bilmeyen biri 'bu ne demek şimdi' diyorsa birebir çevirmişsindir").
  Örnekleri silme — etki genel ifadeden değil, somut yanlış/doğru çiftlerinden geliyor.

- **Hiyerarşi basamakları küçük harfli de olsa terimdir** (`SYSTEM_INSTRUCTION`,
  HİYERARŞİ İSTİSNASI): `detected_terms` ÖLÇÜTÜ "metinde BÜYÜK HARFLE başlayarak
  adlandıran" diyordu; canavar rütbeleri kaynakta çoğunlukla küçük harfli geçiyor
  (Shadow Slave 4. bölüm: `monsters` 13 küçük / 1 büyük) ve model onları harfiyen
  cins isim sayıp hiçbirini sözlüğe yazmadı. İstisna DAR: ad bir DİZİ hâlinde
  sayılıyorsa ya da bir düzene bağlanıyorsa basamaktır; düzene bağlanmadan geçen
  sıradan cins isim girmez.
- **Türkçe ek kuralı prompt'ta TEK ve GENEL madde olmalı**: kural bir zamanlar yalnız
  SÖZLÜK maddesinin altındaydı, `CORE_TERM_HINTS` ile gelen sistem terimlerini
  (level→seviye) kapsamıyordu — "farklı bir seviyeindeydi" (doğrusu: seviyesindeydi)
  oradan çıktı. Yeni kural ekleyeceksen ek/kaynaştırma maddesinin kapsamını daraltma.
