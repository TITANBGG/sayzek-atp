# Hata taksonomisi: kod kitabı (Faz 3.2)

**Tarih:** 24 Aralık 2026 · **Durum:** taslak. Test bölümü açılmadan önce yazıldı. Kodlar yalnızca eğitim bölümündeki kayıtlı yanıtlara bakılarak seçildi.

## Amaç
Tezde "sistem nerede ve neden yanılıyor?" sorusunu 50 yanlış yanıtla cevaplamak. Yanlış, resmî puanlayıcının geçer saymadığı yanıttır. Bu yanıtların bir kısmı aslında doğrudur; bu yüzden kodlar iki gruba ayrılır: **model** hatası ve **ölçüm** hatası.

## Kodlar
Her örneğe **tek** kod verilir. Tabloyu yukarıdan aşağı oku, uyan ilk kodu yaz.

| Kod | Grup | Ne zaman? | Örnek |
| :--- | :--- | :--- | :--- |
| `kesik` | model | Yanıt boş ya da token sınırında yarım kalmış | Uzun açıklama sonuca varmadan bitiyor |
| `altin` | ölçüm | Doğru yanıt anahtarı yanlış ya da soruyu eksik cevaplıyor | Soru iki şey soruyor, anahtarda biri var |
| `belirsiz` | ölçüm | Soru birden çok makul cevaba açık, modelinki de bunlardan biri | "İade edilmedi ama idare eder" nötr mü, olumsuz mu? |
| `puanlayici` | ölçüm | Yanıt doğru ve istenen biçimde; puanlayıcı ek, unvan ya da yazım farkı yüzünden reddetmiş | Anahtar "parça bedelinin", yanıt "Parça bedeli" |
| `bicim` | model | Bilgi doğru ama açık bir biçim kuralı çiğnenmiş | "Cümle kurma" denmiş, model cümle kurmuş |
| `sayi` | model | Sayısal sonuç yanlış | Fire oranı uygulanmamış, işlem hatası |
| `sinif` | model | Seçilen etiket metne açıkça uymuyor | Reddedilen talebe "Onay" demiş |
| `bilgi` | model | Metinden yanlış ya da eksik bilgi almış | Başka bir kişinin adını vermiş |
| `arac` | model | Yanlış ya da eksik araç, yanlış sıra | Önce sorgulaması gereken yerde iptal etmiş |
| `arguman` | model | Araç doğru, argümanı yanlış ya da uydurma | Başlangıç durumunda olmayan bir kod kullanmış |
| `diger` | model | Hiçbiri uymuyor; not sütununa yaz | – |

## Kurallar
1. **Örneklem:** Yanlış yanıtlar paketlere eşit dağıtılır, her soru ailesinden en çok bir örnek alınır. Tohum sabittir. Paylar, paketlerin gerçek hata sayısıyla ağırlıklandırılır.
2. **Körlük:** Kodlayan kişi hangi modelin yanıtladığını görmez. Anahtar ayrı dosyadadır (`sheet_key.csv`), kodlama bitmeden açılmaz.
3. **Sayısal sorularda** `altin` demeden önce soruyu elle çöz.
   Deneme sonrası eklenen sınır durumları:
   - Doğru cevaba parantez içinde ya da sıfat olarak **doğru** ek bilgi konmuşsa `puanlayici`, tam cümle kurulmuşsa `bicim`.
   - Araç çağrıları anahtardakinden farklı sırada ama görev bu sırayı şart koşmuyorsa, ya da fazladan yalnızca okuyan bir çağrı varsa `belirsiz`.
   - Tek fark serbest metin argümanı (ör. bildirim mesajı) ya da yazım farkıysa `puanlayici`; kod, tutar ya da kimlik farklıysa `arguman`.
4. **Kaynağı değiştirmez:** `altin` ya da `puanlayici` kodu puanı düzeltmez. Resmî puanlar aynı kalır; bulgu tezde sınırlama olarak yazılır.
5. **Nihai örneklem** son sistemin test yanıtlarından, RQ1 sonuçları açıklandıktan sonra çekilir. Araç bugün yalnızca eğitim bölümünü okur, o adım için genişletilmesi gerekir. O ana kadar kod eklenebilir, sonrasında liste değişmez.
6. **İki kişi:** İkinci kişi aynı sayfayı bağımsız doldurursa Cohen `κ` raporlanır. Tek kişi kodladıysa bu açıkça yazılır.
7. 50 örnek, tür sırasını kabaca gösterir. Küçük farklar yorumlanmaz.

## Deneme
Eğitim bölümünde 50 örnekle [denendi](reports/olcumler/2026-12-24-3.2-hata-taksonomisi/README.md).

## Kullanım
```text
uv run python -m scripts.error_taxonomy sample --out-dir runs/hata-taksonomisi-egitim
uv run python -m scripts.error_taxonomy tally --sheet-dir runs/hata-taksonomisi-egitim
```
