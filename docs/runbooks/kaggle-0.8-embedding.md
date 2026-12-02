# Faz 0.8 — Kaggle'da Embedding Gecikme Ölçümü

Yerel donanım ölçüm için kullanılmaz (ADR-004). CPU ve GPU ölçümü aynı Kaggle oturumunda, `scripts/bench_latency.py` ile yapılır.

## Ölçülenler
| Aşama anahtarı | Ne |
| :--- | :--- |
| `normalize` | Türkçe normalleştirme (`normalize_turkish`) |
| `embed_cpu` | `multilingual-e5-small`, PyTorch fp32, CPU |
| `embed_cpu_onnx_int8` | Aynı model, ONNX dinamik int8, CPU (ADR-003 varsayılan adayı) |
| `embed_cuda` | Aynı model, PyTorch fp32, GPU (T4) |
| `pipeline_embed_*` | Normalleştirme + embedding birlikte: istek başına önbellek ek yükü |

- Girdi: `data/pilot/route_pilot.jsonl` içindeki 100 gerçek pilot sorusu (`prompt` alanı).
- Her istek tek tek (batch = 1) ölçülür; e5 modelinin gerektirdiği `query: ` ön eki eklenir.
- Isınma koşuları atılır (`--warmup 20`); `--repeats 500` ile 100 sorunun her biri 5 kez ölçülür.

## Adımlar
1. Kaggle'da yeni bir Notebook aç. Sağ panelde **Accelerator → GPU T4 x2**, **Internet → On**.
2. Depoyu notebook'a getir (birini seç):
   - **Depo herkese açıksa:**
     ```
     !git clone --depth 1 https://github.com/TITANBGG/sayzek-atp.git /kaggle/working/sayzek-atp
     ```
   - **Depo özelse:** Proje sahibi `sayzek-atp.zip` dosyasını Kaggle'a **Dataset** olarak yükler ve notebook'a ekler (**Add Input**), sonra:
     ```
     !mkdir -p /kaggle/working/sayzek-atp && unzip -q /kaggle/input/*/sayzek-atp.zip -d /kaggle/working/sayzek-atp
     ```
3. Bağımlılıkları kur:
   ```
   !pip install -q "sentence-transformers[onnx]>=3.2"
   ```
4. Ölçümü koş:
   ```
   %cd /kaggle/working/sayzek-atp
   !PYTHONPATH=src:. python scripts/bench_latency.py \
       --targets cpu:st-fp32,cpu:onnx-int8,cuda:st-fp32 \
       --prompts-file data/pilot/route_pilot.jsonl \
       --warmup 20 --repeats 500 \
       --out-dir /kaggle/working/latency-0.8
   ```
5. Sonuçları göster:
   ```
   !cat /kaggle/working/latency-0.8/latency_summary.md
   ```
   Çıktının tamamını (tablo + ortam satırları) kopyalayıp geri getir. İstenirse `latency_summary.json` dosyası sağdaki **Output** panelinden indirilir.

## Hata olursa
- Bir hedef yüklenemezse tabloda `HATA: ...` yazar, diğer hedefler yine ölçülür; komut `1` ile çıkar. Hata satırını olduğu gibi getirmek yeterlidir.
- `cuda` hedefinde hata varsa Accelerator'ın GPU olduğunu kontrol et.

## Sonrası
Sonuçlar `runs/latency-0.8-kaggle/` altına kaydedilir; ek yük bütçesi ADR-003'teki önceden kayıtlı kurala göre sabitlenir ve Faz 0.8 kapanır.
