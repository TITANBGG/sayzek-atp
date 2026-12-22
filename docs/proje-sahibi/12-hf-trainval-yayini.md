# 12 — TR-RouteBench train/val paketini Hugging Face'e yükle

> **Senden şunu yapmanı istiyorum:** Aşağıdaki 3 kararı işaretle, sonra paketi önce **gizli**
> olarak Hugging Face'e yükle ve kontrol et. Herkese açma kararı sende. Tahmini süre: 15–20 dk.

> **Bekle (`2026-12-23`):** Bu paketteki 392 sayısal sorunun 55'inin altın cevabı yanlış. Düzeltilmiş veri hazır (`numfix2`), ama paket ondan henüz yeniden üretilmedi; üretilene kadar yükleme.

## Paket hazır mı?

Evet. Paket `2026-12-10` tarihinde **`v1_draft4`** verisiyle (en kısa kapsama indirilmiş `extraction` altın cevapları) `scripts/build_trainval_release.py` ile yerelde yeniden üretildi (EVREN'e çağrı yapılmadı):

```powershell
uv run python scripts/build_trainval_release.py --config configs/experiments/routebench-v1-draft4-trainval-think.yaml --release-label draft4 --split-source data/routebench/v1_draft4.jsonl --split-manifest data/routebench/split_manifest_v1_draft4.json
```

Çıktı klasörü: `runs/release/tr-routebench-v1-draft4-trainval/` (git'e girmez).

> **Eski `runs/release/tr-routebench-v1-draft3-trainval/` klasörünü yükleme.** O paket draft3 altın cevaplarını taşıyor. Draft4 paketiyle farkı yalnızca `206` `extraction` sorusunun `gold_answer` alanı (`172` train + `34` validation); diğer soru alanları ve `15.912` model yanıtı bayt bayt aynı. İstersen eski klasörü silebilirsin.

| Dosya | İçerik |
| :--- | :--- |
| `items/train.jsonl`, `items/validation.jsonl` | `1456` + `312` soru (altın cevaplarıyla) |
| `outputs/train.jsonl`, `outputs/validation.jsonl` | `15.912` model yanıtı (her soru × 3 katman × 3 tekrar) |
| `README.md` | Hugging Face veri kartı (İngilizce + kısa Türkçe özet) |
| `LICENSE` | `CC BY 4.0` (`data/LICENSE` kopyası) |
| `release_manifest.json` | Git commit'i, kaynak dosya SHA-256'ları, sayılar, model revizyonları |
| `SHA256SUMS` | Paketteki her dosyanın hash'i |

**Pakette olmayanlar:** test bölümü (`1176` soru; Sert Kapı 7 ve sızıntı önlemi), token logprob'ları.

Yapılan otomatik kontroller (`2026-12-10`, draft4 paketi):
- Test bölümünden hiçbir soru kimliği ya da soru metni pakette geçmiyor.
- API anahtarı, `Bearer` belirteci, EVREN adresi veya yerel dosya yolu yok.
- 77 e-posta adresinin tamamı kurgusal alan adlarında (`kurgusal.com`, `example.com`, `ornek.com`).
- Dört veri dosyası tek şemayla okunuyor (Arrow); tüm SHA-256'lar tutuyor.
- Paketteki her `gold_answer` `data/routebench/train_val_1768_v1_draft4.jsonl` ile aynı; `release_manifest.json` `release_label: draft4` ve temiz bir commit (`git_dirty: false`) gösteriyor.

## 1. Kararlar (işaretle)

- [ ] **Taslak olarak yayın uygun mu?** Altın cevapların insan doğrulaması (`κ ≥ 0,80`) henüz yapılmadı; kart bunu açıkça "draft / preview" diye yazıyor. *(Önerim: evet, ama ilk yüklemeyi gizli yap.)*
- [ ] **Model yanıtları da yayınlansın mı?** `K8` model çıktılarının yayınına izin veriyor. *(Önerim: evet; paketin asıl değeri bu.)*
- [ ] **Hugging Face hesap/kuruluş ve veri kümesi adı:** `________ / tr-routebench-v1-draft4` *(Önerim: kendi hesabın; ad `tr-routebench-v1-draft4`.)*

## 2. Yükleme adımları

1. Hugging Face'te bir **yazma (write)** erişim anahtarı oluştur: *Settings → Access Tokens*.
   Anahtarı hiçbir dosyaya ya da sohbete yazma.
2. Giriş yap ve **gizli** veri kümesi olarak yükle:

   ```powershell
   uvx --from huggingface_hub huggingface-cli login
   uvx --from huggingface_hub huggingface-cli upload HESABIN/tr-routebench-v1-draft4 runs/release/tr-routebench-v1-draft4-trainval . --repo-type dataset --private
   ```

   *(Yeni `huggingface_hub` sürümlerinde komut adı `hf` olabilir: `hf auth login`, `hf upload ...`.)*
3. Sayfada kontrol et: *Dataset Viewer* `items` ve `outputs` yapılandırmalarını açabiliyor mu, kart düzgün görünüyor mu?
4. Her şey doğruysa veri kümesini *Settings → Visibility* üzerinden **public** yap.

## 3. Bana dönüş

Yükleme bitince bana "12 numaralı dosyayı doldurdum" de ve bağlantıyı yaz. Ben de:
- `docs/phases/faz-3.md` 3.7 satırını ve `data/routebench/DATASHEET.md` dosyasına yayın bağlantısını işlerim.
- Kart içindeki `Citation` alanını sen istersen doldururum.

## Notlar

- Paketi `main`'e birleşmiş kodla yeniden üretmek en temizi: `release_manifest.json` içindeki `git_commit` birleşmiş commit'i, `git_dirty` ise `false` gösterir. Aynı etiketle yeniden üretmeden önce o etiketin klasörünü (`runs/release/tr-routebench-v1-draft4-trainval/`) sil; betik var olan bir klasörün üzerine yazmaz. Yeni bir veri sürümü için `--release-label` değerini değiştir (ör. `draft5`).
- Test bölümü bu pakete hiçbir koşulda girmez; o, test koşusu yapılıp benchmark dondurulduktan sonra ayrıca konuşulacak (Faz 3.7).
