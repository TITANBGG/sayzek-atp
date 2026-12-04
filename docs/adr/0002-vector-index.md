# ADR-002: Vektör İndeksi Seçimi (Gömülü Başla, Ölçek Gerekirse Sunucu)

## Bağlam
Faz 2'de devreye girecek Türkçe anlamsal önbellek için yaklaşık 1.000 çiftlik TR-CacheBench ve parametrik iş yükü akışları üzerinde düşük gecikmeli vektör araması yapılması gerekmektedir. Proje bir araştırma prototipidir ve Faz 0–2'de ayrı sunucu/altyapı şişkinliğinden (Redis, harici vektör DB sunucusu) kaçınılmalıdır.

## Karar
**Proje sahibi kararı (`2026-12-04`, seçenek A): numpy tam arama + stdlib `sqlite3`.**
- Kayıt bilgileri ve vektörler (float32) gömülü bir SQLite dosyasında tutulur; ayrı sunucu yok.
- Arama yalnızca ADR-006 kapsam anahtarı (kiracı + kullanıcı/rol + sistem promptu + belge + parametre hash'i + model revizyonu) içindeki kayıtlarda, numpy ile **tam (exact) kosinüs** olarak yapılır; yaklaşık (ANN) arama kullanılmaz.
- Yaşam döngüsü kuralları (ADR-006 L1–L9) SQL sorgularıyla uygulanır.
- Tek yeni çalışma zamanı bağımlılığı `numpy`'dir (`pyproject.toml`).
- **Yeniden açma koşulu:** Faz 2 iş yükünde tek bir kapsam `50.000` kaydı aşarsa veya arama P95'i `50 ms`'yi geçerse aynı arayüzün arkasında FAISS (`IndexFlat`) değerlendirilir ve bu ADR yeniden açılır. *(İlke: Gömülü bir vektör indeksi çözümü ile başlanır; yalnızca ölçek veya eşzamanlılık yetersizliği kanıtlanırsa ayrı sunucuya geçilir.)*

## Alternatifler
- **FAISS (gömülü):** Çok hızlı yerel arama ve bellek içi kontrol; meta veri filtreleme ve silme işlemleri uygulama katmanında yönetilmelidir.
- **sqlite-vec (gömülü):** Tek dosya SQLite ile kiracı/kullanıcı/revizyon filtrelemesini ve LRU/TTL yaşam döngüsünü tek işlemde kolayca birleştirir; büyük boyutlarda performans ölçülmesi gerekir.
- **Gömülü Qdrant (local mode):** Zengin payload filtreleme ve daha sonra sunucu moduna geçiş kolaylığı sunar; disk/RAM ayak izi daha yüksektir.
- **numpy tam arama + stdlib `sqlite3` (gömülü):** Kayıt bilgisi ve vektörler SQLite'ta; arama ADR-006 kapsam anahtarı içinde numpy ile tam yapılır. Tek yeni bağımlılık `numpy`.
- **hnswlib:** Windows / Python 3.12 için hazır paket yok, derleme başarısız (`2026-12-04`); elendi.
- **Harici Qdrant / Redis sunucusu:** Faz 0–2 için gereksiz operasyonel karmaşıklık (kapsam dışı).

### Ölçüm (`2026-12-04`, ağ geçidinin çalışacağı makine, Python 3.12.10, CPU, tek koşu)
- EVREN `qwen3-embedding-8b` vektör boyutu: **4096** (tek çağrıyla doğrulandı).
- numpy tam arama (rastgele birim vektörler, en yakın 1, 200 tekrar), P95: `1.000` kayıt `0,27 ms` (15,6 MiB), `10.000` kayıt `6,2 ms` (156 MiB), `50.000` kayıt `29,2 ms` (781 MiB). 1024 boyutta (MRL kırpma) `50.000` kayıt `6,6 ms`.
- `sqlite-vec 0.1.9` (`vec0`, kapsam = partition key), `1.000` kayıt, P95 `10,1 ms`. Uzantı bu Python'da yüklendi.
- Kurulum: `faiss-cpu 1.16.0` ve `qdrant-client 1.20.0` (10 doğrudan bağımlılık) kuruldu.
- Arama, embedding bütçesinin (`730 ms`, ADR-003) her durumda %5'inden azdır. Yaklaşık (ANN) arama gerekmez. Tam arama, RQ2 yanlış isabet ölçümüne indeksten kaynaklı hata eklemez.

## Sonuçlar
- Arama gecikmesi embedding bütçesinin (`730 ms`) yanında ihmal edilebilir; tam arama RQ2 ölçümüne indeksten kaynaklı hata eklemez.
- Kapsam yönetimi, kalıcılık ve yaşam döngüsü kodu (Faz 2.2–2.3) projede yazılır ve test edilir.
- Faz 2 kesme listesindeki "alternatif backend kıyaslaması" gerekmez.

## Durum
Kabul Edildi (numpy tam arama + SQLite)

## Tarih
2026-12-02 (taslak); 2026-12-04 (ölçüm ve kabul, seçenek A)

## Bağlantılar
- [docs/phases/faz-2.md](../phases/faz-2.md) (Görev 2.2)
- [ADR-003](0003-embedding-model.md)
- [ADR-006](0006-cache-key-eligibility-lifecycle.md)
- [docs/proje-sahibi/07-vektor-indeksi-karari.md](../proje-sahibi/07-vektor-indeksi-karari.md)
- [docs/reports/olcumler/2026-12-04-adr002-vektor-indeksi/](../reports/olcumler/2026-12-04-adr002-vektor-indeksi/)
