# ADR-008: Ajan Mimarisi (Plan-and-Execute) ve Adım Çıkarım Kuralları

## Bağlam
RQ4, çok adımlı ajan hatlarında adım düzeyi yönlendirmenin (planlama → büyük, araç çağrısı → orta, araç sonrası özet → küçük) Türkçe ve açık ağırlıklı model katmanlarında (EVREN, ADR-004) işe yarayıp yaramadığını inceler. Ancak gerçek ajan istemcileri özel bir adım başlığı (`X-Agent-Step`) göndermek zorunda değildir ve farklı ajan çerçeveleri arasında karşılaştırılabilirlik için tek bir referans mimariye ihtiyaç vardır.

## Karar
1. **Tek mimari:** RQ4 deneyleri **LangGraph plan-and-execute** (planlayıcı ve yürütücü ayrı LLM çağrıları) mimarisinde koşulur.
2. **Adım çıkarım kuralları (birincil):** Ağ geçidi adım tipini öncelikle `messages[]` ve `tools` yapısından çıkarır:
   - `tools` tanımsız ve mesajlarda `tool` rolü yok → **planlama**
   - `tools` tanımlı yürütücü çağrısı → **araç çağrısı** (alt sınır orta katman; şema hatasında üst katmana yükseltilir)
   - Son mesaj `tool` rolünde → **gözlem / özet**
   - Hiçbirine uymuyorsa → **sorgu düzeyi**
3. **`X-Agent-Step` başlığı:** Varsa yalnızca yardımcı ipucu olarak değerlendirilir, zorunlu değildir.
4. **Fizibilite kapısı (T09):** Kurallar Faz 1.9'daki 20 görevlik pilotta elle etiketlenmiş adımlara karşı kalibre edilir; küçük/orta katmanın geçerli `tool_calls` oranı ve adım çıkarım doğruluğu önceden yazılı eşiği geçmezse RQ4 orta–büyük karşılaştırmasına indirilir veya keşifsel olarak raporlanır.

## Uygulama notu (17 Aralık 2026)

T09 ölçümünde ilk eşleşen kural uygulanır. Boş `tools` listesi araç sunmaz. Dolu bir listede son mesajın rolü `tool` olsa da ikinci kural önceliklidir. Araçsız son `tool` mesajı gözlem, geçmişte araç sonucu bulunan ve başka bir rolle biten araçsız dizi sorgudur. `X-Agent-Step` yalnızca ayrı bir ipucu olarak kaydedilir. Bu yorum ağ geçidinin yönlendirmesini değiştirmez.

## Alternatifler
- **Zorunlu özel HTTP başlığı (`X-Agent-Step`):** Mevcut istemcilerin yalnızca `base_url` değiştirerek bağlanma ilkesini bozar.
- **Birden fazla ajan mimarisi:** Örneklem bütçesi (~100 görev) bölünür ve istatistiksel karşılaştırma zayıflar.

## Sonuçlar
- Faz 0'da yalnızca tek LangGraph tool-calling duman testi yapılır; tam ajan yönlendirme kodu Faz 1.9 kapısı sonrası yazılır.

## Durum
Taslak

## Tarih
2026-12-02

## Bağlantılar
- [docs/phases/faz-1.md](../phases/faz-1.md) (Görev 1.9)
- [docs/phases/faz-3.md](../phases/faz-3.md) (Görev 3.5)
