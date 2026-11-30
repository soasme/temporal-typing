# make check: everything a release needs except the benchmark.
PY := uv run --quiet python

.PHONY: check test typecheck lint frontend coverage fuzz bench bench-check tla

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

# the branch coverage of the tests, with the lines and branches they miss
coverage:
	uv run --quiet coverage run -m unittest discover -s tests
	uv run --quiet coverage report -m --skip-covered

fuzz:
	$(PY) fuzz/mutate.py --rounds 3000 --seed 1 --execute
	$(PY) fuzz/values.py --rounds 20000 --seed 1

bench:
	$(PY) bench/frontend.py --write

bench-check:
	$(PY) bench/frontend.py --check

# TLA+ tools 1.8.0, pinned by checksum; Java from JAVA
TLA_JAR := build/tla2tools.jar
TLA_URL := https://github.com/tlaplus/tlaplus/releases/download/v1.8.0/tla2tools.jar
TLA_SHA256 := df7cef5d37bcca879817424c001696e07fd094d68a72690449af3045fd972469
JAVA ?= java

# the TLA+ models of the semantics, and the bugs planted in them and in tests/reference.py
tla: $(TLA_JAR)
	$(PY) tests/tla/check.py "$(JAVA) -XX:+UseParallelGC -cp $(abspath $(TLA_JAR)) tlc2.TLC"

$(TLA_JAR):
	mkdir -p $(dir $@)
	curl -fsSL -o $@.tmp $(TLA_URL)
	echo "$(TLA_SHA256)  $@.tmp" | shasum -a 256 -c -
	mv $@.tmp $@
