.PHONY: setup lint typecheck test test-contract test-pilot check dev pilot reproduce regenerate clean

setup:
	uv sync --python 3.12 --all-groups

lint:
	uv run ruff check src tests scripts
	uv run ruff format --check src tests scripts

typecheck:
	uv run mypy src/sayzek
	uv run mypy --strict --explicit-package-bases scripts

test:
	uv run pytest -m "not contract and not pilot"

test-contract:
	uv run pytest tests/contract

test-pilot:
	uv run pytest -m pilot

check: lint typecheck test test-contract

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
	rm -rf .mypy_cache .pytest_cache .ruff_cache .coverage htmlcov coverage.xml dist build
