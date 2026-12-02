"""Faz 0.12 independent evaluator data: Görev A import/validation, Görev B blinding, split.

Pure functions only; spreadsheet (.xlsx) I/O lives in ``scripts/cache_eval.py``. Sentence text is
never normalised here: spelling-variant pairs depend on exact casing and diacritics.
"""

import csv
import hashlib
import json
import random
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from sayzek.stats.agreement import cohen_kappa

TUR: tuple[str, ...] = ("ayni_anlam", "tuzak")
KATEGORI: tuple[str, ...] = (
    "yeniden_ifade",
    "yazim_farki",
    "olumsuzluk",
    "kisi",
    "zaman_kip",
    "yeterlilik_izin",
    "soru",
    "diger",
)
TUR_FOR_KATEGORI: dict[str, str] = {
    "yeniden_ifade": "ayni_anlam",
    "yazim_farki": "ayni_anlam",
    **{k: "tuzak" for k in ("olumsuzluk", "kisi", "zaman_kip", "yeterlilik_izin", "soru", "diger")},
}
TARGET_COUNTS: dict[str, int] = {
    "yeniden_ifade": 14,
    "yazim_farki": 6,
    "olumsuzluk": 8,
    "kisi": 8,
    "zaman_kip": 8,
    "yeterlilik_izin": 8,
    "soru": 8,
}
DIGER_MAX = 10
LABELS: tuple[str, ...] = ("evet", "hayir", "emin_degilim")
LABEL_FOR_TUR: dict[str, str] = {"ayni_anlam": "evet", "tuzak": "hayir"}
HEADER_KEYS: frozenset[str] = frozenset({"no", "sira"})
PREREG_START = "<!-- cache-eval-hashes:start -->"
PREREG_END = "<!-- cache-eval-hashes:end -->"


@dataclass(frozen=True)
class Issue:
    """A validation finding; data is reported, never silently corrected."""

    level: Literal["error", "warning"]
    author: str
    message: str


@dataclass(frozen=True)
class EvalPair:
    """One Görev A sentence pair as written by an evaluator."""

    pair_id: str
    author: str
    no: int
    tur: str
    kategori: str
    cumle_1: str
    cumle_2: str
    not_: str
    duzeltme: str
    provenance: str
    flags: tuple[str, ...] = ()

    def to_record(self) -> dict[str, Any]:
        """Return the JSONL record using the Turkish ``not`` column name."""
        return {
            "pair_id": self.pair_id,
            "author": self.author,
            "no": self.no,
            "tur": self.tur,
            "kategori": self.kategori,
            "cumle_1": self.cumle_1,
            "cumle_2": self.cumle_2,
            "not": self.not_,
            "duzeltme": self.duzeltme,
            "provenance": self.provenance,
            "flags": list(self.flags),
        }


@dataclass(frozen=True)
class KeyEntry:
    """Secret mapping from a blind sheet row back to its source pair."""

    labeler: str
    sira: int
    pair_id: str
    swapped: bool


@dataclass(frozen=True)
class LabeledPair:
    """Author intent joined with the blind label given by the other evaluator."""

    pair_id: str
    author: str
    labeler: str
    tur: str
    kategori: str
    label: str
    flags: tuple[str, ...] = field(default=())

    @property
    def agree(self) -> bool | None:
        """Whether the blind label matches author intent; ``None`` for ``emin_degilim``."""
        if self.label == "emin_degilim":
            return None
        return LABEL_FOR_TUR.get(self.tur) == self.label


# --- reading -----------------------------------------------------------------------------------


def _detect_delimiter(lines: Sequence[str]) -> str:
    for line in lines:
        head = line.lstrip("﻿").strip().strip('"').lower()
        if any(head.startswith(key) for key in HEADER_KEYS):
            return ";" if line.count(";") > line.count(",") else ","
    return ","


def read_csv_matrix(path: Path) -> list[list[str]]:
    """Read a UTF-8 (optionally BOM) CSV with ``,`` or ``;`` delimiter into a cell matrix."""
    text = path.read_text(encoding="utf-8-sig")
    delimiter = _detect_delimiter(text.splitlines())
    return [list(row) for row in csv.reader(text.splitlines(), delimiter=delimiter)]


def rows_from_matrix(matrix: Sequence[Sequence[str]]) -> list[dict[str, str]]:
    """Locate the header row (first cell ``no`` or ``sira``) and return trimmed data rows.

    Rows whose only non-empty cell is the leading number are template padding and are skipped.
    """
    header_index = next(
        (
            i
            for i, row in enumerate(matrix)
            if row and row[0].strip().lstrip("﻿").lower() in HEADER_KEYS
        ),
        None,
    )
    if header_index is None:
        msg = "No header row starting with 'no' or 'sira' found"
        raise ValueError(msg)
    header = [cell.strip().lstrip("﻿").lower() for cell in matrix[header_index]]
    rows: list[dict[str, str]] = []
    for raw in matrix[header_index + 1 :]:
        cells = [cell.strip() for cell in raw] + [""] * (len(header) - len(raw))
        if not any(cells[1:]):
            continue
        rows.append({name: cells[i] for i, name in enumerate(header) if name})
    return rows


# --- Görev A -----------------------------------------------------------------------------------


def parse_pairs(
    rows: Sequence[Mapping[str, str]],
    *,
    author: str,
    provenance: str,
    flags_by_no: Mapping[int, Sequence[str]],
) -> tuple[list[EvalPair], list[Issue]]:
    """Convert data rows into pairs, reporting per-row errors without changing any value."""
    pairs: list[EvalPair] = []
    issues: list[Issue] = []

    def error(message: str) -> None:
        issues.append(Issue("error", author, message))

    for row in rows:
        raw_no = row.get("no", "")
        try:
            no = int(float(raw_no))
        except ValueError:
            error(f"invalid no {raw_no!r}")
            continue
        tur, kategori = row.get("tur", ""), row.get("kategori", "")
        c1, c2 = row.get("cumle_1", ""), row.get("cumle_2", "")
        if tur not in TUR:
            error(f"no={no}: invalid tur {tur!r}")
        if kategori not in KATEGORI:
            error(f"no={no}: invalid kategori {kategori!r}")
        if tur in TUR and kategori in KATEGORI and TUR_FOR_KATEGORI[kategori] != tur:
            error(f"no={no}: tur {tur} does not match kategori {kategori}")
        if not c1 or not c2:
            error(f"no={no}: empty sentence")
        elif c1 == c2:
            error(f"no={no}: cumle_1 and cumle_2 are identical")
        pairs.append(
            EvalPair(
                pair_id=f"{author}-{no:03d}",
                author=author,
                no=no,
                tur=tur,
                kategori=kategori,
                cumle_1=c1,
                cumle_2=c2,
                not_=row.get("not", ""),
                duzeltme=row.get("duzeltme", ""),
                provenance=provenance,
                flags=tuple(flags_by_no.get(no, ())),
            )
        )
    return pairs, issues


def _pair_key(pair: EvalPair) -> frozenset[str]:
    return frozenset((pair.cumle_1, pair.cumle_2))


def validate_set(pairs: Sequence[EvalPair], *, author: str) -> list[Issue]:
    """Check one evaluator's set against the Görev A plan (counts, '?' rule, duplicates)."""
    issues: list[Issue] = []
    counts = Counter(p.kategori for p in pairs)
    for kategori, expected in TARGET_COUNTS.items():
        if counts[kategori] != expected:
            message = f"count {kategori}={counts[kategori]}, expected {expected}"
            issues.append(Issue("warning", author, message))
    if counts["diger"] > DIGER_MAX:
        message = f"count diger={counts['diger']}, expected 0-{DIGER_MAX}"
        issues.append(Issue("warning", author, message))
    soru = [p for p in pairs if p.kategori == "soru"]
    without_q = sum(1 for p in soru if "?" not in p.cumle_1 + p.cumle_2)
    if soru and without_q * 2 < len(soru):
        message = f"soru: {len(soru)} pairs, only {without_q} without '?' (need at least half)"
        issues.append(Issue("warning", author, message))
    ids = Counter(p.pair_id for p in pairs)
    for pair_id, n in ids.items():
        if n > 1:
            issues.append(Issue("error", author, f"pair_id {pair_id} appears {n} times"))
    seen: dict[frozenset[str], str] = {}
    for pair in pairs:
        key = _pair_key(pair)
        if key in seen:
            issues.append(Issue("warning", author, f"duplicate pair {seen[key]} / {pair.pair_id}"))
        else:
            seen[key] = pair.pair_id
    return issues


def find_cross_duplicates(pairs: Sequence[EvalPair]) -> list[Issue]:
    """Report order-insensitive exact duplicate pairs written by different evaluators."""
    first: dict[frozenset[str], EvalPair] = {}
    issues: list[Issue] = []
    for pair in pairs:
        key = _pair_key(pair)
        other = first.get(key)
        if other is None:
            first[key] = pair
        elif other.author != pair.author:
            message = f"cross-set duplicate pair {other.pair_id} / {pair.pair_id}"
            issues.append(Issue("warning", "*", message))
    return issues


# --- Görev B -----------------------------------------------------------------------------------


def build_blind(
    pairs: Sequence[EvalPair], *, assignments: Mapping[str, str], seed: int
) -> tuple[dict[str, list[list[str]]], list[KeyEntry]]:
    """Build shuffled, sentence-order-randomised blind sheets.

    ``assignments`` maps labeler code to the author whose pairs they label. Sheet rows are
    ``[sira, cumle_a, cumle_b, etiket, not]`` with empty label/note cells; no metadata is exposed.
    """
    rng = random.Random(seed)
    sheets: dict[str, list[list[str]]] = {}
    key: list[KeyEntry] = []
    for labeler in sorted(assignments):
        author = assignments[labeler]
        if author == labeler:
            msg = f"Labeler {labeler} cannot label their own pairs"
            raise ValueError(msg)
        source = sorted((p for p in pairs if p.author == author), key=lambda p: p.no)
        order = list(source)
        while len(order) > 1 and order == source:
            rng.shuffle(order)
        rows: list[list[str]] = []
        for sira, pair in enumerate(order, start=1):
            swapped = rng.random() < 0.5
            a, b = (pair.cumle_2, pair.cumle_1) if swapped else (pair.cumle_1, pair.cumle_2)
            rows.append([str(sira), a, b, "", ""])
            key.append(KeyEntry(labeler=labeler, sira=sira, pair_id=pair.pair_id, swapped=swapped))
        sheets[labeler] = rows
    return sheets, key


def parse_labels(
    rows: Sequence[Mapping[str, str]], *, labeler: str
) -> tuple[dict[int, str], list[Issue]]:
    """Read ``sira``/``etiket`` columns; missing or invalid labels are reported, not guessed."""
    labels: dict[int, str] = {}
    issues: list[Issue] = []
    for row in rows:
        raw_sira = row.get("sira", "")
        try:
            sira = int(float(raw_sira))
        except ValueError:
            issues.append(Issue("error", labeler, f"invalid sira {raw_sira!r}"))
            continue
        label = row.get("etiket", "").strip().lower()
        if not label:
            issues.append(Issue("warning", labeler, f"sira={sira}: missing label"))
        elif label not in LABELS:
            issues.append(Issue("error", labeler, f"sira={sira}: invalid label {label!r}"))
        else:
            labels[sira] = label
    return labels, issues


def join_labels(
    key: Sequence[KeyEntry],
    labels_by_labeler: Mapping[str, Mapping[int, str]],
    pairs: Sequence[EvalPair],
) -> list[LabeledPair]:
    """Join blind labels to source pairs through the secret key."""
    by_slot = {(k.labeler, k.sira): k for k in key}
    lookup = {p.pair_id: p for p in pairs}
    joined: list[LabeledPair] = []
    for labeler, labels in sorted(labels_by_labeler.items()):
        for sira, label in sorted(labels.items()):
            entry = by_slot.get((labeler, sira))
            if entry is None:
                msg = f"Label {labeler}/sira={sira} has no key entry"
                raise ValueError(msg)
            pair = lookup[entry.pair_id]
            joined.append(
                LabeledPair(
                    pair_id=pair.pair_id,
                    author=pair.author,
                    labeler=labeler,
                    tur=pair.tur,
                    kategori=pair.kategori,
                    label=label,
                    flags=pair.flags,
                )
            )
    return joined


def _agreement_block(items: Sequence[LabeledPair]) -> dict[str, Any]:
    scored = [x for x in items if x.agree is not None]
    agreed = sum(1 for x in scored if x.agree)
    kappa = None
    if scored:
        intent = [LABEL_FOR_TUR.get(x.tur, "?") for x in scored]
        kappa = cohen_kappa(intent, [x.label for x in scored])
    return {
        "n_total": len(items),
        "n_unsure": len(items) - len(scored),
        "n_scored": len(scored),
        "n_agree": agreed,
        "raw_agreement": agreed / len(scored) if scored else None,
        "kappa": kappa,
    }


def agreement_report(labeled: Sequence[LabeledPair]) -> dict[str, Any]:
    """Author–labeler agreement: kappa on evet/hayir, raw rate, per kategori/labeler, flags."""
    report = _agreement_block(labeled)

    def grouped(attr: str) -> dict[str, dict[str, Any]]:
        groups: dict[str, list[LabeledPair]] = defaultdict(list)
        for item in labeled:
            groups[str(getattr(item, attr))].append(item)
        out: dict[str, dict[str, Any]] = {}
        for name, items in sorted(groups.items()):
            block = _agreement_block(items)
            out[name] = {"n": block["n_scored"], "agree": block["n_agree"], **block}
        return out

    report["by_kategori"] = grouped("kategori")
    report["by_labeler"] = grouped("labeler")
    flag_names = sorted({f for x in labeled for f in x.flags})
    report["excluding_flags"] = {
        flag: _agreement_block([x for x in labeled if flag not in x.flags]) for flag in flag_names
    }
    return report


def split_agreeing(
    labeled: Sequence[LabeledPair],
    pairs: Sequence[EvalPair],
    *,
    seed: int,
    dev_fraction: float = 0.3,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Split agreeing pairs into dev/test per (author, kategori) stratum; return excluded rest."""
    lookup = {p.pair_id: p for p in pairs}
    strata: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    excluded: list[dict[str, Any]] = []
    for item in sorted(labeled, key=lambda x: x.pair_id):
        record = {**lookup[item.pair_id].to_record(), "labeler": item.labeler, "label": item.label}
        if item.agree:
            strata[(item.author, item.kategori)].append(record)
        else:
            excluded.append(record)
    dev: list[dict[str, Any]] = []
    test: list[dict[str, Any]] = []
    rng = random.Random(seed)
    for stratum in sorted(strata):
        records = list(strata[stratum])
        rng.shuffle(records)
        n_dev = int(len(records) * dev_fraction + 0.5)
        dev.extend(records[:n_dev])
        test.extend(records[n_dev:])
    dev.sort(key=lambda r: str(r["pair_id"]))
    test.sort(key=lambda r: str(r["pair_id"]))
    return dev, test, excluded


# --- files and pre-registration ----------------------------------------------------------------


def sha256_file(path: Path) -> str:
    """Return the SHA-256 hex digest of a file's bytes."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_jsonl(path: Path, records: Sequence[Mapping[str, Any]]) -> str:
    """Write records as UTF-8 JSONL (LF endings) and return the file's SHA-256."""
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in records)
    path.write_bytes(body.encode("utf-8"))
    return sha256_file(path)


def write_frozen_jsonl(path: Path, records: Sequence[Mapping[str, Any]]) -> str:
    """Write a frozen JSONL file; refuse to overwrite an existing one (``data/**/test/``)."""
    if path.exists():
        msg = f"Refusing to overwrite frozen file {path}"
        raise FileExistsError(msg)
    return write_jsonl(path, records)


def update_prereg_hashes(text: str, hashes: Mapping[str, str]) -> str:
    """Replace the block between the cache-eval hash markers in PREREG.md."""
    start, end = text.find(PREREG_START), text.find(PREREG_END)
    if start < 0 or end < start:
        msg = "PREREG cache-eval hash markers not found"
        raise ValueError(msg)
    lines = "".join(f"- `{name}`: `{digest}`\n" for name, digest in sorted(hashes.items()))
    return text[: start + len(PREREG_START)] + "\n" + lines + text[end:]
