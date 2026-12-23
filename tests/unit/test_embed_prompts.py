"""The embedding cache of the router, made against a fake server."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from scripts import embed_prompts
from scripts.derive_trainval_inputs import kept_embedding_lines
from scripts.evren_calls import EvrenCaller
from scripts.faz1_val_analysis import load_embedding_cache

from sayzek.sim import RouteItem


def _question(name: str, prompt: str | None = None) -> dict[str, Any]:
    return {
        "item_id": name,
        "package": "numeric",
        "prompt": prompt or f"{name} kaç eder?",
        "gold_answer": "1",
        "scorer_type": "numeric",
        "template_id": name,
        "source_group_id": name,
    }


class Server:
    """Returns the length of every prompt as its vector, in the wrong order."""

    def __init__(self) -> None:
        self.batches: list[list[str]] = []
        self.lose_one = False
        self.changes_revision = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert request.url.path == "/v1/embeddings"
        texts = body["input"]
        self.batches.append(texts)
        rows = [{"index": n, "embedding": [float(len(t)), 1.0]} for n, t in enumerate(texts)]
        version = len(self.batches) if self.changes_revision else ""
        return httpx.Response(
            200,
            json={
                "model": body["model"],
                "data": rows[::-1][int(self.lose_one) :],
                "usage": {
                    "prompt_tokens": 10 * len(texts),
                    "total_tokens": 10 * len(texts),
                    "evren": {"credits_charged_cr": "0.0001", "routed_model": f"vendor/e{version}"},
                },
            },
        )


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Server:
    fake = Server()

    def caller(base_url: str, api_key: str) -> EvrenCaller:
        assert (base_url, api_key) == ("http://evren.test/v1", "key")
        return EvrenCaller(base_url, api_key, transport=httpx.MockTransport(fake))

    monkeypatch.setattr(embed_prompts, "EvrenCaller", caller)
    monkeypatch.setenv("SAYZEK_UPSTREAM_BASE_URL", "http://evren.test/v1")
    monkeypatch.setenv("SAYZEK_UPSTREAM_API_KEY", "key")
    return fake


def _run(tmp_path: Path, *files: list[dict[str, Any]]) -> Path:
    paths = []
    for number, rows in enumerate(files):
        path = tmp_path / f"part{number}.jsonl"
        path.write_text("".join(json.dumps(r) + "\n" for r in rows), "utf-8")
        paths.append(str(path))
    out = tmp_path / "out"
    assert embed_prompts.main(["--data", *paths, "--out-dir", str(out), "--batch-size", "2"]) == 0
    return out


def test_the_analysis_reads_the_cache_of_all_given_files(tmp_path: Path, server: Server) -> None:
    train = [_question("a"), _question("bb"), _question("ccc")]
    test = [_question("dddd"), _question("copy", prompt="a kaç eder?")]
    out = _run(tmp_path, train, test)

    items = [RouteItem.model_validate(row) for row in (*train, *test)]
    vectors, manifest = load_embedding_cache(
        out / "embeddings.jsonl", out / "embedding_manifest.json", items
    )
    assert vectors == {it.item_id: [float(len(it.prompt)), 1.0] for it in items}
    asked = {it.item_id: it.prompt for it in items}
    assert len(kept_embedding_lines(out / "embeddings.jsonl", asked)) == 5
    # The same prompt is embedded once.
    assert sorted(len(batch) for batch in server.batches) == [2, 2]
    assert manifest["model"] == "qwen3-embedding-8b"
    assert manifest["revisions"] == ["qwen3-embedding-8b@vendor/e"]
    assert manifest["total_tokens"] == 40
    assert manifest["credits_cr"] == pytest.approx(0.0002)
    # Cost per question, also when questions share a prompt.
    assert manifest["mean_tokens"] == 10
    first = (tmp_path / "part0.jsonl").read_bytes()
    assert manifest["sources"][str(tmp_path / "part0.jsonl")] == hashlib.sha256(first).hexdigest()


def test_a_short_answer_leaves_no_cache_behind(tmp_path: Path, server: Server) -> None:
    server.lose_one = True

    with pytest.raises(ValueError, match="2 prompts, 1 vectors"):
        _run(tmp_path, [_question("a"), _question("b")])
    assert not (tmp_path / "out").exists()


def test_vectors_of_two_revisions_are_not_mixed(tmp_path: Path, server: Server) -> None:
    server.changes_revision = True

    with pytest.raises(ValueError, match=r"vendor/e1.*vendor/e2"):
        _run(tmp_path, [_question("a"), _question("b"), _question("c")])
    assert not (tmp_path / "out").exists()


def test_an_existing_folder_is_refused_before_any_call(tmp_path: Path, server: Server) -> None:
    (tmp_path / "out").mkdir()

    with pytest.raises(FileExistsError):
        _run(tmp_path, [_question("a")])
    assert server.batches == []


def test_a_question_in_two_files_is_refused(tmp_path: Path, server: Server) -> None:
    with pytest.raises(ValueError, match="twice"):
        _run(tmp_path, [_question("a")], [_question("a")])
    assert server.batches == []
