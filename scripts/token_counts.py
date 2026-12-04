"""Export measured EVREN prompt-token counts for pilot items (Faz 1.6 estimator check).

Reads the immutable output store and the pilot JSONL and writes one row per (item, tier) with
the measured `prompt_tokens` and the request's serialized character length. No prompt or
response text is written, so the export can be committed as a regression fixture.
"""

from __future__ import annotations

import argparse
import json
import logging
from collections.abc import Sequence
from pathlib import Path

from sayzek.store.parquet_store import ImmutableParquetStore

logger = logging.getLogger(__name__)


def request_messages_json(prompt: str) -> str:
    """Serialize the messages exactly as the collector sends them (one user message)."""
    return json.dumps([{"role": "user", "content": prompt}], ensure_ascii=False)


def export_counts(store_dir: Path, pilot_path: Path) -> list[dict[str, object]]:
    """Return sorted `{item_id, tier, model_revision, messages_chars, prompt_tokens}` rows."""
    prompts: dict[str, str] = {}
    for line in pilot_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            item = json.loads(line)
            prompts[str(item["item_id"])] = str(item["prompt"])
    rows: dict[tuple[str, str], dict[str, object]] = {}
    for record in ImmutableParquetStore(store_dir).iter_all():
        if record.item_id not in prompts or record.tokens_in <= 0:
            continue
        rows[(record.item_id, record.tier)] = {
            "item_id": record.item_id,
            "tier": record.tier,
            "model_revision": record.model_revision,
            "messages_chars": len(request_messages_json(prompts[record.item_id])),
            "prompt_tokens": record.tokens_in,
        }
    return [rows[key] for key in sorted(rows)]


def main(argv: Sequence[str] | None = None) -> int:
    """CLI: export counts to a JSON file."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=Path, default=Path("runs/store"))
    parser.add_argument("--pilot", type=Path, default=Path("data/pilot/route_pilot.jsonl"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    rows = export_counts(args.store, args.pilot)
    if not rows:
        logger.error("No measured pilot records found in %s", args.store)
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    logger.info("Wrote %d rows to %s", len(rows), args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
