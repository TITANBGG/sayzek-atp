| Stage | N | Mean (ms) | P50 (ms) | P95 (ms) | P99 (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| normalize | 500 | 0.0962 | 0.0805 | 0.1582 | 0.2586 |
| embed_cpu | - | TODO(ölçülecek) | TODO(ölçülecek) | TODO(ölçülecek) | TODO(ölçülecek) |
| embed_cuda | - | TODO(ölçülecek) | TODO(ölçülecek) | TODO(ölçülecek) | TODO(ölçülecek) |
| embed_remote_evren_api | 500 | 351.7891 | 374.7380 | 646.4605 | 820.8940 |
| pipeline_embed_remote_evren_api | 500 | 236.6473 | 202.8450 | 486.2247 | 657.5575 |

- `cpu_count`: `16`
- `cpu_quantization_config`: `avx2`
- `onnxruntime_version`: `None`
- `optimum_version`: `None`
- `platform`: `Windows-11-10.0.26300-SP0`
- `processor`: `Intel64 Family 6 Model 141 Stepping 1, GenuineIntel`
- `python`: `3.12.10`
- `sentence_transformers_version`: `None`
- `torch_version`: `None`
- `transformers_version`: `None`
