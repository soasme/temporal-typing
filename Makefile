# make check: everything a release needs except the benchmark.
PY := uv run --quiet python

.PHONY: check test typecheck lint frontend fuzz bench bench-check

check: test typecheck lint frontend

test:
	$(PY) -m unittest discover -s tests

typecheck:
	uv run --quiet mypy --strict src tests examples fuzz bench
	uv run --quiet pyright src

lint:
	uv run --quiet ruff check src tests examples fuzz bench scripts
	uv run --quiet ruff format --check src tests examples fuzz bench scripts

frontend:
	$(PY) -m temporal_typing -q examples

fuzz:
	$(PY) fuzz/mutate.py --rounds 3000 --seed 1 --execute

bench:
	$(PY) bench/frontend.py --write

bench-check:
	$(PY) bench/frontend.py --check
