# 12 — TR-RouteBench train/val paketini Hugging Face'e yükle

> **Senden şunu yapmanı istiyorum:** Aşağıdaki 3 kararı işaretle, sonra paketi önce **gizli**
> olarak Hugging Face'e yükle ve kontrol et. Herkese açma kararı sende. Tahmini süre: 15–20 dk.

## Paket hazır mı?

Evet. Paket, `scripts/build_trainval_release.py` ile yerelde üretildi (EVREN'e çağrı yapılmadı):

```powershell
uv run python scripts/build_trainval_release.py --config configs/experiments/routebench-v1-draft3-trainval-think.yaml
```

Çıktı klasörü: `runs/release/tr-routebench-v1-draft3-trainval/` (git'e girmez).

| Dosya | İçerik |
| :--- | :--- |
| `items/train.jsonl`, `items/validation.jsonl` | `1456` + `312` soru (altın cevaplarıyla) |
| `outputs/train.jsonl`, `outputs/validation.jsonl` | `15.912` model yanıtı (her soru × 3 katman × 3 tekrar) |
| `README.md` | Hugging Face veri kartı (İngilizce + kısa Türkçe özet) |
| `LICENSE` | `CC BY 4.0` (`data/LICENSE` kopyası) |
| `release_manifest.json` | Git commit'i, kaynak dosya SHA-256'ları, sayılar, model revizyonları |
| `SHA256SUMS` | Paketteki her dosyanın hash'i |

**Pakette olmayanlar:** test bölümü (`1176` soru; Sert Kapı 7 ve sızıntı önlemi), token logprob'ları.

Yapılan otomatik kontroller (`2026-12-10`):
- Test bölümünden hiçbir soru kimliği ya da soru metni pakette geçmiyor.
- API anahtarı, `Bearer` belirteci, EVREN adresi veya yerel dosya yolu yok.
- 77 e-posta adresinin tamamı kurgusal alan adlarında (`kurgusal.com`, `example.com`, `ornek.com`).
- Dört veri dosyası tek şemayla okunuyor (Arrow); tüm SHA-256'lar tutuyor.

## 1. Kararlar (işaretle)

- [ ] **Taslak olarak yayın uygun mu?** Altın cevapların insan doğrulaması (`κ ≥ 0,80`) henüz yapılmadı; kart bunu açıkça "draft / preview" diye yazıyor. *(Önerim: evet, ama ilk yüklemeyi gizli yap.)*
- [ ] **Model yanıtları da yayınlansın mı?** `K8` model çıktılarının yayınına izin veriyor. *(Önerim: evet; paketin asıl değeri bu.)*
- [ ] **Hugging Face hesap/kuruluş ve veri kümesi adı:** `________ / tr-routebench-v1-draft3` *(Önerim: kendi hesabın; ad `tr-routebench-v1-draft3`.)*

## 2. Yükleme adımları

1. Hugging Face'te bir **yazma (write)** erişim anahtarı oluştur: *Settings → Access Tokens*.
   Anahtarı hiçbir dosyaya ya da sohbete yazma.
2. Giriş yap ve **gizli** veri kümesi olarak yükle:

   ```powershell
   uvx --from huggingface_hub huggingface-cli login
   uvx --from huggingface_hub huggingface-cli upload HESABIN/tr-routebench-v1-draft3 runs/release/tr-routebench-v1-draft3-trainval . --repo-type dataset --private
   ```

   *(Yeni `huggingface_hub` sürümlerinde komut adı `hf` olabilir: `hf auth login`, `hf upload ...`.)*
3. Sayfada kontrol et: *Dataset Viewer* `items` ve `outputs` yapılandırmalarını açabiliyor mu, kart düzgün görünüyor mu?
4. Her şey doğruysa veri kümesini *Settings → Visibility* üzerinden **public** yap.

## 3. Bana dönüş

Yükleme bitince bana "12 numaralı dosyayı doldurdum" de ve bağlantıyı yaz. Ben de:
- `docs/phases/faz-3.md` 3.7 satırını ve `data/routebench/DATASHEET.md` dosyasına yayın bağlantısını işlerim.
- Kart içindeki `Citation` alanını sen istersen doldururum.

## Notlar

- Paketi `main`'e birleşmiş kodla yeniden üretmek en temizi: `release_manifest.json` içindeki `git_commit` birleşmiş commit'i, `git_dirty` ise `false` gösterir. Yeniden üretmeden önce eski `runs/release/tr-routebench-v1-draft3-trainval/` klasörünü sil; betik var olan bir klasörün üzerine yazmaz.
- Test bölümü bu pakete hiçbir koşulda girmez; o, test koşusu yapılıp benchmark dondurulduktan sonra ayrıca konuşulacak (Faz 3.7).
