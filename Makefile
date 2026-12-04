.PHONY: setup lint typecheck test test-contract test-pilot check dev pilot reproduce regenerate clean

setup:
	uv sync --python 3.12 --all-groups --extra pilot
	uv run python -m nltk.downloader punkt_tab

lint:
	uv run ruff check src tests scripts
	uv run ruff format --check src tests scripts

typecheck:
	uv run mypy src/sayzek
	uv run mypy --strict --explicit-package-bases scripts

test:
	uv run pytest -m "not contract and not pilot" --cov-branch --cov-fail-under=85 --cov-report=json:coverage.json
	uv run python scripts/check_coverage.py coverage.json

test-contract:
	uv run pytest tests/contract

test-pilot:
	SAYZEK_REQUIRE_PILOT=1 uv run pytest -m pilot --no-cov -q -rs

check: lint typecheck test test-contract test-pilot

dev:
	uv run uvicorn sayzek.gateway.app:app --host 127.0.0.1 --port 8000

pilot:
	uv run sayzek eval run configs/experiments/pilot-b0-b1.yaml

reproduce:
	uv run python scripts/reproduce.py

regenerate:
	@echo "ERROR: L2 GPU regeneration (make regenerate) is scheduled for Phase 4 after frozen datasets and vLLM layers are locked." >&2
	@exit 1

clean:
	rm -rf .mypy_cache .pytest_cache .ruff_cache .coverage htmlcov coverage.xml coverage.json dist build
