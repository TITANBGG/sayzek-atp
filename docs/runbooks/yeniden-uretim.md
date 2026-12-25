# RQ1 tablolarını kendi bilgisayarında yeniden üret

Bu kılavuz projeyi ilk kez gören biri için yazıldı. Sonunda raporun ana tablolarını sıfırdan hesaplamış ve yayımlananlarla karşılaştırmış olacaksın. Ekran kartı, API anahtarı ve model çağrısı gerekmez.

**Gerekenler:** [Git](https://git-scm.com/downloads), [uv](https://docs.astral.sh/uv/getting-started/installation/), 4 GB boş disk ve proje sahibinden aldığın girdi paketi (ZIP, yaklaşık 500 MB). Python'ı `uv` kendisi kurar.

## Adımlar

Depo gizli olduğu için önce GitHub kullanıcı adını proje sahibine ver ve gelen daveti kabul et.

Windows'ta PowerShell, macOS ve Linux'ta terminal aç.

1. Kodu indir ve kur:

   ```bash
   git clone https://github.com/TITANBGG/sayzek-atp.git
   cd sayzek-atp
   uv sync --python 3.12
   ```

2. ZIP'i `sayzek-atp` klasörünün **içine** aç. Doğru açıldıysa `runs/store-v1` klasörü oluşur. Arada başka bir klasör oluştuysa içindeki `runs` klasörünü `sayzek-atp`'nin altına taşı.

3. Tabloları üret:

   ```bash
   uv run python scripts/reproduce.py
   ```

   Hedef en çok 15 dakika. Bizim bilgisayarda 4,5 dakika sürdü ve arada uzun süre yeni satır yazmayabilir.

## Sonuç

Başarılıysa son satır şöyle biter:

```text
Every published table was reproduced in … s
```

Tek bir hücre bile farklıysa komut farkı yazar ve hatayla biter. Bu da değerli bir sonuç; düzeltmeye çalışma.

| Hata | Nedeni |
| :--- | :--- |
| `missing input` | ZIP yanlış yere açılmış. 2. adıma dön |
| `Refusing to reuse existing output directory` | Aynı çıktı klasörü ikinci kez verilmiş. `--out-dir` yazmadan çalıştır |

## Proje sahibine gönder

- Son 20 satırın metni ya da ekran görüntüsü
- İşletim sistemin ve işlemcin
- Takıldığın ya da kılavuzda anlaşılmayan yerler

Paketi başkasına verme; içindeki yanıtlar henüz yayımlanmadı.

---

## Proje sahibi için: paketi hazırlama

Bu bölüm provayı yapan kişiyi ilgilendirmez.

```powershell
uv run python -m scripts.l1_inputs export --plan configs/reproduce/faz1-trainval-thinking-middle.yaml --out-dir runs/<yeni-klasör>
Compress-Archive -Path runs/<yeni-klasör>/runs -DestinationPath runs/<yeni-klasör>.zip
```

- Paket yalnızca planın istediği dosyaları içerir: train ve val soruları, onların kayıtlı yanıtları ve embedding'leri. Test yanıtı, API anahtarı ve etiketleme anahtarı girmez.
- Depoda test soruları da var. Test koşulmadan önce kimseyi davet etme, D1 ve D2'yi hiç davet etme.
- 25 Aralık'ta hazırlanan paket: `runs/l1-girdi-paketi-20261225.zip`. Tablolar test sonrası değişirse yenisi gerekir.
