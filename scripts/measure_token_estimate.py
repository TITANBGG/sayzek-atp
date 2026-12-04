"""Measure EVREN prompt tokens on tool-schema and long-document requests (Faz 1.6).

The pilot check (`scripts/token_counts.py`) only covered short prompts without `tools`. This
script sends the exact collector request body (`build_effective_request_body`, tier
`extra_body` included) for RouteBench `train` items that carry tools and for the longest
`comparison` items, with `max_tokens=1` so no output budget is spent, and records
`usage.prompt_tokens` next to `sayzek.tokens.estimate_request_input_tokens`. Only counts are
written, never prompt text. `val` and `test` items are never sent.
"""

from __future__ import annotations

import argparse
import json
import logging
import time
from collections.abc import Callable, Collection, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from sayzek.config import load_yaml_config
from sayzek.sim import RouteItem, TierPricing, split_route_items
from sayzek.sim.b0_b1 import (
    build_effective_request_body,
    extract_item_tools,
    load_route_items,
    load_sampling_config,
    load_tier_pricing,
)
from sayzek.sim.collect import RETRYABLE_STATUS, _parse_retry_hint
from sayzek.sim.routebench import resolve_evren_credentials
from sayzek.tokens import estimate_request_input_tokens

logger = logging.getLogger(__name__)


def _request_chars(item: RouteItem) -> int:
    tools = extract_item_tools(item)
    messages = [{"role": "user", "content": item.prompt}]
    return len(json.dumps(messages, ensure_ascii=False)) + (
        len(json.dumps(tools, ensure_ascii=False)) if tools else 0
    )


def select_items(items: Sequence[RouteItem], *, n_tools: int, n_long: int) -> list[RouteItem]:
    """Pick `n_tools` tool items spread evenly over request length, then the `n_long` longest
    `comparison` prompts (longest first). Deterministic for a given item set."""
    with_tools = sorted(
        (it for it in items if extract_item_tools(it)),
        key=lambda it: (_request_chars(it), it.item_id),
    )
    if len(with_tools) < n_tools:
        msg = f"only {len(with_tools)} items with tool schemas, need {n_tools}"
        raise ValueError(msg)
    comparisons = sorted(
        (it for it in items if it.package == "comparison"),
        key=lambda it: (-len(it.prompt), it.item_id),
    )
    if len(comparisons) < n_long:
        msg = f"only {len(comparisons)} comparison items, need {n_long}"
        raise ValueError(msg)

    if n_tools == 1:
        tool_idx = [len(with_tools) - 1]
    else:
        last = len(with_tools) - 1
        tool_idx = sorted({round(i * last / (n_tools - 1)) for i in range(n_tools)})
    return [with_tools[i] for i in tool_idx] + comparisons[:n_long]


def _post_usage(
    client: httpx.Client,
    url: str,
    api_key: str,
    body: Mapping[str, Any],
    *,
    max_retries: int,
    timeout_s: float,
    sleep_fn: Callable[[float], None],
) -> int:
    headers = {"Authorization": f"Bearer {api_key}"}
    for attempt in range(max_retries + 1):
        try:
            resp = client.post(url, headers=headers, json=dict(body), timeout=timeout_s)
        except httpx.HTTPError as exc:
            if attempt >= max_retries:
                raise RuntimeError(f"EVREN request failed ({type(exc).__name__})") from exc
            sleep_fn(min(60.0, 2.0 * 2**attempt))
            continue
        if resp.status_code == 200:
            usage = resp.json().get("usage")
            if not isinstance(usage, dict) or "prompt_tokens" not in usage:
                msg = "EVREN response has no usage.prompt_tokens"
                raise RuntimeError(msg)
            return int(usage["prompt_tokens"])
        if resp.status_code in RETRYABLE_STATUS and attempt < max_retries:
            retry_after, _ = _parse_retry_hint(resp, datetime.now(UTC))
            delay = retry_after if retry_after is not None else 2.0 * 2**attempt
            logger.warning("EVREN %d, retry %d in %.0fs", resp.status_code, attempt + 1, delay)
            sleep_fn(min(120.0, delay))
            continue
        raise RuntimeError(f"EVREN HTTP {resp.status_code}: {resp.text[:200]}")
    raise RuntimeError("exhausted retries")


def measure_prompt_tokens(
    items: Sequence[RouteItem],
    tiers: Mapping[str, TierPricing],
    *,
    sampling_params: Mapping[str, Any],
    base_url: str,
    api_key: str,
    tier_sampling_params: Mapping[str, Mapping[str, Any]] | None = None,
    client: httpx.Client | None = None,
    max_retries: int = 12,
    timeout_s: float = 120.0,
    sleep_fn: Callable[[float], None] = time.sleep,
    done: Collection[tuple[str, str]] = (),
    on_row: Callable[[dict[str, Any]], None] | None = None,
) -> list[dict[str, Any]]:
    """Send each item to each tier once and return count-only rows (no text).

    `(item_id, tier)` pairs in `done` are skipped (resume); `on_row` sees every new row as soon
    as it is measured, so an interrupted run loses nothing.
    """
    url = f"{base_url.rstrip('/')}/chat/completions"
    per_tier = tier_sampling_params or {}
    owns = client is None
    http = client or httpx.Client()
    rows: list[dict[str, Any]] = []
    try:
        for n, item in enumerate(items, start=1):
            for tier_name, tier in tiers.items():
                if (item.item_id, tier_name) in done:
                    continue
                body = build_effective_request_body(
                    item=item,
                    tier=tier,
                    sampling_params=sampling_params,
                    tier_sampling_params=per_tier.get(tier_name),
                    request_logprobs=False,
                )
                body.pop("max_completion_tokens", None)
                body["max_tokens"] = 1
                tools = body.get("tools")
                row: dict[str, Any] = {
                    "item_id": item.item_id,
                    "package": item.package,
                    "tier": tier_name,
                    "model_revision": tier.revision,
                    "messages_chars": len(json.dumps(body["messages"], ensure_ascii=False)),
                    "tools_chars": len(json.dumps(tools, ensure_ascii=False)) if tools else 0,
                    "estimate": estimate_request_input_tokens(body),
                    "prompt_tokens": _post_usage(
                        http,
                        url,
                        api_key,
                        body,
                        max_retries=max_retries,
                        timeout_s=timeout_s,
                        sleep_fn=sleep_fn,
                    ),
                }
                rows.append(row)
                if on_row is not None:
                    on_row(row)
            if n % 10 == 0 or n == len(items):
                logger.info("measured %d/%d items", n, len(items))
    finally:
        if owns:
            http.close()
    return rows


def main(argv: Sequence[str] | None = None) -> int:
    """CLI: select train items, measure on EVREN, write the count-only fixture."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data/routebench/v1_draft.jsonl"))
    parser.add_argument("--models", type=Path, default=Path("configs/models.yaml"))
    parser.add_argument(
        "--experiment", type=Path, default=Path("configs/experiments/pilot-b0-b1.yaml")
    )
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--n-tools", type=int, default=40)
    parser.add_argument("--n-long", type=int, default=40)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    args = parser.parse_args(argv)

    train = split_route_items(load_route_items(args.data), seed=args.seed).train
    chosen = select_items(train, n_tools=args.n_tools, n_long=args.n_long)
    sampling, per_tier = load_sampling_config(load_yaml_config(args.experiment), args.experiment)
    base_url, api_key = resolve_evren_credentials(args.env_file)
    out: Path = args.out
    rows: list[dict[str, Any]] = json.loads(out.read_text(encoding="utf-8")) if out.exists() else []
    out.parent.mkdir(parents=True, exist_ok=True)
    if rows:
        logger.info("resuming: %d rows already measured", len(rows))

    def _save(row: dict[str, Any]) -> None:
        rows.append(row)
        rows.sort(key=lambda r: (str(r["item_id"]), str(r["tier"])))
        out.write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    measure_prompt_tokens(
        chosen,
        load_tier_pricing(args.models),
        sampling_params=sampling,
        tier_sampling_params=per_tier,
        base_url=base_url,
        api_key=api_key,
        done={(str(r["item_id"]), str(r["tier"])) for r in rows},
        on_row=_save,
    )
    logger.info("%d rows in %s", len(rows), out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
