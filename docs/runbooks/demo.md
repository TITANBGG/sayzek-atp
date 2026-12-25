# Demo sayfasını çalıştırma

Sayfanın iki sekmesi var. **Bir soru sor**, soruyu ağ geçidine gönderir ve hangi katmanın neden seçildiğini, süreyi ve maliyeti gösterir. **Kalite ve maliyet**, yayımlanmış RQ1 tablosunun grafiğidir ve ağ geçidi çalışmadan da açılır.

## Yalnızca grafik

```powershell
uv run --extra demo python -m streamlit run scripts/demo.py
```

Tarayıcıda `http://127.0.0.1:8501` adresini aç.

## Canlı soru sormak

Gerekenler: EVREN anahtarı ve `runs/router-orta-katman-20261225/router.json`.

1. `configs/gateway.yaml` dosyasında `routing` altındaki `enabled` değerini `true` yap. Bu değişikliği commit'leme.
2. Birinci pencerede ağ geçidini başlat. `SAYZEK_UPSTREAM_API_KEY` tanımlı olmalı; `SAYZEK_DEMO_API_KEY` için kendin bir değer seç:

   ```powershell
   $env:SAYZEK_DEMO_API_KEY = '<seçtiğin değer>'
   $env:SAYZEK_GATEWAY_MODELS = 'configs/models-thinking-middle.yaml'
   uv run uvicorn sayzek.gateway.app:app --host 127.0.0.1 --port 8000
   ```

3. İkinci pencerede aynı iki değişkeni tanımla ve yukarıdaki `streamlit` komutunu çalıştır.

Her soru EVREN'in günlük kotasından harcar. "Yönlendirici seçsin" seçeneği bu dosyadaki öğrenen yönlendiriciyi kullanır, görev türü kuralını değil.

## Bilinmesi gerekenler

- Sayfa yalnızca bu bilgisayardan açılır ve yalnızca bu bilgisayardaki ağ geçidine bağlanır. Streamlit'in kullanım istatistiği göndermesi kapalıdır.
- Düşünen katmanlarda yanıt birkaç dakika sürebilir.
- Aynı soru aynı anda başka bir istemciden de gelirse sayfa o isteğin kararını gösterebilir.
