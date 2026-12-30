"""Single-file demo page (Faz 3.6): how the gateway decided on a request, and the RQ1 trade-off.

    uv run --extra demo python -m streamlit run scripts/demo.py

The page is an ordinary client of the local gateway. The decision comes from the gateway's
telemetry file, which holds no question text. The chart shows the published validation table, so
that tab also works without a gateway. The key is read from `SAYZEK_DEMO_API_KEY`.
"""

import asyncio
import csv
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from scripts.load_test import check_base_url

from sayzek.config import load_yaml_config
from sayzek.gateway.routing import AUTO_MODEL
from sayzek.telemetry import TelemetryRecord, hash_text, read_records

KEY_ENV = "SAYZEK_DEMO_API_KEY"
POLICIES = Path("docs/reports/olcumler/2026-12-24-1.4-orta-katman/tablolar/policies.csv")
TIERS = {"small": "küçük", "medium": "orta", "large": "büyük"}
FALLBACKS = {
    "timeout": "embedding zamanında gelmedi",
    "embedding": "embedding alınamadı",
    "load": "yönlendirici dosyası yüklenemedi",
    "content": "son mesaj yalnızca metin değil",
    "too_long": "metin yönlendirici için çok uzun",
    "score": "yönlendirici puan veremedi",
}
LABELS = {
    "B0_small": "Hep küçük",
    "always_medium": "Hep orta",
    "B1_large": "Hep büyük",
    "B3b_knn_embedding": "En yakın komşu",
    "B3c_rule_router": "Anahtar kelime kuralı",
    "B3c_two_stage": "Öğrenen yönlendirici",
    "task_type_rule_predicted": "Görev türü kuralı",
    "B4_cascade": "Cascade",
    "B6_oracle": "Kusursuz seçim (üst sınır)",
}
LEFT_LABELS = ("Hep büyük", "Görev türü kuralı", "Anahtar kelime kuralı")
STAGES = {
    "embed": "Embedding",
    "search": "Önbellek araması",
    "verify": "Önbellek doğrulaması",
    "route": "Yönlendirme",
    "upstream": "Model",
    "total": "Toplam",
}


@dataclass(frozen=True)
class Answer:
    """One reply of the gateway with its telemetry row."""

    text: str
    error: str | None
    trace: TelemetryRecord | None


def find_trace(path: Path, seen: int, prompt: str) -> TelemetryRecord | None:
    """Return the newest row of this prompt written after the first `seen` rows."""
    if not path.exists():
        return None
    wanted = hash_text(f"user:{prompt}")  # as the gateway writes it for one user message
    rows = [row for row in read_records(path)[seen:] if row.prompt_sha256 == wanted]
    return rows[-1] if rows else None


def error_text(response: httpx.Response, model: str) -> str:
    """Explain a refused request; the usual one is a gateway with routing switched off."""
    try:
        detail = response.json()["error"]
        code, message = str(detail.get("code")), str(detail.get("message"))
    except (ValueError, KeyError, TypeError, AttributeError):
        code, message = "", response.text[:300]
    if model == AUTO_MODEL and code == "model_not_found":
        return "Ağ geçidinde yönlendirme kapalı. configs/gateway.yaml: routing.enabled: true"
    return f"HTTP {response.status_code}: {message}"


async def ask(
    base_url: str,
    key: str,
    model: str,
    prompt: str,
    telemetry: Path,
    transport: httpx.AsyncBaseTransport | None = None,
) -> Answer:
    """Send one question to the local gateway and look up what it decided."""
    check_base_url(base_url)
    seen = len(read_records(telemetry)) if telemetry.exists() else 0
    body = {"model": model, "messages": [{"role": "user", "content": prompt}]}
    headers = {"Authorization": f"Bearer {key}"}
    text, error = "", None
    try:
        async with httpx.AsyncClient(
            base_url=base_url, headers=headers, timeout=620.0, transport=transport
        ) as client:
            response = await client.post("/v1/chat/completions", json=body)
        if response.status_code == 200:
            text = str(response.json()["choices"][0]["message"].get("content") or "")
        else:
            error = error_text(response, model)
    except httpx.HTTPError as exc:
        error = f"Ağ geçidine ulaşılamadı ({type(exc).__name__})"
    deadline = time.perf_counter() + 2.0
    trace = find_trace(telemetry, seen, prompt)
    while trace is None and error is None and time.perf_counter() < deadline:
        await asyncio.sleep(0.05)  # the row is written after the reply
        trace = find_trace(telemetry, seen, prompt)
    return Answer(text, error, trace)


def decision_text(trace: TelemetryRecord) -> str:
    """Explain the recorded decision in one Turkish sentence."""
    route = trace.route_decision or ""
    tier = TIERS.get(trace.tier or "", trace.tier or "bilinmeyen")
    if route == "cache_hit":
        return "Yanıt önbellekten geldi, model çağrılmadı."
    if route.startswith("router:fallback:"):
        reason = FALLBACKS.get(route.split(":")[2], route)
        return f"Yönlendirici karar veremedi ({reason}); yedek olarak {tier} katman kullanıldı."
    if route.startswith("router:"):
        chosen = route.split(":")[2]
        return f"Yönlendirici {TIERS.get(chosen, chosen)} katmanı seçti."
    if route.startswith("cascade"):
        hops = int((trace.scores or {}).get("escalations", 0))
        return f"Cascade {hops} kez üst katmana geçti; yanıtı {tier} katman verdi."
    return f"İstek doğrudan {tier} katmana gitti."


def chart_rows(path: Path) -> list[dict[str, Any]]:
    """Return score and cost, as a share of "always large", of the labelled policies."""
    with path.open(encoding="utf-8", newline="") as handle:
        return [
            {
                "policy": LABELS[row["policy"]],
                "score": float(row["macro"]),
                "cost_pct": round(100.0 - float(row["saving_vs_b1_pct"] or 0.0), 2),
            }
            for row in csv.DictReader(handle)
            if row["policy"] in LABELS
        ]


def chart_spec() -> dict[str, Any]:
    """Return the Vega-Lite scatter: cost on a log axis, score, one highlighted policy."""
    position = {
        "x": {
            "field": "cost_pct",
            "type": "quantitative",
            "scale": {"type": "log", "domain": [1, 130]},
            "axis": {"values": [1, 2, 5, 10, 20, 50, 100], "grid": False},
            "title": "Maliyet, hep büyük modelin yüzdesi (logaritmik)",
        },
        "y": {
            "field": "score",
            "type": "quantitative",
            "scale": {"domain": [74, 96]},
            "title": "Puan (0–100)",
        },
    }
    left = {"field": "policy", "oneOf": list(LEFT_LABELS)}
    text = {"field": "policy", "type": "nominal"}
    tooltip = [
        {"field": "policy", "type": "nominal", "title": "Politika"},
        {"field": "score", "type": "quantitative", "title": "Puan"},
        {"field": "cost_pct", "type": "quantitative", "title": "Maliyet (%)"},
    ]
    highlight = {
        "condition": {"test": "datum.policy == 'Görev türü kuralı'", "value": "#2a78d6"},
        "value": "#8a8a86",
    }
    return {
        "height": 420,
        "encoding": position,
        "layer": [
            {
                "mark": {"type": "point", "filled": True, "size": 130, "opacity": 1},
                "encoding": {"color": highlight, "tooltip": tooltip},
            },
            {
                "transform": [{"filter": left}],
                "mark": {"type": "text", "align": "right", "dx": -10, "fontSize": 13},
                "encoding": {"text": text},
            },
            {
                "transform": [{"filter": {"not": left}}],
                "mark": {"type": "text", "align": "left", "dx": 10, "fontSize": 13},
                "encoding": {"text": text},
            },
        ],
    }


def _request_tab(st: Any, telemetry: Path) -> None:
    """Draw the question box, the answer and the decision."""
    key = os.environ.get(KEY_ENV, "")
    if not key:
        st.warning(f"Soru sormak için {KEY_ENV} ortam değişkenini tanımlayıp sayfayı yeniden aç.")
    registry = os.environ.get("SAYZEK_GATEWAY_MODELS", "configs/models.yaml")
    tiers = load_yaml_config(Path(registry))["tiers"]
    models = {
        f"{TIERS[tier]} katman": entry.get("id", entry["name"]) for tier, entry in tiers.items()
    }
    choice = st.selectbox("Kim yanıtlasın?", ["Yönlendirici seçsin", *models])
    base_url = st.text_input("Ağ geçidi", "http://127.0.0.1:8000")
    prompt = st.text_area("Soru", "Bir ürün 480 TL. %15 indirimden sonra fiyatı kaç TL olur?")
    if not st.button("Sor", type="primary", disabled=not key) or not prompt.strip():
        return
    try:
        with st.spinner("Yanıt bekleniyor. Düşünen modeller birkaç dakika sürebilir."):
            answer = asyncio.run(
                ask(base_url, key, models.get(choice, AUTO_MODEL), prompt, telemetry)
            )
    except ValueError as exc:
        st.error(str(exc))
        return
    if answer.error:
        st.error(answer.error)
    else:
        st.text(answer.text)
    trace = answer.trace
    if trace is None:
        if not answer.error:
            st.info("Bu isteğin karar kaydı bulunamadı.")
        return
    st.subheader("Karar")
    st.write(decision_text(trace))
    score = (trace.scores or {}).get("small_sufficiency_score")
    cells = [
        ("Süre", f"{trace.stage_ms.total / 1000:.1f} sn"),
        ("Maliyet", f"{trace.cost.usd:.6f} CR"),
        ("Token, giren / çıkan", f"{trace.tokens_in} / {trace.tokens_out}"),
        ("Küçük model yeter puanı", "–" if score is None else f"{score:.2f}"),
    ]
    for column, (label, value) in zip(st.columns(len(cells)), cells, strict=True):
        column.metric(label, value)
    timings = trace.stage_ms.model_dump()
    st.dataframe(
        [
            {"Aşama": name, "Süre (ms)": round(timings[stage], 1)}
            for stage, name in STAGES.items()
            if timings[stage] is not None
        ],
        hide_index=True,
    )


def main() -> None:
    """Draw the page."""
    import streamlit as st

    st.set_page_config(page_title="SAYZEK-ATP", layout="wide")
    st.title("SAYZEK-ATP")
    st.caption("Türkçe istekler için model yönlendiren ağ geçidi. Araştırma prototipi.")
    settings = load_yaml_config(Path("configs/gateway.yaml"))
    request_tab, chart_tab = st.tabs(["Bir soru sor", "Kalite ve maliyet"])
    with request_tab:
        _request_tab(st, Path(settings["telemetry_path"]))
    with chart_tab:
        rows = chart_rows(POLICIES)
        st.subheader(
            "Görev türü kuralı, büyük modelin maliyetinin yaklaşık yirmide biriyle çalışıyor"
        )
        st.vega_lite_chart(rows, chart_spec(), width="stretch")
        st.caption(
            "Doğrulama bölümü, 239 soru. Test bölümü henüz açılmadı. "
            "Karşılaştırma soruları yargıç puanını beklediği için hesapta yok."
        )
        st.dataframe(
            [
                {"Politika": r["policy"], "Puan": r["score"], "Maliyet (%)": r["cost_pct"]}
                for r in rows
            ],
            hide_index=True,
        )


if __name__ == "__main__":
    main()
