"""Score the train/val prompts with RouteLLM's pretrained BERT router (baseline B3a).

No model runs on the local machine (ADR-004). `export` writes a small kit with this file and the
prompts; `score` runs on Kaggle, where torch and transformers are preinstalled. The file imports
nothing from the project, so it can be uploaded alone. The score is computed exactly as in
RouteLLM's `BERTRouter.calculate_strong_win_rate`: one prompt at a time, cut at 512 tokens.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import logging
import math
import shutil
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

MODEL = "routellm/bert_gpt4_augmented"
REVISION = "86237e3df400762178ea98379477b8296e66d5e4"
MAX_TOKENS = 512

# prompt -> logits of the three labels, and the length of the prompt in tokens
Classify = Callable[[str], tuple[Sequence[float], int]]


def strong_win_rate(logits: Sequence[float]) -> float:
    """Chance that the strong model wins: one minus the labels `tie` and `weak model wins`."""
    peak = max(logits)
    weights = [math.exp(value - peak) for value in logits]
    return 1.0 - sum(weights[-2:]) / sum(weights)


def export_kit(data_path: Path, out_dir: Path) -> None:
    """Write the prompts without golds, next to a copy of this file."""
    rows = [json.loads(line) for line in data_path.read_text("utf-8").splitlines() if line]
    out_dir.mkdir(parents=True)
    with (out_dir / "questions.jsonl").open("x", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            question = {"item_id": row["item_id"], "prompt": row["prompt"]}
            handle.write(json.dumps(question, ensure_ascii=False) + "\n")
    shutil.copyfile(__file__, out_dir / Path(__file__).name)
    logger.info("Wrote %d prompts to %s", len(rows), out_dir)


def load_classifier() -> tuple[Classify, dict[str, Any]]:
    """Load the pinned checkpoint and describe the environment."""
    torch: Any = importlib.import_module("torch")
    transformers: Any = importlib.import_module("transformers")
    device = "cuda" if torch.cuda.is_available() else "cpu"
    tokenizer = transformers.AutoTokenizer.from_pretrained(MODEL, revision=REVISION)
    model = transformers.AutoModelForSequenceClassification.from_pretrained(
        MODEL, revision=REVISION, num_labels=3
    )
    model.to(device).eval()

    def classify(prompt: str) -> tuple[Sequence[float], int]:
        inputs = tokenizer(prompt, return_tensors="pt", truncation=True, max_length=MAX_TOKENS)
        with torch.no_grad():
            logits = model(**inputs.to(device)).logits[0]
        return [float(value) for value in logits], len(tokenizer(prompt)["input_ids"])

    return classify, {
        "device": device,
        "torch": torch.__version__,
        "transformers": transformers.__version__,
    }


def score_questions(questions: Path, out_dir: Path, classify: Classify) -> dict[str, Any]:
    """Write one win rate per question and return the run summary."""
    rows = [json.loads(line) for line in questions.read_text("utf-8").splitlines() if line]
    out_dir.mkdir(parents=True, exist_ok=True)
    truncated = 0
    with (out_dir / "routellm_scores.jsonl").open("x", encoding="utf-8", newline="\n") as handle:
        for number, row in enumerate(rows, 1):
            logits, tokens = classify(row["prompt"])
            truncated += tokens > MAX_TOKENS
            score = {
                "item_id": row["item_id"],
                "prompt_sha256": hashlib.sha256(row["prompt"].encode()).hexdigest(),
                "win_rate": strong_win_rate(logits),
                "tokens": tokens,
            }
            handle.write(json.dumps(score) + "\n")
            if number % 250 == 0:
                logger.info("%d / %d", number, len(rows))
    return {
        "model": MODEL,
        "revision": REVISION,
        "questions": len(rows),
        "questions_sha256": hashlib.sha256(questions.read_bytes()).hexdigest(),
        "truncated": truncated,
    }


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint: `export` locally, `score` on Kaggle."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("export", help="Write the upload kit")
    export.add_argument("--data", type=Path, required=True)
    export.add_argument("--out-dir", type=Path, required=True)
    score = commands.add_parser("score", help="Score the prompts of the kit with the model")
    score.add_argument("--questions", type=Path, required=True)
    score.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "export":
        export_kit(args.data, args.out_dir)
        return 0
    classify, environment = load_classifier()
    manifest = {**score_questions(args.questions, args.out_dir, classify), **environment}
    with (args.out_dir / "routellm_manifest.json").open("x", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2)
    logger.info("Done: %s", manifest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
