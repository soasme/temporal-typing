# make check: everything a release needs except the benchmark.
PY := uv run --quiet python

.PHONY: check test typecheck lint frontend coverage fuzz bench bench-check tla build-docs deploy-docs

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

# Documentation site deployed to gh-pages (https://temporal-typing.julin.ai)
DOCS_DIR := build/site
DOCS_DOMAIN := temporal-typing.julin.ai
DOCS_REMOTE ?= $(shell git remote get-url origin)

build-docs:
	rm -rf $(DOCS_DIR) && mkdir -p $(DOCS_DIR)
	cp -R docs/. $(DOCS_DIR)/
	cp -R examples $(DOCS_DIR)/examples
	rm -rf $(DOCS_DIR)/examples/__pycache__
	printf '%s\n' "$(DOCS_DOMAIN)" > $(DOCS_DIR)/CNAME
	printf '<!DOCTYPE html><meta charset="utf-8"><meta http-equiv="refresh" content="0; url=tour/"><title>A Tour of Temporal Typing</title><script>location.replace("tour/");</script><p><a href="tour/">A Tour of Temporal Typing</a></p>\n' > $(DOCS_DIR)/index.html
	touch $(DOCS_DIR)/.nojekyll

deploy-docs: build-docs
	@sha=$$(git rev-parse --short HEAD); \
	name="$${GIT_AUTHOR_NAME:-$$(git config user.name || echo 'github-actions[bot]')}"; \
	email="$${GIT_AUTHOR_EMAIL:-$$(git config user.email || echo '41898282+github-actions[bot]@users.noreply.github.com')}"; \
	cd $(DOCS_DIR) && \
	git init -q -b gh-pages && \
	git add -A && \
	git -c user.name="$$name" -c user.email="$$email" commit -qm "Deploy docs at $$sha" && \
	git push -qf "$(DOCS_REMOTE)" gh-pages
