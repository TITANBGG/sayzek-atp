# ADR-004: Model Sunucusu (vLLM / Ollama)

## Bağlam
Proje yerel önceliklidir ve model katmanları (küçük / orta / büyük) erişilebilir VRAM'e göre boyutlanacaktır. Tek geçişli cascade güven sinyali için token log-olasılıkları (`logprobs`) desteği ve yüksek eşzamanlılıkta kararlı throughput gerekmektedir. Ancak dizüstü geliştirme ortamlarında (ör. Windows/kişisel GPU) her zaman Linux/CUDA üzerinde vLLM çalıştırmak pratik olmayabilir.

## Karar
Faz 0 ölçümünü bekliyor. *(Önerilen yapı: Deneyler, log-olasılık ve sürekli yüklü katmanlarla online gecikme ölçümleri için **vLLM**; dizüstü geliştirme ve duman testi için **Ollama** profili. Her iki sunucu da yalnızca `localhost` üzerinde dinler. Büyük katman VRAM'e göre 14B veya 32B 4-bit olarak kilitlenir.)*

**Sert Kapı 1:** Bu ADR ölçümle `Kabul Edildi` durumuna geçmeden Faz 1'deki **cascade** kodu yazılmaz.

## Alternatifler
- **Yalnızca vLLM:** Linux/CUDA gerektirdiği için dizüstü geliştirme ve çevrimdışı duman testlerini zorlaştırır.
- **Yalnızca Ollama:** Sürekli yükleme, batch kontrolü ve güvenilir `logprobs` desteği deneysel vLLM kalitesinin gerisinde kalabilir.
- **Bulut API birincil kullanım:** Yerel öncelikli araştırma kapsamı ve olası kapalı ağ kısıtıyla çelişir.

## Sonuçlar
- Faz 0.3'te 3B, 8B ve büyük katman adayları ile embedding modeli için VRAM, throughput ve `logprobs` desteği ölçülüp `configs/models.yaml` kilitlenecektir.
- Tek GPU'da model değiştirme (swap) gerekirse swap gecikmesi ayrı raporlanacaktır.

## Durum
Önerilen

## Tarih
2026-12-02

## Bağlantılar
- [docs/phases/faz-0.md](../phases/faz-0.md) (Görev 0.3)
- [docs/phases/faz-1.md](../phases/faz-1.md) (Görev 1.5)
- [ADR-007](0007-streaming-cascade-policy.md)
