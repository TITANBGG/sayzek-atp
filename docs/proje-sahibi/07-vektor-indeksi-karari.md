# 07 — ADR-002: Önbellek İçin Vektör İndeksi

> **Durum (`2026-12-04`):** Seçenekler ve ölçümler hazır. Faz 2.2 (önbellek çekirdeği) bu karar olmadan başlayamaz. Acil değil; Faz 2 başlangıcı 27 Şubat.

## Ne seçiyoruz
Önbellek her istekte sorgunun embedding'ini (EVREN `qwen3-embedding-8b`, **4096 boyut**, `2026-12-04`'te tek çağrıyla doğrulandı) daha önce yanıtlanmış sorguların embedding'leriyle karşılaştırıp en yakınını bulacak. Bu aramayı yapan parçaya "vektör indeksi" deniyor.

Seçimi kolaylaştıran iki gerçek:
1. **Arama küçük bir kümede yapılıyor.** ADR-006 gereği bir kayıt yalnızca aynı kiracı + kullanıcı/rol + sistem promptu + parametreler + model revizyonu için geçerli. Arama her seferinde bu "kapsam" içindeki birkaç yüz–birkaç bin kayıtta yapılır; milyonlarca vektör yok.
2. **Asıl gecikme embedding'de.** Embedding çağrısının bütçesi `730 ms` (ADR-003). Arama birkaç milisaniye sürerse fark edilmez.

Bu yüzden "yaklaşık arama" (HNSW gibi) yapan hızlı kütüphanelere ihtiyacımız yok. Üstelik yaklaşık arama bazen en yakın komşuyu kaçırır. Bu da RQ2'deki yanlış isabet ölçümüne indeksten gelen ikinci bir hata kaynağı ekler. **Tam (exact) arama** sonucu yalnızca embedding'e, guard'a ve eşiğe bağlı tutar.

## Ölçümler (`2026-12-04`, bu makine, Python 3.12.10, CPU)
Rastgele birim vektörler, sorgu başına en yakın 1 komşu, 200 tekrar.

| Yöntem | Kapsamdaki kayıt | Bellek | P50 | P95 |
| :--- | ---: | ---: | ---: | ---: |
| numpy tam arama (4096 boyut) | 1.000 | 15,6 MiB | 0,13 ms | 0,27 ms |
| numpy tam arama (4096 boyut) | 10.000 | 156 MiB | 5,4 ms | 6,2 ms |
| numpy tam arama (4096 boyut) | 50.000 | 781 MiB | 27,4 ms | 29,2 ms |
| sqlite-vec `vec0` (4096 boyut, kapsam = partition key) | 1.000 | — | 9,1 ms | 10,1 ms |

Tek koşu, tek makine; gösterge niteliğinde. Kurulum denemesi: `sqlite-vec 0.1.9` bu Python'da uzantı olarak yüklendi; `faiss-cpu 1.16.0` kuruldu; `hnswlib` Windows/Python 3.12 için hazır paket sunmadığı için derlenemedi; `qdrant-client 1.20.0` kuruldu.

## Seçenekler

| | **A — numpy tam arama + SQLite (önerilen)** | **B — sqlite-vec** | **C — FAISS** | **D — Qdrant yerel mod** |
| :--- | :--- | :--- | :--- | :--- |
| Ne | Vektörler ve kayıt bilgileri Python'un kendi `sqlite3` dosyasında; arama kapsam içinde numpy ile | Vektör + kayıt bilgisi tek SQLite dosyasında, arama SQL ile (C uzantısı) | Facebook'un vektör kütüphanesi; kayıt bilgileri ayrıca SQLite'ta | Qdrant'ın sunucusuz, süreç içi modu |
| Yeni bağımlılık | `numpy` (1) | `sqlite-vec` (1, kendi bağımlılığı yok) | `faiss-cpu` + `numpy` + `packaging` | `qdrant-client` + 10 doğrudan bağımlılık (`grpcio`, `protobuf`, `numpy`…) |
| Arama | Tam | Tam | Tam (`IndexFlat`) veya yaklaşık (HNSW) | Tam |
| Hız (1.000 kayıt) | 0,27 ms (P95) | 10 ms (P95) | ölçmedim; tam modda numpy ile aynı mertebe beklenir | ölçmedim |
| Yaşam döngüsü (ADR-006 L1–L9: TTL, revizyon, rol, LRU, sürüm) | SQL sorgularıyla, tek dosyada | SQL ile, aynı tabloda | Ayrı SQLite + indeksle eşzamanlama gerekir | Payload filtresiyle; silme/TTL uygulama kodunda |
| Risk | Kapsam yönetimini ve kalıcılığı biz yazarız (~200 satır) | Sürüm `0.1.x` (1.0 öncesi, API değişebilir); bazı Python kurulumlarında uzantı yükleme kapalı | İki ayrı depo (indeks + SQLite) tutarlı tutulmalı; büyük ikili paket | Ağır bağımlılık ağacı; bu ölçekte getirisi yok |
| Faz 2 kesme listesi | "Alternatif backend kıyaslaması" kesilse de kayıp yok | — | — | — |

**Önerim: A.**
- Ölçeğimizde en hızlısı ve tek bağımlılıkla geliyor.
- Arama tam olduğu için RQ2 ölçümüne gürültü eklemiyor.
- Yaşam döngüsü kurallarının hepsi standart SQLite ile, fazladan bir şey kurmadan yazılabiliyor.
- Sonuçta gerçekten bir kapsamda 50.000 kaydı aşan bir yük görürsek (29 ms, bütçenin %4'ü) aynı arayüzün arkasına FAISS konabilir. Bu durumda ADR-002 yeniden açılır.

B de makul bir ikinci seçenek: daha az kod gerektiriyor ama 1.0 öncesi bir sürüme bağlanıyoruz. C ve D bu ölçekte gereksiz karmaşıklık getiriyor.

## Senden şunu yapmanı istiyorum
Birini işaretle (ya da bana yaz):
- [ ] **A** — numpy tam arama + SQLite **(önerilen)**
- [ ] **B** — sqlite-vec
- [ ] **C** — FAISS
- [ ] **D** — Qdrant yerel mod

Seçimini söylediğinde ADR-002'yi `Kabul Edildi` yaparım, bağımlılığı `pyproject.toml`'a gerekçesiyle eklerim ve Faz 2.2'ye hazır olur.
