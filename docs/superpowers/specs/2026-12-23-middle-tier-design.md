# Orta katman düşünen küçük model olursa

23 Aralık 2026 · Proje sahibinin [12. kararı](../../proje-sahibi/21-ertelenen-kararlar.md) için hazırlık. Kurallar, gereken yanıtlar toplanmadan yazıldı. **24 Aralık: A uygulanıyor.** 3. adım (ön kayıt notu) 2. adımdan önce yapıldı ki not sonuçları görmeden yazılmış olsun.

## Katmanlar

| Katman | Bugün | A seçilirse |
| :--- | :--- | :--- |
| `small` | `gemma-4-31b`, düşünmeden, 256 token | aynı |
| `medium` | `qwen3.8-flash-next`, düşünmeden, 256 token | **`gemma-4-31b`, düşünerek, 4.096 token** |
| `large` | `glm-5.3`, düşünerek, 4.096 token | aynı |

Değişmeyenler: sorular, altınlar, puanlayıcı, trafik ağırlıkları, `PREREG.md` §1 ölçütleri, B1'in iki satırı, test bölümü. `PREREG.md` §2'ye test açılmadan tarihli bir not eklenir.

## Yanıtlar

- Gereken yeni yanıt: düşünen küçük modelin 1.750 train ve val sorusunda soru başına üç yanıtı. İlk yanıtlardan sonraki ikisi `configs/experiments/routebench-v1-draft4-numfix2-thinking-small-r3.yaml` ile alındı.
- **Toplama 24 Aralık'ta bitti.** 5.250 yanıtın hepsi depoda. `l1_inputs check-store` tablo planının istediği 13.580 yanıtı da buldu, ortak özetleri `551ac1ea82630da47302f617ee06d2f8c2674e0df8e006e2d8b354df6c349c75`. Plandaki `TODO` değerleri karardan sonra bununla dolar. Puan ve etiket hesaplanmadı.
- Depo anahtarı isteğin içeriğinden hesaplandığı için aynı yanıtlar `medium` katmanının yanıtı olarak da bulunur. Tekrar toplamak gerekmez. Bir test üç tekrarın anahtarlarını karşılaştırıyor, 272 gerçek soruda da denendi.

## Etiketler

Kural aynı: üç yanıtın en az ikisi doğruysa katman yeterli, etiket en ucuz yeterli katman, hiçbiri yetmezse çözülemez. Etiketleri `scripts/trainval_labels.py` depodaki yanıtlardan üretir ve yeni bir klasöre yazar, eskiler durur. Bugünkü katmanlarla denendi: yayımlanmış 1.358 etiketin hepsini verdi, 392 karşılaştırma sorusunu yine yargıca bıraktı.

## Politikalar

Ayarların hiçbiri val'e bakılarak seçilmez. Her politika bugünkü yöntemiyle, yeni katmanlarla yeniden kurulur:

| Politika | Ne yapılır |
| :--- | :--- |
| B3c, iki aşamalı | Küçük modelin yetip yetmediğini tahmin eden ilk aşama aynı kalır, çünkü `small` değişmedi. Orta–büyük ayrımını yapan ikinci aşama yeni etiketlerle, aynı ayarlarla eğitilir. Aday araması tekrarlanmaz: hedefi yalnızca ilk aşamaydı |
| B3b ve tek aşamalı doğrusal model | Aynı ayarlarla, yeni etiketlerle eğitilir |
| Anahtar kelime kuralı | Eşikleri train'de yeniden seçilir |
| Görev türü kuralı | Aynı kural: her türde, train ortalaması B1'in en çok 3 puan gerisindeki en ucuz katman |
| B4, cascade | Sıcaklıklar ve eşik train'de aynı yöntemle yeniden bulunur. Orta basamağın güveni yalnızca cevabın token'larından hesaplanır |
| Oracle, rastgele karşılıklar | Tanımları aynı |

**Cascade'in güveni.** Kayıtlı olasılıklar düşünme token'larını da içeriyor. Cevap, düşünmeyi kapatan son işaretten sonra başlıyor: `gemma-4-31b` için `<channel|>`, `glm-5.3` için `</think>`. Güven bu işaretten sonraki token'lardan hesaplanır, işaret yoksa hepsinden. Düşünürken kesilen yanıtın cevabı yoktur, güveni 0 sayılır ve soru bir üst katmana gider. Toplanan ilk yanıtlarda bu ayrım eksiksiz: kesilen 11 yanıtın hepsi boş, öteki 1.347 yanıtın hepsinde tam bir işaret var. Üç tekrarda ve karşılaştırma sorularında da öyle: kesilen 35 yanıt boş, öteki 5.215 yanıtta tam bir işaret var. Kural simülatörde ve ağ geçidinde aynı fonksiyonda (`extract_logprob_confidence`); bugünkü katmanlarda hiçbir sayıyı değiştirmedi.

## Okuma

1. Tablolar bir kez üretilir. Val'e bakıp politika, eşik ya da ayar değiştirilmez.
2. RQ1'in iki ölçütü yine B1'e göre okunur.
3. **İkinci karşılaştırma "hep orta" ile yapılır.** Düşünen küçük model artık bir katman olduğu için her politikanın onunla eşleştirilmiş farkı da tabloda durur (`policy_minus_small_on`), maliyet oranı rapora yazılır. Bir yönlendirici yalnızca ondan ucuzsa ve kaybı 3 puanı aşmıyorsa işe yarıyor sayılır.
4. Bugünkü katmanlarla çıkan tablolar silinmez. Raporda "önceki katman tanımı" olarak yan yana verilir.

## Teste etkisi

`routebench-v1-test-think` deneyinin `medium` ayarı değişir. Çağrı sayısı aynı kalır (10.584). Kayıtlı yanıtların süresinden hesaplanan tahmin: tek sırada 43,6 saat yerine yaklaşık 61, iki sırada 22 yerine 31 saat. Ağırlıklı token 5,4 milyondan yaklaşık 6,7 milyona çıkar. İkisi de [takvimdeki](../../runbooks/rq1-test-kosusu.md) dört güne ve günlük 10 milyonluk kotaya sığıyor.

RQ4 pilotu bugünkü katmanlarla kalır, çünkü ilk adımda düşünmek üç modelde de ajan puanını artırmıyor ([rapor](../../reports/olcumler/2026-12-23-1.3-dusunme-kipi/README.md), bölüm 3).

## Hazır olanlar

| Parça | Dosya |
| :--- | :--- |
| Katman kaydı | [`configs/models-thinking-middle.yaml`](../../../configs/models-thinking-middle.yaml) |
| Koşu ayarları | [`configs/experiments/routebench-v1-draft4-thinking-middle.yaml`](../../../configs/experiments/routebench-v1-draft4-thinking-middle.yaml) |
| Tablo planı | [`configs/reproduce/faz1-trainval-thinking-middle.yaml`](../../../configs/reproduce/faz1-trainval-thinking-middle.yaml) |
| Etiketler | [`scripts/trainval_labels.py`](../../../scripts/trainval_labels.py) |

Plan bir kez uçtan uca denendi. Küçük ve büyük modelin yanıtları gerçekti, orta katmanınkiler uydurma. Bu yüzden provanın sayıları hiçbir yerde kullanılmıyor. Prova ve ardından yapılan tarama dört eksik buldu. Hepsi düzeltildi ve teste bağlandı, hiçbiri yayımlanmış bir sayıyı değiştirmedi:

1. Etiket adımı, yargıç puanı bekleyen soruların yanıtlarını arayıp duruyordu.
2. `l1_inputs check-store`, içinde `TODO` olan bir planda hata veriyordu. Test günü kılavuzu da bu komuta dayanıyor.
3. Maliyet oranı görünümü orta katmanı büyük model kadar pahalı sayıyordu. Artık yanıtı yazan modele bakıyor.
4. Yargıcın kör sayfası, `small` adıyla toplanmış yanıtları orta katmana yazamıyordu.

## Karardan sonra

A seçilirse, bu sırayla:

1. `check-store` ile üç yanıtın da tam olduğunu denetle, plandaki `TODO` değerlerini doldur.
2. Planı bir kez koş. Tablolar yeni bir rapor klasörüne girer, eski raporlara "önceki katman tanımı" notu düşülür.
3. `PREREG.md` §2'ye tarihli notu yaz.
4. Test boyutunu ve güç hesabını yeni etiketlerle yinele. 21 numaralı dosyadaki 1. kararın geçme olasılıkları bugünkü katmanlara ait.
5. Yargıcın sayfasını yeni koşu ayarları ve yeni katman kaydıyla hazırla (`--config`, `--models`). Okuyacağı yanıt sayısı değişmez: 3.528. Puanlar etiketlere `trainval_labels --score-overrides` ile girer.
6. Test günü dosyalarını değiştir: `routebench-v1-test-think.yaml` (katman kaydı ve `medium` ayarı), `faz1-test.yaml` (katman kaydı, train yanıtlarının deneyi, etiket dosyası, `--models`), [kılavuzdaki](../../runbooks/rq1-test-kosusu.md) süreler ve kopyalanan etiket klasörü. Val'in test yerine geçtiği provayı bu dosyalarla yinele.
7. Ağ geçidinin varsayılan katman kaydını yeni dosyaya çevir, yönlendiriciyi yeniden dışa aktar. `configs/models.yaml` eski deneyler için durur.
8. T02'yi yalnızca B3c için, yeni katmanlarla bir kez yinele: 239 val sorusu gerçek ağ geçidinden geçer. T02 simülatörün doğru hesapladığını bugünkü katmanlarla gösterdi, ama düşünen orta katman ağ geçidinde gerçek yanıtlarla hiç denenmedi. `t02_online.py` buna hazır: aynı modeli kullanan iki katmanı isteğin düşünme ayarından ayırıyor. 244 val sorusunda, üç politikayla ve sahte sunucuya karşı denendi, 732 isteğin hepsi beklenen gövdeyle gitti. Canlı koşudan önce betikteki sabitler yenilenmeli: yönlendirici dosyası ve özeti, soru sayısı (239), cascade eşiği ve sıcaklıkları, yeni katman kaydı, çıktı klasörü.

**Durum (25 Aralık).** Adımların hepsi yapıldı. Tablolar ve güç hesabı [raporda](../../reports/olcumler/2026-12-24-1.4-orta-katman/README.md). Yargıcın sayfası 3.528 yanıtla hazır, yargıca çağrı yapılmadı. Test günü provası val sorularıyla yinelendi: yedi CSV dosyası yayımlanan tablolarla bayt bayt aynı, toplayıcı 2.763 yanıtın hepsini depoda buldu. 8. adım da bitti: yönlendirme doğru çalıştı, ama ±3 uyum ölçütü 0,18 puanla tutmadı ([rapor](../../reports/olcumler/2026-12-25-1.7-t02-orta-katman/README.md)).

## Bu belge yazılırken bilinenler

- Tek yanıtla: düşünen küçük modelin train ve val puanı 88,44, B1'inki 87,57.
- Tek yanıtlık bir ön hesapta görev türü kuralı yeni katmanlarla val'de yine 89,23 puan alıyor ve maliyeti B1'in %37'sinden %5'ine iniyor (ağırlıklı).
- B3c, B3b ve cascade'in yeni katmanlardaki sonucu bilinmiyor.
