# Faz 1.4 — RQ1 tabloları, EVREN'in bugünkü modelleriyle

**Tarih:** 28 Aralık 2026. **Kapsam:** `TR-RouteBench` train ve val. Test bölümü açılmadı. Modeller ve kurallar sonuçlar hesaplanmadan yazıldı: [`PREREG.md`](../../../../PREREG.md) §8, 12. not ve [tasarım notu](../../../superpowers/specs/2026-12-28-new-models-rq1-design.md). Eski modellerin [tabloları](../2026-12-24-1.4-orta-katman/README.md) ayrı deney olarak duruyor.

**Yeni modellerle hiçbir yönlendirici iki hedefi birden val'de gösteremedi.** En yakını basit görev türü kuralı: sayısal soruları büyük modele, kalanını küçük modele gönderiyor. B1'den %41,9 ucuz ve 1,16 puan düşük, ama farkın aralığı [−1,87; 4,28] olduğu için "en fazla 3 puan kayıp" gösterilemedi.

**Maliyet hedefi testte sınırda kalacak.** Kural val'de %43,8, train'de %39,7 ucuz (embedding ücreti hariç). Hedef %40.

**Orta katman işe yaramıyor.** Düşünen küçük model uzun yazdığı için B1'den %69 pahalı ve 4,97 puan düşük. Öğrenen yönlendirici (B3c) sayısal soruların çoğunu ona gönderdiği için B1'den bile pahalı çıktı.

**Neden böyle oldu?** Büyük modelin çıktı fiyatı küçüğünkinin 13 katıydı, şimdi 1,8 katı. Pahalı bir modelden kaçınmanın kazancı küçüldü.

## 1. Bütün politikalar

239 val sorusu, 52 bağımsız bileşen. Ana sonuç, ön kayda göre soru başına üç yanıtın ortalaması. Cascade ve düşünmeyen B1 yalnızca ilk yanıtla verilir. 68 karşılaştırma sorusu hâlâ puansız.

| Politika | Puan | Çıkarım / sayısal / sınıflandırma / ajan | Maliyet (CR) | B1'e göre düşüş | AUROC |
| :--- | ---: | :--- | ---: | ---: | ---: |
| B0, hep küçük | 72,24 | 94,6 / 35,3 / 75,0 / 86,1 | 0,027 | %80,1 | — |
| Hep orta | 86,61 | 95,0 / 84,6 / 76,9 / 84,3 | 0,231 | −%69,3 | — |
| B1, hep büyük | 91,59 | 95,2 / 99,0 / 76,3 / 90,7 | 0,136 | — | — |
| B1, düşünmeden (ilk yanıt) | 80,75 | 96,9 / 52,2 / 82,7 / 94,4 | 0,060 | %55,6 | — |
| B3a, hazır RouteLLM | `TODO(ölçülecek)` | | | | |
| B3b, kNN | 78,63 | 94,6 / 57,7 / 75,0 / 86,1 | 0,077 | %43,4 | 0,759 |
| B3c, anahtar kelime kuralı | 86,00 | 95,2 / 77,1 / 77,6 / 93,5 | 0,146 | −%6,8 | 0,372 |
| B3c, tek aşamalı doğrusal model | 72,24 | 94,6 / 35,3 / 75,0 / 86,1 | 0,030 | %78,2 | 0,796 |
| B3c, iki aşamalı | 86,31 | 94,6 / 84,6 / 75,0 / 86,1 | 0,155 | −%13,4 | **0,809** |
| **Görev türü kuralı, tahminli** | **90,43** | 94,6 / 99,0 / 75,0 / 86,1 | **0,079** | **%41,9** | 0,796 |
| B4, cascade (ilk yanıt) | 81,76 | 94,6 / 68,7 / 75,0 / 86,1 | 0,110 | %18,5 | — |
| B6, oracle | 94,38 | 96,6 / 98,0 / 84,6 / 96,3 | 0,105 | %23,2 | — |

**Düşünmek büyük modele yalnızca sayısal sorularda yarıyor.** Düşünmeden çıkarımda, sınıflandırmada ve ajanda ilk yanıtın puanı daha yüksek, toplam maliyet de yarısından az. Train ve val birlikte de yön aynı: ajan 86,7 → 89,3, sınıflandırma 79,1 → 81,8, çıkarım 93,0 → 94,7, sayısal 95,5 → 54,6. Bu, "sayısalda düşünen, kalanında düşünmeyen büyük model" gibi bir seçeneği akla getiriyor. Val görüldükten sonra ortaya çıktığı için RQ1'e eklenmedi, [IDEAS.md](../../../../IDEAS.md) dosyasına yazıldı.

Maliyet 239 sorunun toplamı ve embedding ücretini içeriyor. *(Düzeltme, 28 Aralık: ilk sürümde embedding kullanan dört satırın maliyeti bu ücret olmadan yazılmıştı. Yüzdeler ve CSV dosyaları değişmedi.)* Eksi işaret, politikanın B1'den pahalı olduğunu gösterir. AUROC ilk yanıttan. B3c'nin AUROC değeri ilk kez 0,80 hedefini geçti, ama bu iyi bir yönlendirme kararı vermeye yetmiyor.

![Fiyat ile kalite. Yatayda B1'in maliyetinin yüzdesi, dikeyde B1'e göre puan farkı ve %95 güven aralığı](tablolar/quality_cost_price.svg)

GPU-saniye görünümünde kuralın düşüşü %59, B3c'ninki %80. Büyük model bir soruda ortalama 20,7, küçük model 0,3 GPU-saniye tutuyor (tahmin, [yöntemi](../2026-12-23-1.6-gpu-gorunumu/README.md)).

## 2. RQ1 ölçütü

B1 − politika farkının üst sınırı en fazla 3 puan **ve** maliyet en az %40 düşük olmalı.

| Politika | B1 − politika, üç yanıt | İlk yanıt | Kalite | Maliyet |
| :--- | :--- | :--- | :--- | :--- |
| Görev türü kuralı, tahminli | 1,16 [−1,87; 4,28] | 1,92 [−1,04; 5,01] | Gösterilemedi | Geçti |
| B3c, iki aşamalı | 5,28 [1,03; 9,58] | 5,33 [1,44; 9,38] | Kaldı | Kaldı |
| B3b, kNN | 12,96 [4,61; 21,94] | 13,44 [5,19; 22,31] | Kaldı | Geçti |

Kuralın kaybı ajan ve sınıflandırma sorularından geliyor. Train ve val birlikte bakılınca kural B1'den 0,44 puan **iyi**, yani val'deki 1,16 puanlık kayıp rastlantı olabilir.

## 3. Yönlendirici nasıl seçildi?

40 dondurulmuş aday yeni train bölümünde denendi. **Hiçbiri seçim kuralını geçmedi**: hepsi maliyet koşulunda kaldı. En iyi AUROC yine 26 numaralı adayda (0,793), o da B1'den yalnızca %25 ucuz. Önceden yazılan kurala göre 26 numaralı aday kaldı ve val'e yalnızca o girdi.

Tek uygulanabilir politika olarak cascade, görev türünün içinde de zor soruyu rastgeleden iyi ayırdı: +4,08 [0,07; 8,35] puan.

## 4. Test bölümünün gücü

[Aynı protokolle](../../../superpowers/specs/2026-12-23-test-design-design.md) 20.000 benzetim. Hücreler **yalnızca kalite ölçütünün** tutma olasılığı, üç yanıtın ortalamasıyla.

| Gerçek fark | Kural | B3c |
| :--- | ---: | ---: |
| Politika B1'den 1 puan iyi | %98 | %92 |
| B1 ile eşit | %86 | %73 |
| B1'den 1 puan kötü | %53 | %42 |

Kalitede kuralın şansı eski modellerdekinden (%75) yüksek. Asıl belirsizlik maliyette.

## 5. Ön kayıttaki hedef kuralı

`PREREG.md`, oracle'ın kazancı hedefin altında kalırsa hedefin test koşulmadan düşürülmesine izin veriyor. Bu koşul oluştu: oracle val'de yalnızca %23 ucuz. **Hedefi düşürmedim.** Oracle "sıradaki en küçük yeterli modeli" seçiyor, ama orta katman artık büyükten pahalı. Bu yüzden oracle artık en ucuz seçim değil, ve basit kural ondan daha çok tasarruf ediyor. Karar [21 numaralı dosyada](../../../proje-sahibi/21-ertelenen-kararlar.md) 15. madde olarak duruyor.

## 6. Yeniden üretim

```powershell
uv run python scripts/reproduce.py --plan configs/reproduce/faz1-trainval-models-20261228.yaml --out-dir runs/<yeni-klasör>
```

Aday araması ve güç hesabı [eski raporun](../2026-12-24-1.4-orta-katman/README.md) 6. bölümündeki komutlarla, bu planın ayar dosyalarıyla yinelenir.

Bütün sütunlar [tablolar](tablolar/policies_three_answers.csv) klasöründe. Kayıtlı yanıtların özeti: 13.580 yanıt, `8bf61cd2aef9058bbaa4f97e8115bd66d96de8dac3b7d89c47df9495a99a90c5`.

## Uyarılar

- **Büyük model soruları ve altınları yazan modelle aynı.** Puanı kayırılmış olabilir.
- **Karşılaştırma paketi hesapta yok** (trafik ağırlığının %22'si).
- **Küçük model karşılaştırma yanıtlarının %17'sini 256 tokenda kesti** (1.176 yanıtın 201'i). Orta model sayısal yanıtların %9'unu 4.096 tokenda bitiremedi (1.122 yanıtın 98'i).
- Küçük modelin sayısal puanı (35) çok düşük, bu yüzden kural fiilen "sayısalsa büyük model" demek.

## Doğrulayamadıklarım

- Ağ geçidinin canlı davranışı yeni modellerle denenmedi, tablolar kayıtlı yanıtlardan.
- EVREN'in bu modelleri test gününe kadar sunup sunmayacağı.

## Test edilmeyen varsayımlar

- Liste fiyatlarının test gününe kadar değişmemesi. Kural %40 sınırında olduğu için küçük bir fiyat değişikliği sonucu çevirebilir.
- Görev türünün gerçek kullanıcı isteklerinde de bu kadar kolay tahmin edilmesi.
