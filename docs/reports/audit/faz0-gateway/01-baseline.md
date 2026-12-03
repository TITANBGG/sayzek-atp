# Faz 0 Gateway ve Veri Hattı Denetimi — Aşama 1: Baseline

- **Tarih:** 2026-12-03
- **Branch:** `audit/faz0-gateway` (taban `main@7942e82`)
- **Kural:** Bu aşamada kaynak kod değiştirilmedi; yalnızca ölçüm yapıldı.

## 1. Ortam
| Alan | Değer |
| :--- | :--- |
| İşletim sistemi | Windows 11 Pro (`10.0.26300`), x86_64 |
| Python | `3.12.10` (uv ile yönetilen) |
| uv | `0.11.7` |
| Çekirdek bağımlılıklar | fastapi `0.165.0`, starlette `1.10.0`, uvicorn `0.55.0`, httpx `0.29.0`, pydantic `2.14.4`, pydantic-settings `2.16.3`, pyyaml `6.0.4`, duckdb `2.0.1`, pyarrow `26.0.1` |
| Test araçları | pytest `9.2.0`, pytest-asyncio `1.5.0`, pytest-cov `7.1.0`, hypothesis `6.170.27`, respx `0.23.1`, openai `3.62.2` |
| Statik analiz | ruff `0.17.6`, mypy `2.4.1` |
| İsteğe bağlı (`pilot`) | zeyrek `0.2.0`, zemberek-python `0.2.3` |

## 2. Statik kontroller (CI ile aynı komutlar)
| Kontrol | Komut | Sonuç |
| :--- | :--- | :--- |
| Lint | `ruff check src tests scripts` | PASS |
| Biçim | `ruff format --check src tests scripts` | PASS (68 dosya) |
| Tip (çekirdek, strict modüller) | `mypy src/sayzek` | PASS (29 dosya); bilgi notu: `duckdb.*` override kullanılmıyor |
| Tip (betikler) | `mypy --strict --explicit-package-bases scripts` | PASS (9 dosya) |

## 3. Test sonuçları
| Takım | Komut | Toplam | Geçti | Kaldı | Atlandı |
| :--- | :--- | ---: | ---: | ---: | ---: |
| `make test` karşılığı | `pytest -m "not contract and not pilot"` | 186 | 186 | 0 | 0 (7 seçim dışı) |
| Kontrat | `pytest tests/contract` | 6 | 6 | 0 | 0 |
| Pilot (isteğe bağlı NLP) | `pytest -m pilot` | 1 | 1 | 0 | 0 |
| Tam paket × 3 (farklı Hypothesis tohumları) | `pytest --hypothesis-seed=<rastgele>` | 193 | 193 | 0 | 0 |

- **Klasöre göre test fonksiyonu sayısı:** birim 148, altın 24, kontrat 6, güvenlik 4, özellik 3 (= 185 fonksiyon; parametrelerle 193 koşu).
- **Kararsızlık:** Üç tam koşuda sonuç değişmedi; kararsız test gözlenmedi. En yavaş test 5,2 sn (`test_optional_morph_analyzers_...`, Zemberek başlatma).
- **Uyarılar:** 21 uyarının tamamı üçüncü taraf `zemberek` paketinden (`notifyAll()` kullanımdan kalkma uyarısı); proje kodundan uyarı yok.
- **Yan etki:** Test koşuları çalışma ağacında dosya bırakmadı (`git status` temiz).

## 4. Kapsam (`make test` takımı, dal kapsamı dahil)
Toplam **%91** (3.741 satır, 1.024 dal). Kritik modüller:

| Modül | Kapsam | Test edilmeyen satırlar (özet) |
| :--- | ---: | :--- |
| `gateway/app.py` | %90 | 79, 82–84 (YAML anahtar yükleme, gömülü yedek anahtar); 98–115 (models.yaml yükleme dalları); 173–174 (SSE `usage` JSON hatası); 207–211 (lifespan kapanışı); **383–385** (akış ortasında `is_disconnected` → upstream iptali); **396–398** (`GeneratorExit`); 412 |
| `gateway/upstream.py` | %97 | 19–21 |
| `gateway/auth.py`, `errors.py` | %100 | — |
| `sim/collect.py` | %90 | **233–234** (ne `routed_model` ne `system_fingerprint` → revizyon izlenemez); 241–242; 260–268 (ISO/HTTP tarihli `Retry-After` ayrıştırma); **401–405** (03:00 kota penceresi sıfırlaması); **464–466** (`httpx.TransportError`: timeout, bağlantı reddi/sıfırlanması); **469–472** (200 yanıtında nesne olmayan JSON); **506–511** (`max_total_wait_s` aşımı); **641–645** (koşu başında kota durdurması); 850–851 |
| `store/parquet_store.py` | %98 | 138 (boş Parquet tablosu) |
| `telemetry/writer.py` | %94 | 20 |
| `telemetry/schema.py` | %95 | 20, 34–35 |
| `normalize/turkish.py` | %96 | 128, 132 |
| `scoring/metrics.py` | %96 | 78–79, 105–106 |
| `stats/*` | %91–100 | `power.py` sınır dalları |

**Ölçüm notu:** coverage `module-not-measured` uyarısı verdi (`sayzek` ölçüm başlamadan içe aktarılmış). Modül düzeyindeki satırlar eksik ölçülmüş olabilir; yüzdeler yaklaşık kabul edilmelidir.

## 5. Test edilmeyen kritik yollar (sonraki aşamalarda doğrulanacak)
Bunlar henüz **bulgu değildir**; yalnızca testsiz kod yollarıdır.
1. **Akış ortasında istemci kopması** (`app.py:383–398`): AGENTS.md "istemci koparsa upstream iptal edilir ve yarım yanıt yazılmaz" diyor; bu dal hiç çalıştırılmamış → Aşama 5.
2. **Gömülü yedek API anahtarı** (`app.py:82–83`): `SAYZEK_DEMO_API_KEY` tanımsızsa `sk-sayzek-dev-placeholder` geçerli anahtar olarak kabul ediliyor; dal testsiz → Aşama 2.
3. **Toplayıcıda ağ hataları** (`collect.py:464–466`): timeout ve bağlantı reddi/sıfırlaması yeniden deneme yolu testsiz → Aşama 3.
4. **200 + bozuk JSON** (`collect.py:469`): `response.json()` çağrısı `try` dışında; gövde JSON değilse ne olduğu test edilmemiş → Aşama 3.
5. **Kota penceresi sıfırlaması ve koşu başı kota durdurması** (`collect.py:401–405`, `641–645`) → Aşama 3.
6. **Revizyon izlenemezliği** (`collect.py:233–234`): Sert Kapı 8 için kritik; testsiz → Aşama 3.
7. **Telemetri eşzamanlı yazımı** (`writer.py`): yalnızca süreç içi `asyncio.Lock`; çok süreçli (birden fazla uvicorn worker) yazımda koruma yok → Aşama 2.

## 6. CI ile yerel ortam farkları
| # | Fark | Etki |
| :--- | :--- | :--- |
| C-1 | CI `pilot` ekini kurmuyor ve `make test-pilot` çalıştırmıyor | Morfoloji analizörü testi (`-m pilot`) CI'da **hiç koşmuyor** |
| C-2 | Kapsam eşiği (`fail_under`) yok | Kapsam düşüşü CI'ı kırmaz |
| C-3 | CI yalnız `main` push ve `main`'e PR'da tetikleniyor | `audit/faz0-gateway` branch'ine push CI koşturmaz; PR açılmalı |
| C-4 | CI Linux, yerel Windows | Satır sonu farkı `.gitattributes` ile çözülmüş; CI son koşularda yeşil |
| C-5 | CI `--frozen` kilit dosyasıyla kuruyor, yerel `make setup` kilitsiz | Yerelde bağımlılık sürümü kayabilir |
| C-6 | CI'da gitleaks sır taraması var; yerelde yalnız pre-commit kancası ile | Pre-commit kurulu değilse yerelde tarama yapılmaz |

## 7. Tekrarlanabilirlik ve test tasarımı notları
- `tests/unit/test_cache_eval_cli.py:46` yapılandırmayı **çalışma dizinine göre** (`Path("configs/cache_eval.yaml")`) okuyor; pytest depo kökü dışından çalıştırılırsa kırılır (P3 adayı).
- Ağa çıkan test yok; upstream çağrıları `respx` ve sahte sağlayıcı ile taklit ediliyor.

## 8. Doğrulanan mimari
Aşama 0 raporundaki mimari kod üzerinden doğrulandı: istek yolu `auth → upstream (geçiş) → telemetri`. Yönlendirme yok (`route_hint="passthrough[:X-Agent-Step]"`, `app.py:288`); normalleştirici ağ geçidine bağlı değil.

## 9. Aşama 1 kararı
**PASS (baseline kaydedildi).** Tüm statik kontroller ve 193 test yeşil. Ancak yeşil sonuç, §5'teki 7 kritik yol test edilmediği için güvenlik ve dayanıklılık hakkında kanıt sayılmaz.
