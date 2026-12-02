# Literatür Matrisi (T06)

Bu belge Faz 0.13 (T06) kapsamında SAYZEK-ATP'nin araştırma sorularını (`RQ1–RQ4`) güncel alanyazın içindeki konumuna yerleştirmek için hazırlanmıştır. Odak eksenleri: (1) Türkçe eklemeli morfolojiye duyarlı anlamsal önbellek ve `TR-CacheBench`, (2) yerel ve kompakt açık ağırlıklı modellerde yönlendirme + cascade, (3) önbellek × yönlendirici 2×2 faktöriyel etkileşimi ve (4) adım düzeyi ajan yönlendirmesinin Türkçe'de yeniden değerlendirilmesidir.

> [!NOTE]
> Tablodaki **21 çalışmanın** tüm künye bilgileri (`arXiv` kimlikleri, konferans/dergi adları ve yıllar) birincil bibliyografik kayıtlardan doğrulanmıştır; doğrulanmamış künye veya sayısal iddia içermez.

---

## Karşılaştırma Tablosu

| Çalışma | Yıl / Yayın | Dil | Model Ölçeği | Yöntem | En Yakın RQ | SAYZEK-ATP'den Farkı |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **FrugalGPT** (Chen, Zaharia, Zou) | 2023 / TMLR 2024 (`arXiv:2305.05176`) | İngilizce | Ticari bulut API'leri | Prompt uyarlama ve sıralı LLM cascade | RQ1 | İngilizce ticari API odaklıdır; Türkçe zorluk yönlendiricisi, açık ağırlıklı/yerel katmanlar, GPU-saniye görünümü ve önbellek etkileşimi yoktur. |
| **Hybrid LLM** (Ding et al.) | ICLR 2024 (`arXiv:2404.14618`) | İngilizce | Küçük/uç + büyük bulut | Test zamanı ayarlanabilir olasılıksal zorluk yönlendiricisi | RQ1 | İki katmanlı İngilizce yönlendirmeye odaklanır; Türkçe, üç katmanlı 2/3 oracle, cascade birleşimi ve anlamsal önbellek içermez. |
| **RouterBench** (Hu et al.) | 2024 (`arXiv:2403.12031`) | İngilizce | Çoklu açık/kapalı LLM | Çoklu LLM yönlendirme kıyaslama çerçevesi ve yönlendirme çöküşü analizi | RQ1 | Tamamen İngilizce kıyaslamadır; Türkçe görev paketleri (`TR-RouteBench`), morfoloji duyarlı önbellek ve ajan adım yönlendirmesi yoktur. |
| **RouteLLM** (Ong et al.) | 2024 / ICLR 2025 (`arXiv:2406.18665`) | İngilizce | Güçlü + zayıf LLM çiftleri | Tercih verisiyle eğitilmiş yönlendiriciler (MF, benzerlik, BERT, nedensel) | RQ1 | İngilizce sohbet tercih verisiyle eğitilir; Türkçe şablon/kaynak sızıntısız benchmark, cascade şema doğrulaması ve önbellek etkileşimi yoktur (`B3a` temel çizgisidir). |
| **AutoMix** (Aggarwal et al.) | NeurIPS 2024 (`arXiv:2310.12963`) | İngilizce | Küçük + büyük LLM | Az-örnekli öz-doğrulama ve POMDP uyarlamalı yükseltme | RQ1 | Ek öz-doğrulama çağrısı gerektirir ve İngilizce odaklıdır; Türkçe yönlendirme, OpenAI araç şeması güvencesi ve önbellek etkileşimi incelemez. |
| **Unified Routing & Cascading** (Dekoninck, Baader, Vechev) | 2024 (`arXiv:2410.10347`) | İngilizce | Çoklu açık/kapalı LLM | Kuramsal optimallik ve yönlendirme + cascade'i birleştiren *cascade routing* | RQ1 | Yalnızca yönlendirme ve cascade ikilisini İngilizce'de kuramsallaştırır; anlamsal önbellek etkileşimini (`RQ3`), Türkçe morfolojiyi (`RQ2`) ve ajan adımlarını (`RQ4`) kapsamaz. |
| **TurkishMMLU** (Yüksel et al.) | EMNLP 2024 Findings (`arXiv:2407.12402`) | Türkçe | Açık ve kapalı LLM'ler | Türkçe çok görevli bilgi ve anlama kıyaslaması | RQ1 | Tekil model kalitesini ölçer; zorluk temelli yönlendirme, maliyet–kalite Pareto eğrisi, 2/3 katman oracle'ı ve önbellek içermez. |
| **Cetvel** (Er et al.) | 2025 / EACL 2026 (`arXiv:2508.16431`) | Türkçe | Açık ve kapalı LLM'ler | Türkçe anlama, üretim ve kültürel yeterlilik kıyaslaması | RQ1 | Statik model değerlendirme kıyaslamasıdır; dinamik ağ geçidi yönlendirmesi, cascade ve anlamsal önbellek sistem değerlendirmesi sunmaz. |
| **GPTCache** (Bang & Feng) | NLP-OSS @ EMNLP 2023 | İngilizce odaklı | API tabanlı LLM'ler | Tek eşikli embedding tabanlı açık kaynak anlamsal önbellek | RQ2 | Eklemeli dil morfoloji koruyucusu (olumsuzluk/kişi/kip/soru), kiracı/kullanıcı izolasyonu ve çok turlu bypass kuralı yoktur (`B5` temel çizgisidir). |
| **MeanCache** (Gill et al.) | 2024 / IEEE IPDPS 2025 (`arXiv:2403.02694`) | İngilizce | Web servisi LLM'leri | Kullanıcı merkezli, yerel/federe embedding uyarlamalı anlamsal önbellek | RQ2 | İngilizce sorgulara odaklanır; Türkçe eklemeli morfolojiye bağlı sert negatif çarpışmaları (`-mA`, kişi/kip, soru eki) ve morfoloji guard'ını incelemez. |
| **vCache** (Schroeder et al.) | 2025 / ICLR 2026 (`arXiv:2502.03771`) | İngilizce | Bulut ve açık LLM'ler | Çevrimiçi istatistiksel hata sınırı garantili doğrulanmış anlamsal önbellek | RQ2 | Genel hata oranı kontrolü sağlar ancak Türkçe eklemeli eklerden doğan sert negatiflere özel `TR-CacheBench` ve hafif morfoloji guard'ı içermez. |
| **NevIR** (Weller, Lawrie, Van Durme) | EACL 2024 (`arXiv:2305.07614`) | İngilizce | Bi-encoder ve cross-encoder | Zıt olumsuzluk belgeleriyle sinirsel erişimde olumsuzluk körlüğü kıyaslaması | RQ2 | İngilizce belge sıralamasına odaklanır; Türkçe'de sözcük içine eklenen olumsuzluk, kişi, kip, yeterlilik ve soru eklerinin önbellek yanlış isabetine etkisini ölçmez. |
| **Multilingual E5 Text Embeddings** (Wang et al.) | 2024 (`arXiv:2402.05672`) | Çok dilli | Küçük–büyük encoder | Çok dilli yoğun metin gömme modelleri (`mE5-small/base/large`) | RQ2 | SAYZEK-ATP'nin varsayılan gömme omurgasıdır (`ADR-003`), ancak tek başına alt-sözcük parçalanması nedeniyle eklemeli morfolojik niyet tersinmelerini ayırt edemez. |
| **Zemberek** (Akın & Akın) | 2007 | Türkçe | Kural/sözlük tabanlı NLP | Türkçe açık kaynak morfolojik çözümleyici ve belirsizlik çözücü | RQ2 | Temel Türkçe morfoloji kütüphanesidir; LLM anlamsal önbellek guard'ı veya yönlendirme hattıyla bütünleştirilmiş değildir (`ADR-009` adayıdır). |
| **Krites** (Singh et al.) | 2026 (`arXiv:2602.13165`) | İngilizce | Katmanlı LLM mimarileri | Kritik yola gecikme eklemeyen asenkron LLM-yargıçlı doğrulanmış önbellek | RQ3 | Katmanlı LLM'lerde önbellek doğrulamasına odaklanır; önbellek × yönlendirici 2×2 faktöriyel etkileşimini tekrar oranlarına göre ve Türkçe'de ayrıştırmaz. |
| **SafeCache** (Pan et al.) | 2026 (`arXiv:2601.23088`) | İngilizce | Bulut ve açık LLM'ler | Çelişki denetimli, güvenlik koşullu önbellek yeniden kullanım yönlendiricisi | RQ3 | Yalnızca önbellek yeniden kullanım kararını yönlendirir; çok katmanlı zorluk yönlendiricisiyle birlikte 2×2 etkileşimi ve Türkçe morfoloji guard'ını incelemez. |
| **Multi-Turn Semantic Caching** (Atalar et al.) | 2026 (`arXiv:2611.01077`) | İngilizce | Çok turlu LLM servisleri | Yargıç geri bildirimiyle yeniden kullanım riski öğrenen bütçe-duyarlı çok turlu önbellek | RQ3 | Çok turlu önbellek riskine odaklanır; SAYZEK-ATP çok turlu/araçlı istekleri deterministik bypass eder (`ADR-006`) ve tek turlu önbelleğin yönlendirici kazancına etkisini 2×2 deneyle ölçer. |
| **AgentRouter** (Paul & Nandy) | AgenticUQ @ ICML 2026 (`arXiv:2609.22951`) | İngilizce | Heterojen çoklu LLM | Çok adımlı ajan yörüngelerinde adım tipine göre maliyet-optimal model yönlendirmesi | RQ4 | İngilizce ve ağırlıklı yüksek kapasiteli modellerde çalışır; Türkçe ajan akışları, yerel küçük/orta modeller ve şema doğrulamalı yükseltme içermez. |
| **TwinRouterBench** (Yang et al.) | May 2026 (`arXiv:2605.18859`) | İngilizce | Çoklu ajan LLM'leri | Statik (970 önek) ve canlı dinamik adım düzeyi ajan yönlendirme kıyaslaması | RQ4 | İngilizce yazılım/araştırma görevlerine yöneliktir; Türkçe araç çağırma, yerel küçük model kısıtları ve OpenAI ağ geçidi `messages[]`/`tools` adım çıkarımı yoktur. |
| **TRIM** (Kapoor et al.) | Jan 2026 (`arXiv:2601.10245`) | İngilizce | Küçük + büyük akıl yürütme | Süreç ödül modeli (PRM) ve adım belirsizliğiyle hedefli adım yönlendirmesi | RQ4 | İngilizce matematik akıl yürütme ve PRM gerektirir; Türkçe plan-and-execute ajanlarında PRM'siz deterministik adım çıkarımı ve yerel küçük modeller değerlendirilmez. |
| **DMR** (Li et al.) | 2026 (`arXiv:2602.02711`) | İngilizce | Kuantize + tam hassasiyetli LLM | Gizli durum tabanlı GRPO yönlendiriciyle kritik ajan adımlarında karma hassasiyet geçişi | RQ4 | Aynı modelin farklı hassasiyet sürümleri arasında geçiş yapar; heterojen katmanlar, Türkçe araç çağrısı şema güvencesi ve OpenAI ağ geçidi uyumluluğu sunmaz. |

---

## Araştırma Sorusu Bazında "En Yakın Çalışma ve Fark" (Tek Satır)

- **RQ1 (Zorluk temelli yönlendirme):** En yakın çalışmalar *RouteLLM* (Ong et al., ICLR 2025) ve *A Unified Approach to Routing and Cascading* (Dekoninck et al., 2024); SAYZEK-ATP bunlardan Türkçe şablon ve kaynak grubu sızıntısız 2/3-oracle kıyaslaması (`TR-RouteBench`), ikili maliyet görünümü (`$/1M` token + GPU-saniye) ve ön-kayıtlı non-inferiority (`δ_max = 3`) çerçevesiyle ayrılır.
- **RQ2 (Türkçe morfolojiye duyarlı önbellek):** En yakın çalışmalar *vCache* (Schroeder et al., ICLR 2026), *MeanCache* (Gill et al., IEEE IPDPS 2025) ve olumsuzluk odağında *NevIR* (Weller et al., EACL 2024); SAYZEK-ATP bunlardan Türkçe eklemeli morfolojiye özgü (olumsuzluk, kişi, kip, yeterlilik, soru eki) sert negatif kıyaslaması (`TR-CacheBench`), hafif morfoloji guard'ı ve kiracı/çok-turlu izolasyon politikasıyla ayrılır.
- **RQ3 (Önbellek × Yönlendirici etkileşimi):** En yakın çalışmalar katmanlı/güvenli önbellek tarafında *Krites* (Singh et al., 2026) ve *SafeCache* (Pan et al., 2026); SAYZEK-ATP bunlardan önbellek+guard × yönlendirici bileşenlerini parametrik tekrar oranları altında 2×2 faktöriyel deneyle ayrıştırarak önbelleğin yönlendiricinin marjinal kazancı üzerindeki toplanamaz etkisini Türkçe'de ölçmesiyle ayrılır.
- **RQ4 (Adım düzeyi ajan yönlendirmesi):** En yakın çalışmalar *AgentRouter* (Paul & Nandy, AgenticUQ @ ICML 2026), *TwinRouterBench* (Yang et al., 2026), *TRIM* (Kapoor et al., 2026) ve *DMR* (Li et al., 2026); SAYZEK-ATP adım düzeyi yönlendirme fikrini yeni bir buluş olarak iddia etmez, bunu Türkçe araçlı görevlerde ve yerel küçük/orta modellerde `messages[]`/`tools` çıkarımı ile deterministik `tool_calls` şema doğrulaması altında yeniden değerlendirir.

---

## RQ4 Metni Son Hali (Literatür Çakışması Sonrası Konumlandırma)

Çok adımlı ajan hatlarında adım tipine göre farklı modeller kullanma fikri İngilizce ve yüksek kapasiteli modellerde *AgentRouter*, *TwinRouterBench*, *TRIM* ve *DMR* tarafından ortaya konmuştur. Bu nedenle SAYZEK-ATP, RQ4'ü özgün bir fikir iddiası yerine **Türkçe ve yerel küçük/orta modellerde koşullu bir yeniden değerlendirme** olarak tanımlar:

- **Resmi RQ4 Sorusu:** *"Türkçe ve yerel küçük modellerde, adım düzeyi yönlendirme maliyet–başarı dengesini iyileştirir mi?"*
- **Mimari ve Çıkarım Kuralı ([ADR-008](adr/0008-agent-plan-and-execute-step-inference.md)):** Yalnızca **LangGraph `plan-and-execute`** mimarisinde (planlama → büyük, araç çağrısı → orta ve şema hatasında üst katmana yükseltme, araç sonrası özet → küçük) koşulur; adım tipi birincil olarak `messages[]` ve `tools` yapısından çıkarılır (`X-Agent-Step` isteğe bağlı ipucudur).
- **Koşulluluk (Faz 1.9 / T09 Ocak Kapısı):** 20 görevlik pilotta küçük/orta katmanın geçerli `tool_calls` üretim oranı ve adım çıkarım doğruluğu önceden belirlenen eşiği aşamazsa RQ4 orta–büyük katman karşılaştırmasına indirilir veya keşifsel bulgu olarak raporlanır.

---

## Doğrulanmış Kaynakça

1. L. Chen, M. Zaharia, J. Zou. *FrugalGPT: How to Use Large Language Models While Reducing Cost and Improving Performance.* TMLR, 2024 (`arXiv:2305.05176`).
2. D. Ding, A. Mallick, C. Wang, R. Sim, S. Mukherjee, V. Rühle, L. Lakshmanan, A. H. Awadallah. *Hybrid LLM: Cost-Efficient and Quality-Aware Query Routing.* ICLR, 2024 (`arXiv:2404.14618`).
3. Q. J. Hu, J. Bieker, X. Li, N. Jiang, B. Keigwin, G. Ranganath, K. Keutzer, S. K. Upadhyay. *RouterBench: A Benchmark for Multi-LLM Routing System.* 2024 (`arXiv:2403.12031`).
4. I. Ong, A. Almahairi, V. Wu, W.-L. Chiang, T. Wu, J. E. Gonzalez, M. W. Kadous, I. Stoica. *RouteLLM: Learning to Route LLMs with Preference Data.* ICLR, 2025 (`arXiv:2406.18665`).
5. P. Aggarwal, A. Madaan, A. Anand, S. P. Potharaju, S. Mishra, P. Zhou, A. Gupta, D. Rajagopal, K. Kappaganthu, Y. Yang, S. Upadhyay, Mausam, F. Mana. *AutoMix: Automatically Mixing Language Models.* NeurIPS, 2024 (`arXiv:2310.12963`).
6. J. Dekoninck, M. Baader, M. Vechev. *A Unified Approach to Routing and Cascading for LLMs.* 2024 (`arXiv:2410.10347`).
7. A. Yüksel, A. Köksal, L. K. Şenel, A. Korhonen, H. Schütze. *TurkishMMLU: Measuring Massive Multitask Language Understanding in Turkish.* Findings of EMNLP, 2024 (`arXiv:2407.12402`).
8. Y. A. Er, İ. Kesen, G. Şahin, A. Erdem. *Cetvel: A Unified Benchmark for Evaluating Language Understanding, Generation and Cultural Capacity of LLMs for Turkish.* 2025 / EACL 2026 (`arXiv:2508.16431`).
9. F. Bang, D. Feng. *GPTCache: An Open-Source Semantic Cache for LLM Applications Enabling Faster Answers and Cost Savings.* NLP-OSS @ EMNLP, 2023.
10. W. Gill, M. Elidrisi, P. Kalapatapu, A. Ahmed, A. Anwar, M. A. Gulzar. *MeanCache: User-Centric Semantic Caching for LLM Web Services.* IEEE IPDPS, 2025 (`arXiv:2403.02694`).
11. L. G. Schroeder, A. Desai, A. Cuadron, K. Chu, S. Liu, M. Zhao, S. Krusche, A. Kemper, M. Zaharia, J. E. Gonzalez. *vCache: Verified Semantic Prompt Caching.* ICLR, 2026 (`arXiv:2502.03771`).
12. O. Weller, D. Lawrie, B. Van Durme. *NevIR: Negation in Neural Information Retrieval.* EACL, 2024 (`arXiv:2305.07614`).
13. L. Wang, N. Yang, X. Huang, L. Yang, R. Majumder, F. Wei. *Multilingual E5 Text Embeddings: A Technical Report.* 2024 (`arXiv:2402.05672`).
14. A. A. Akın, M. A. Akın. *Zemberek, an open source NLP framework for Turkic Languages.* 2007.
15. A. K. Singh, H. Wang, L. N. S. Attaluri, T. Chiam, W. Zhu. *Krites: Asynchronous Verified Semantic Caching for Tiered LLM Architectures.* 2026 (`arXiv:2602.13165`).
16. S. Pan, Z. Tian, W. Chen, Z. Chen, D. Li. *Beyond Query Similarity: Safety-Conditioned Cache Routing for LLM Response Reuse (SafeCache).* 2026 (`arXiv:2601.23088`).
17. B. Atalar, S. Beyene, X. Liu, C. Joe-Wong. *Multi-Turn Semantic Caching for Low-Cost LLM Serving.* 2026 (`arXiv:2611.01077`).
18. R. K. Paul, S. Nandy. *AgentRouter: Heterogeneous Model Routing for Cost-Optimal Multi-Step Agentic Workflows.* AgenticUQ Workshop @ ICML, 2026 (`arXiv:2609.22951`).
19. P. Yang, W. Chen, T. Yang, P. Feng, J. Xing, W. Guo. *TwinRouterBench: Fast Static and Live Dynamic Evaluation for Realistic Agentic LLM Routing.* 2026 (`arXiv:2605.18859`).
20. U. Kapoor et al. *TRIM: Hybrid Inference via Targeted Stepwise Routing in Multi-Step Reasoning Tasks.* 2026 (`arXiv:2601.10245`).
21. Y. Li, J. Deng, J. Hu, T. Chen, S. Wang, H. Yang. *Dynamic Mixed-Precision Routing for Efficient Multi-step LLM Interaction (DMR).* 2026 (`arXiv:2602.02711`).
