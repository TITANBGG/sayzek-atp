# Güvenlik ve Gizlilik Kuralları

- **Sırlar ve kullanıcı verisi:** API anahtarları, parolalar, `.env` dosyaları (`.env.example` hariç) ve gerçek kullanıcı verileri asla repoya eklenmez.
- **Log maskeleme:** `redact_payloads` varsayılan olarak `true` kalır; telemetri ve loglara ham kullanıcı metni yerine içerik hash'i yazılır. Tam metin yalnızca açık veriyle yapılan deneylerde config üzerinden açılır.
- **Yerel ağ izolasyonu:** Ağ geçidi (ve Kaggle notebook içindeki vLLM) yalnızca `localhost` (`127.0.0.1`) üzerinde dinler. Uzak upstream (EVREN, ADR-004) yalnızca HTTPS ile ve `SAYZEK_UPSTREAM_API_KEY` ortam değişkenindeki anahtarla çağrılır; anahtar repoya, loglara ve telemetriye girmez.
- **Kimlik doğrulama ve bütçe:** Ağ geçidinde API anahtarı zorunludur ve bir kiracıya eşlenir; anahtar başına rate limit ve günlük bütçe uygulanır.
- **Önbellek izolasyonu:** Önbellek anahtarı kiracı + kullanıcı/rol kapsamlıdır; bir kullanıcının veya rolün yanıtı başka bir kullanıcıya/role asla dönmez.
