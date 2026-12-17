"""Select the immutable T09 v1 pilot from the pinned, train-only release."""

import argparse
import asyncio
import hashlib
import json
import logging
import random
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from sayzek.sim.agent_tools import ToolEpisode, reference_call
from sayzek.sim.b0_b1 import RouteItem
from sayzek.sim.splits import connected_component_ids

TRAIN = Path("runs/release/tr-routebench-v1-draft4-trainval/items/train.jsonl")
TRAIN_SHA = "e32a0843255edd56b85727d6cd9bd45ce0a26c15cc20f148107cd6f41f72a710"
PILOT = Path("data/t09/pilot_tasks_v1.jsonl")
QUOTAS = {5: 3, 4: 7, 3: 5, 2: 5}


def train_items(rows: Sequence[dict[str, Any]]) -> list[RouteItem]:
    """Reject mixed inputs before constructing components over all train packages."""
    if not rows or any(r.get("split") != "train" for r in rows):
        raise ValueError("Only train rows may be sampled")
    if len({r["item_id"] for r in rows}) != len(rows):
        raise ValueError("Duplicate training ID")
    return [
        RouteItem.model_validate(
            {
                **r,
                "agent_spec": json.loads(r["agent_spec_json"])
                if r.get("agent_spec_json")
                else None,
            }
        )
        for r in rows
    ]


def select(items: list[RouteItem]) -> list[dict[str, Any]]:
    """Sample feasible tasks longest-first with no component reuse."""
    components = connected_component_ids(items)
    groups: dict[int, list[RouteItem]] = {k: [] for k in QUOTAS}
    for item in sorted(items, key=lambda i: i.item_id):
        if item.package != "agent" or not item.agent_spec:
            continue
        try:
            episode = ToolEpisode(item.agent_spec)
        except ValueError:
            continue
        for idx, step in enumerate(episode.expected):
            episode.execute(reference_call(step, idx))
        if episode.score() == 100 and len(episode.expected) in groups:
            groups[len(episode.expected)].append(item)
    rng = random.Random(42)
    used: set[int] = set()
    selected = []
    for length, count in QUOTAS.items():
        pool = groups[length]
        logging.info("length=%d eligible=%d", length, len(pool))
        rng.shuffle(pool)
        for item in pool:
            group = components[item.item_id]
            if group in used:
                continue
            used.add(group)
            selected.append(
                {
                    "split": "train",
                    "component_id": group,
                    **item.model_dump(
                        include={
                            "item_id",
                            "template_id",
                            "source_group_id",
                            "package",
                            "prompt",
                            "scorer_type",
                            "gold_answer",
                            "agent_spec",
                        }
                    ),
                }
            )
            count -= 1
            if not count:
                break
        if count:
            raise ValueError(f"Insufficient distinct train components for {length} steps")
    return sorted(selected, key=lambda r: r["item_id"])


def build(source: Path, output: Path) -> None:
    """Pin input bytes and write once, with canonical LF on every platform."""
    data = source.read_bytes()
    if hashlib.sha256(data).hexdigest() != TRAIN_SHA:
        raise ValueError("Unexpected train SHA-256")
    rows = select(train_items([json.loads(line) for line in data.splitlines()]))
    content = "".join(
        json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n" for r in rows
    ).encode()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as stream:
        stream.write(content)
    logging.info("tasks=%d sha256=%s", len(rows), hashlib.sha256(content).hexdigest())


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=PILOT)
    asyncio.run(asyncio.to_thread(build, TRAIN, parser.parse_args().output))
