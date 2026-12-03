# Fikir Havuzu (Kapsam Dışı / İleri Çalışma)

Yeni özellikler, optimizasyonlar veya kapsam dışı fikirler aktif faza eklenmeden önce buraya yazılır. İlgili fazın kapısı tamamlanmadan ve ihtiyaç kanıtlanmadan koda geçirilmez.

## Plan v3'ten Bilerek Kapsam Dışı Bırakılanlar
- Çok turlu konuşmalarda anlamsal önbellekleme (v1'de bypass edilir; ablasyon olarak yalnızca son N mesaj hash'i denenebilir).
- Yeni bir LLM eğitmek veya ince ayar (fine-tuning) yapmak.
- Çok kiracılı SaaS, faturalandırma, kullanıcı yönetimi arayüzü.
- Platform düzeyinde tam gözlemlenebilirlik yığını (OTel/Langfuse yalnızca Faz 3'te demo için gerekirse).
- Özel frontend arayüzü (demo Faz 3'te en fazla 1 günlük tek dosya Streamlit).
- İngilizce için performans iddiası (İngilizce yalnızca karşılaştırma referansıdır).
- Medium vaka yazısı ve YouTube mimari anlatımı (11 Haziran 2027 sonrası).

## Yeni Öneriler
*(Buraya tarih ve kısa gerekçe ile ekleyin.)*
- `2026-12-03` — **Deasciifier kolu (ADR-009 / Faz 2):** Dev kümesinde `zeyrek` ve `zemberek`, ASCII yazılmış cümlelerin (`yazim_farki`) 3/4'ünü yanlışlıkla engelledi. Bir Türkçe deasciifier eklenirse sözlük tabanlı analizörler bu çiftleri çözümleyebilir. Yeni bağımlılık gerektirdiği için 0.12'de koşulmadı; Faz 2'de yeni bir yapılandırma olarak ve yeni bir test kümesiyle denenmeli.
- `2026-12-03` — **Guard + embedding birleşimi (Faz 2):** Morfoloji guard'ı yeniden ifadelerin çoğunu engelliyor. Bu yüzden guard'ın yalnızca embedding benzerliği yüksek çiftlerde ve yalnızca belirli özellik farklarında (olumsuzluk, kişi, soru) veto vermesi değerlendirilmeli.
- `2026-12-03` — **CI action sürümlerini yükseltme (bakım):** GitHub Actions, `actions/checkout@v4`, `astral-sh/setup-uv@v5` ve `gitleaks/gitleaks-action@v2` için Node.js 20 desteğinin kalktığını bildiriyor; şimdilik Node.js 24 ile zorla çalışıyorlar ve CI yeşil (koşu `47073649065`). Node.js 24 hedefleyen sürümler çıktığında `.github/workflows/` içindeki sürümler yükseltilmeli ve CI yeşil kaldığı doğrulanmalı.
- `2026-12-03` — **Akışta upstream süresini ayrı ölçme (Faz 1, denetim Y5):** Akışlı isteklerde `stage_ms.upstream`, istemcinin chunk'ları tüketme süresini de içeriyor; yavaş bir istemci upstream'i yavaş gösteriyor. Faz 1 gecikme raporlarından önce `ttft` ve saf `upstream_wait` alanlarının telemetri şemasına eklenmesi değerlendirilmeli (şema sürümü artar).
- `2026-12-03` — **Chunk başına kopma kontrolünü seyreltme (performans, denetim Y5):** `request.is_disconnected()` akış üretecindeki işin yaklaşık %70'ini alıyor. Uvicorn ASGI `2.3` altında Starlette kopmayı zaten kendi görevinde dinliyor. Darboğaz kanıtlanırsa kontrol her N chunk'ta bir yapılabilir; G1–G3 testleri yeşil kalmalı.
- `2026-12-03` — **Upstream bağlantı havuzu yapılandırması (denetim Y6):** `httpx` varsayılan `100` bağlantı sınırı ve tek zaman aşımı, havuzda bekleyen istekleri `504 upstream_timeout` olarak raporluyor. `max_connections` ve havuz zaman aşımı yapılandırılabilir olmalı, `PoolTimeout` ise ayrı bir hata koduyla raporlanmalı.
