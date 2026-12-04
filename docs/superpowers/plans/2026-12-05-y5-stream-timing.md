# Y5 Stream Timing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Add `stage_ms.upstream_wait` and `stage_ms.ttft` for streamed pass-through requests (telemetry schema `1.1`).

**Architecture:** Local accumulators in `_handle_streaming_completion` time each `anext(stream_iter)` (incl. priming) and stamp the first content-bearing chunk; `build_record` copies them into `StageTimings`.

**Tech Stack:** Python 3.12, FastAPI/Starlette, pydantic, pytest.

**Spec:** `docs/superpowers/specs/2026-12-05-y5-stream-timing-design.md`

## Global Constraints
- `TELEMETRY_SCHEMA_VERSION = "1.1"`; new fields `float | None`, `ge=0`, default `None`.
- `upstream` semantics unchanged; non-stream and cascade paths leave new fields `None`.
- mypy strict on `gateway`, `telemetry`.

## Review Focus
- Slow client must not inflate `upstream_wait` (test: `test_slow_client_not_counted_in_upstream_wait`).
- Role-only first chunk must not set `ttft` (test: `test_ttft_skips_role_only_chunk`).
- Chunk split mid-line: content detection uses complete SSE lines only (existing `sse_tail` handling).
- Old `1.0` records without fields still parse (test: `test_stage_timings_old_record_parses`).
- Disconnect before first token → `ttft` `None`, record still written.

---

### Task 1: schema + gateway timing
**Files:** Modify `src/sayzek/telemetry/schema.py`, `src/sayzek/gateway/app.py`, `tests/fixtures/mock_provider.py` (`stream_chunk_delay_s`, mode `role_first_stream`); Create `tests/unit/test_gateway_stream_timing.py`.
**Produces:** `StageTimings.ttft`, `StageTimings.upstream_wait`; `_line_has_token(line: str) -> bool` in `app.py`.
Tests: slow client (ASGI send sleeps 50 ms/body, 4 chunks) → `upstream_wait < 40`, `upstream > 100`; slow upstream (30 ms/chunk) → `upstream_wait >= 90`; role-first with 50 ms/chunk → `ttft >= 90`; non-stream → both `None`; old record parses; schema `1.1`.

### Task 2: docs
Update `docs/phases/faz-1.md` 1.7 note, `IDEAS.md` Y5 line (done), `docs/reports/audit/faz0-gateway/07-final.md` Y5 row status, `docs/metrics.md` if it lists `stage_ms`.
