# Kapsam ve Proje Sahibi Karar Notu

- **Devir Tarihi (K1):** `2026-12-03` *(Mentor süreci tamamen proje sahibine devretmiştir; tüm kapsam, tasarım ve `PREREG.md` kararları proje sahibi yetkisindedir.)*
- **Karar Merci / Rol:** Proje Sahibi *(önceki "Mentor / Kurum" sütunu K1 ile devredildi)*
- **Katılımcılar / Roller:** Proje Sahibi; Bağımsız Değerlendiriciler `D1` ve `D2` *(yalnızca kodlarla anılır; dosyalara gerçek isim girmez)*
- **Durum:** `Taslak — K1–K10 işlendi; 0.1 ve 1.2 insan doğrulaması için değerlendirici yayın onayı ve etiketleme kapasitesi bekleniyor`

## Proje Sahibinin Kararları (2026-12-03)

| # | Konu | Karar |
| :--- | :--- | :--- |
| **K1** | Yetki Devri | Mentor 2026-12-03 itibarıyla süreci tamamen proje sahibine devretti; tüm kapsam ve `PREREG.md` kararları proje sahibinindir. |
| **K2** | Görev Karışımı | `5B` orantılı görev karışımı korunur; `K6` sonrası 5 paket: `250 / 200 / 200 / 150 / 100` = `900` (oransal taban plan; mutlak boyut `K3` ile). |
| **K3** | Küme Boyutu `m` ve `ICC` | Paket bazında: altın cevabı koddan hesaplanan paketlerde (sayısal) hedef `m = 8`; elle etiketlenen paketlerde (çıkarım, sınıflandırma) hedef `m = 4`. Test boyutu kuralı: `max(ICC_val, 0.25)`. |
| **K4** | Düşünme Modu | `2A` korunur: `large` (`glm-5.3`) katmanda `enable_thinking: true`, `small`/`medium` kapalı; RQ1 raporunda `B1 (düşünme kapalı)` ikincil duyarlılık olarak sunulur. |
| **K6** | Alan Paketi | 200 soruluk alan paketi (eski "Mentor alan paketi") kapsamdan çıkarıldı; kalan 5 paketin ağırlıkları yeniden normalize edildi (`PREREG.md` §3). Gerekçe: kurumsal alan verisinin kaynağı devirle ortadan kalktı; güç analizi paket sayısından bağımsızdır. |
| **K5** | Bağımsız Değerlendirme | İki bağımsız değerlendirici (`D1`, `D2`): her biri 60 çift yazar, diğerinin çiftlerini kör etiketler. Birincil `0.12` değerlendirmesi yazar–etiketleyici uyuşan çiftlerde yapılır; uyuşmayanlar dışarıda bırakılıp ayrıca raporlanır. |
| **K7** | Görev A Köken Kaydı | `D1`'in `gorev_a_cumle_ciftleri.xlsx` dosyası kullanılır. Proje sahibi aracılığıyla alınan `D1` beyanı (`2026-12-03`): çiftlerin tamamını kendisi yazdı, yapay zekâ yalnızca dosyayı düzenleme/biçimlendirme için kullanıldı. Dosyanın meta verisindeki openpyxl/LibreOffice izleri bu biçimlendirmeden kaynaklanır. Proje sahibi kararıyla yapay zekâ şüphesi bayrağı kaldırıldı; köken `data/cache_eval/incoming/PROVENANCE.md`'de SHA-256 ile kayıtlıdır. |
| **K8** | Yayın ve EVREN İzni | EVREN platformunda çıktı/benchmark yayını dahil tam kullanım izni vardır. Depo (`TITANBGG/sayzek-atp`), `TR-RouteBench` / `TR-CacheBench` veri kümeleri ve model çıktıları tamamen açık kaynak olarak yayımlanacaktır (Hugging Face dahil). Lisans: kod `Apache-2.0`, veri `CC BY 4.0` (`§3`). |
| **K9** | Kapsam Soruları 2.1–2.4 | Hazır ham veri yok (sentetik + açık kaynak); kurumsal/gizli veri yok; EVREN ve GitHub dışında ağ kısıtı yok; Hugging Face indirmeleri serbest. Proje sahibi önerilen cevapları onayladı (`2026-12-03`, `docs/proje-sahibi/02-kapsam-sorulari.md`). |
| **K10** | Faz 1.2 Taslak Üretici Model | `TR-RouteBench v1` (Faz 1.2) taslak soru üretici modeli olarak değerlendirilen 3 katmandan (`gemma-4-31b`, `qwen3.8-flash-next`, `glm-5.3`) farklı ailede olan `deepseek-v4.1-flash` seçildi (`2026-12-03`, `docs/proje-sahibi/05-faz1-veri-uretimi.md`). `ADR-010` gereği `comparison` rubrikleri uzunluğu ödüllendirmeyen atomik olgusal kontrol maddeleri olarak tasarlanıp insan kalibrasyon setinde doğrulanacaktır. |

## 1. Alan ve Veri Kaynağı
- **Seçilen alan:** Genel Türkçe kıyaslama; kurum/alan odağı yok (`K6`, 2026-12-03 — alan paketi kapsamdan çıkarıldı).
- **Hazır ham veri durumu:** Yok; tüm görev paketleri sentetik ve açık kaynak veriyle üretilir (`K9`, `2026-12-03`).
- **Kurumsal veri gizlilik sınıfı:** Yok; yalnızca sentetik ve açık veri kullanılır, kurumsal/gizli veri girmez (`K9`).

## 2. Ağ, Donanım ve Model Politikası
- **Hesaplama ortamı (Proje Sahibi Kararı, 2026-12-02 & 2026-12-03):** Yerel donanım deney/model koşusu için kullanılmaz. Birincil upstream **EVREN API** (`https://evren-llmapi.ssyz.org.tr/v1`, günlük `10M` token kotası); yedek **Kaggle 2× T4** (vLLM). Katman eşlemesi ve düşünme modu K4 uyarınca `2A` olarak korunur (`ADR-004`).
- **Kapalı ağ / Diğer harici API kısıtı:** Yok (`K9`). Upstream anahtarı yine yalnızca ortam değişkeninde tutulur.
- **Hugging Face indirme izni:** Serbest; açık ağırlıklı modeller ve araçlar indirilebilir (`K9`).
- **EVREN kullanım koşulları (çıktı/benchmark yayını, veri sınıfı):** Tam kullanım izni; çıktı ve benchmark yayını serbest (`K8`, `2026-12-03`).
- **vLLM için Linux/CUDA erişimi:** Kaggle 2× T4 notebook (yedek yol / GPU-saniye profilleme koşusu, `4A`).

## 3. Fikri Mülkiyet ve Yayın İzni
- **Kod açık kaynak (repo) yayın izni:** Açık kaynak yayımlanacak (`K8`, `2026-12-03`). Depo şu an `private`; herkese açık yapma zamanı proje sahibine aittir.
- **Lisans (`K8`, `2026-12-03`):** Kod `Apache-2.0` (`LICENSE`); `data/` altındaki veri kümeleri `CC BY 4.0` (`data/LICENSE`). Üçüncü taraf kaynaklardan türetilen veriler kendi lisanslarını korur.
- **Değerlendirici onayı:** `D1`/`D2` cümle çiftleri açık veri kümesine girecekse değerlendiricilerden yayın onayı alınır (yalnız anonim kodla, gerçek ad yazılmaz). `TODO(proje sahibi)`
- **TR-RouteBench / TR-CacheBench yayın izni:** Açık yayın (`K8`, `2026-12-03`).
- **Hugging Face benchmark / model çıktısı yayın izni:** Açık yayın (`K8`, `2026-12-03`).
- **Alan paketi yayın kısıtı:** Uygulanmaz (`K6`: alan paketi kapsamdan çıkarıldı).

## 4. İkinci Etiketleyici ve Bağımsız Değerlendirici Planı (Karar K5 — 2026-12-03)
- **Bağımsız değerlendiriciler:** İki bağımsız değerlendirici, tüm dosya ve çıktılarda yalnızca anonim kodlarıyla (**`D1`** ve **`D2`**) anılır; gerçek isim hiçbir dosyaya yazılmaz. Kurallar: yapay zekâ kullanılmaz, repoya bakılmaz, birbirleriyle konuşulmaz.
- **Faz `0.12` (ADR-009) Görev A & Görev B:**
  - **Görev A (son gün `10 Aralık`):** `D1` ve `D2` ayrı ayrı `60` çift yazar (`20` `ayni_anlam` + `40` `tuzak`; `diger` kategorisi dahil, soru çiftlerinin yarısı `?` işaretsiz).
  - **Görev B (tamamlandı `2026-12-03`, `κ = 0,923`):** Her biri diğerinin `60` çiftini tür/kategori/not gizlenmiş biçimde kör etiketler (`evet` / `hayir` / `emin_degilim`). Cohen `κ` hesaplanır; birincil `0.12` ölçümü yalnızca yazar–etiketleyici uyuşan çiftler üzerinde yapılır, uyuşmayanlar ayrıca raporlanır (`PREREG.md` §6).
- **Faz 1 Görev C (`Ocak`):** Altın cevap anahtarı kontrolü (`D1` / `D2` planlı).
- **Faz 1–2 ek etiketleme kapasitesi (haftalık saat ve `%20` / `≥ %30` CacheBench negatif kapsamı):** `TODO(proje sahibi)` *(`D1`/`D2` Faz 1 Görev C dışında düzenli haftalık saat ayırabiliyor mu, yoksa Faz 1/2'de ek kör etiketleme kapsamı proje sahibince mi tanımlanacak?)*

## 5. Tipik İstek Karışımı (Karar K2 + K6 — 2026-12-03)
*(Proje sahibi kararı `K2` uyarınca `5B` orantılı görev karışımı korunur; `K6` ile alan paketi çıkarılıp 5 paket yeniden normalize edildi; `PREREG.md` §3.)*

- **Belgeden bilgi çıkarma oranı:** **`%27,8`** (`250 / 900`)
- **Çok kaynaklı karşılaştırma oranı:** **`%22,2`** (`200 / 900`)
- **Sayısal akıl yürütme oranı:** **`%22,2`** (`200 / 900`)
- **Basit sohbet / sınıflandırma oranı:** **`%16,7`** (`150 / 900`)
- **Çok adımlı ajan görevi oranı (RQ4):** **`%11,1`** (`100 / 900`)

## 6. İmza / Onay Kaydı
- **K1–K5 karar tarihi:** `2026-12-03` (Proje Sahibi)
- **Kalan `TODO(proje sahibi)` maddelerinin onay tarihi:** `TODO(proje sahibi)` *(Tüm alanlar yanıtlanınca `docs/phases/faz-0.md` `0.1` maddesi `[x]` yapılacaktır.)*
