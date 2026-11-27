# PortScout — QNX 8.0 port-readiness analyzer
#
#   make build        lint + tests + wheel  (the "builds cleanly" gate)
#   make test         pytest
#   make lint         ruff
#   make examples     regenerate examples/ reports from pinned upstream clones
#   make screenshots  re-render screenshots/ from the HTML report + CLI output
#   make verify-qnx   build & run the QNX 8.0 probe on a QEMU image (needs SDP 8.0)
#
# Host tool only: there is nothing to cross-compile here. `make verify-qnx`
# is the target that talks to a real QNX 8.0 toolchain; see scripts/qnx-verify.sh.

PY ?= python3
DIST ?= dist

.PHONY: all build test lint typecheck examples screenshots verify-qnx clean install help

all: build

help:
	@sed -n '2,12p' Makefile

build: lint test wheel
	@echo "build: OK"

lint:
	$(PY) -m ruff check src scripts tests
	$(PY) -m ruff format --check src scripts tests

test:
	$(PY) -m pytest -q

wheel:
	$(PY) -m pip wheel . -w $(DIST) --no-deps -q
	@ls -1 $(DIST)/portscout-*.whl

install:
	$(PY) -m pip install -e . -q --break-system-packages || $(PY) -m pip install -e . -q

examples:
	$(PY) scripts/build_examples.py --all

screenshots:
	$(PY) scripts/render_screenshots.py

verify-qnx:
	bash scripts/qnx-verify.sh

clean:
	rm -rf $(DIST) build *.egg-info src/*.egg-info .pytest_cache .ruff_cache out
