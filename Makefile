# make check: everything a release needs except the benchmark.
PY := uv run --quiet python

.PHONY: check test typecheck lint frontend typescript rust rust-mir charon charon-rust coverage fuzz rust-fuzz typescript-fuzz bench bench-check tla build-docs deploy-docs tour

check: test typecheck lint frontend typescript rust

test:
	$(PY) -m unittest discover -s tests

typecheck:
	uv run --quiet mypy --strict src tests examples fuzz bench
	uv run --quiet pyright src
	uv run --quiet ty check --error-on-warning src tests examples fuzz bench scripts

lint:
	uv run --quiet ruff check src tests examples fuzz bench scripts
	uv run --quiet ruff format --check src tests examples fuzz bench scripts

frontend:
	$(PY) -m temporal_typing -q examples

# the TypeScript front-end's tests, and its examples read
typescript:
	cd typescript && { [ -d node_modules ] || npm ci; } && npm test && node dist/src/cli.js -q examples

# the Rust front-end's tests and lints, and its examples run and read
rust:
	cd rust && cargo fmt --all --check && cargo clippy --workspace --all-targets -- -D warnings && cargo test --workspace
	cd rust && for e in temporal-typing/examples/*.rs; do cargo run -q --example $$(basename $$e .rs) || exit 1; done
	cd rust && cargo run -q -p temporal-typing-frontend -- -q --source temporal-typing/examples

# the branch coverage of the tests, with the lines and branches they miss
coverage:
	uv run --quiet coverage run -m unittest discover -s tests
	uv run --quiet coverage report -m --skip-covered

fuzz:
	$(PY) fuzz/mutate.py --rounds 3000 --seed 1 --execute
	$(PY) fuzz/values.py --rounds 20000 --seed 1

# random Rust specifications, explored as rustc runs them, read from source and checked by TANNY through the IR
TANNY ?= tanny
rust-fuzz:
	python3 rust/fuzz/diff.py --tanny $(TANNY) --runs 20 --seed 1 --source --playback

# the Rust examples, tests/mir and random specifications with their bodies as rustc's MIR, which CHARON writes, checked by TANNY
CHARON ?= charon
rust-mir:
	cd rust && CHARON=$(CHARON) TANNY=$(TANNY) cargo test -p temporal-typing-frontend --test examples
	CHARON=$(CHARON) python3 rust/fuzz/diff.py --tanny $(TANNY) --runs 5 --seed 1 --playback

# Charon at the commit the Rust front-end reads rustc's MIR of, built into
# build/charon with the nightly Rust it needs, which it runs with too
CHARON_REV := 64152f23c410b2b38a408bf76a0d18fc6eb99551
CHARON_RUST := nightly-2026-11-25
charon: charon-rust build/charon/charon

charon-rust:
	rustup toolchain install $(CHARON_RUST) --profile minimal -c rustc-dev,llvm-tools,rust-src

build/charon/charon:
	rm -rf build/charon && mkdir -p build/charon && git init -q build/charon/src
	cd build/charon/src && git fetch -q --depth 1 https://github.com/AeneasVerif/charon $(CHARON_REV) && git checkout -q FETCH_HEAD && git submodule update -q --init --depth 1
	cd build/charon/src/charon && cargo +$(CHARON_RUST) build --release --target-dir ../../target
	cp build/charon/target/release/charon build/charon/target/release/charon-driver build/charon/
	rm -rf build/charon/src build/charon/target

# every lesson of the tour in Python and in TypeScript, checked by TANNY: the two agree
tour:
	cd typescript && { [ -d node_modules ] || npm ci; } && npm run -s build
	$(PY) scripts/check_tour.py --tanny $(TANNY)

# random TypeScript specifications, explored as node runs them and checked by TANNY through the IR
typescript-fuzz:
	cd typescript && { [ -d node_modules ] || npm ci; } && npm run build
	python3 typescript/fuzz/diff.py --tanny $(TANNY) --runs 20 --seed 1

bench:
	$(PY) bench/frontend.py --write

bench-check:
	$(PY) bench/frontend.py --check

# TLA+ tools 1.7.4, pinned by checksum: a release, as v1.8.0 is a prerelease
# whose jar is rebuilt in place, which the checksum then refuses; Java from JAVA
TLA_JAR := build/tla2tools.jar
TLA_URL := https://github.com/tlaplus/tlaplus/releases/download/v1.7.4/tla2tools.jar
TLA_SHA256 := 936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88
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
	cd typescript && { [ -d node_modules ] || npm ci; } && npm run -s build && npm run -s bundle
	uv run --quiet --only-group docs python scripts/build_docs.py $(DOCS_DIR)

deploy-docs: build-docs
	@sha=$$(git rev-parse --short HEAD); \
	name="$${GIT_AUTHOR_NAME:-$$(git config user.name || echo 'github-actions[bot]')}"; \
	email="$${GIT_AUTHOR_EMAIL:-$$(git config user.email || echo '41898282+github-actions[bot]@users.noreply.github.com')}"; \
	cd $(DOCS_DIR) && \
	git init -q -b gh-pages && \
	git add -A && \
	git -c user.name="$$name" -c user.email="$$email" commit -qm "Deploy docs at $$sha" && \
	git push -qf "$(DOCS_REMOTE)" gh-pages
