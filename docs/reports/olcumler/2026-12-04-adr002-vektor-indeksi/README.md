# ADR-002 Vektör İndeksi Ölçümü (`2026-12-04`)

- **Makine:** Ağ geçidinin çalışacağı yerel Windows makinesi, CPU; Python `3.12.10`, SQLite `3.49.1`.
- **Komutlar** (proje bağımlılıklarına eklemeden, geçici ortamda):
  - `uv run --no-project --python 3.12 --with numpy python bench_numpy_exact.py`
  - `uv run --no-project --python 3.12 --with sqlite-vec python bench_sqlite_vec.py`
- **Veri:** Rastgele vektörler (tohum `0`), sorgu = kayıtlardan biri + küçük gürültü; en yakın 1 komşu. numpy'de 200, sqlite-vec'te 50 tekrar.
- **Not:** Bu iki betik ADR-002 seçenek karşılaştırması için yazılmış tek seferlik ölçüm betikleridir; `scripts/` altında değildir ve çıktıyı `logging` ile yazar.

| Yöntem | Boyut | Kayıt | Bellek | P50 | P95 |
| :--- | ---: | ---: | ---: | ---: | ---: |
| numpy tam | 4096 | 1.000 | 15,6 MiB | 0,133 ms | 0,270 ms |
| numpy tam | 4096 | 10.000 | 156,2 MiB | 5,430 ms | 6,153 ms |
| numpy tam | 4096 | 50.000 | 781,2 MiB | 27,391 ms | 29,217 ms |
| numpy tam | 1024 | 1.000 | 3,9 MiB | 0,144 ms | 0,248 ms |
| numpy tam | 1024 | 10.000 | 39,1 MiB | 1,059 ms | 1,792 ms |
| numpy tam | 1024 | 50.000 | 195,3 MiB | 5,578 ms | 6,572 ms |
| sqlite-vec `0.1.9` `vec0` | 4096 | 1.000 / kapsam (2.000 toplam) | — | 9,09 ms | 10,05 ms |

- **Kurulum denemesi:** `faiss-cpu 1.16.0` kuruldu; `qdrant-client 1.20.0` kuruldu (10 doğrudan bağımlılık); `hnswlib` hazır paket yok, derleme başarısız.
- **Embedding boyutu:** EVREN `qwen3-embedding-8b` tek çağrıda `4096` boyut döndürdü.
- **Tekrar koşusu:** Betiklerde `print` yerine `logging` kullanılmaya başlandıktan sonra ikisi aynı gün yeniden koşuldu. Sonuçlar: sqlite-vec P95 `8,18 ms`, numpy 4096/1.000 P95 `0,178 ms`, 4096/10.000 P95 `4,655 ms`. Koşular arasındaki fark %20–35 civarında. Tablodaki değerler ilk koşudan; sıralama ve sonuç değişmiyor.
