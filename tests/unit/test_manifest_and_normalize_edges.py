"""Edge-case tests for git manifest detection and Turkish normalizer options."""

from pathlib import Path

from sayzek.manifest import create_manifest, get_git_state
from sayzek.normalize import NormalizeOptions, normalize_turkish

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_get_git_state_repo_and_non_git(tmp_path: Path) -> None:
    """get_git_state detects repo HEAD commit and falls back safely outside git."""
    commit, _dirty = get_git_state(REPO_ROOT)
    assert len(commit) == 40
    assert all(ch in "0123456789abcdef" for ch in commit)

    unknown_commit, unknown_dirty = get_git_state(tmp_path)
    assert unknown_commit == "unknown"
    assert unknown_dirty is True

    cfg = tmp_path / "exp.yaml"
    cfg.write_text("seed: 1\n", encoding="utf-8")
    data = tmp_path / "data.jsonl"
    data.write_text("{}\n", encoding="utf-8")
    manifest = create_manifest(
        config_path=cfg,
        data_version="v0",
        data_path=data,
        models=[],
        prompt_version="v0",
        scorer_version="v0",
        seed=1,
    )
    assert len(manifest.git_commit) == 40


def test_normalizer_empty_whitespace_urls_and_option_flags() -> None:
    """Normalizer handles empty strings, balanced URL parens, and option flags cleanly."""
    assert normalize_turkish("") == ""
    assert normalize_turkish("   \t\n  ") == ""

    wiki = (
        "Bakınız (https://Example.COM/Ankara_(il)_(TR)) ve https://TR.WIKIPEDIA.ORG/wiki/İstanbul."
    )
    out = normalize_turkish(wiki)
    assert "(https://Example.COM/Ankara_(il)_(TR))" in out
    assert "https://TR.WIKIPEDIA.ORG/wiki/İstanbul" in out
    assert out.startswith("bakınız (")

    def fail_if_called(_s: str) -> str:
        raise AssertionError("Ablation callable must not run when flag is False")

    opts_off = NormalizeOptions(
        deasciify=False,
        stem=False,
        deasciifier=fail_if_called,
        stemmer=fail_if_called,
    )
    assert normalize_turkish("İSTANBUL   100 TL", opts_off) == "istanbul 100 tl"

    opts_preserve = NormalizeOptions(
        lowercase=False,
        collapse_whitespace=False,
        normalize_punctuation=False,
    )
    assert normalize_turkish("“MERHABA”   Dünya", opts_preserve) == "“MERHABA”   Dünya"
