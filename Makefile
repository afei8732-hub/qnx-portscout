# PortScout — QNX 8.0 port-readiness analyzer
#
#   make build        lint + tests + wheel  (the "builds cleanly" gate)
#   make test         pytest
#   make lint         ruff check + format --check
#   make verify       re-check every rule against the QNX 8.0 documentation (needs network)
#   make demo         scan examples/linux-agent and write docs/demo/{report.html,report.json,qnx/}
#   make verify-qnx   cross-build the probe with a real SDP 8.0 (needs qcc; see qnx-verify.sh)
#
# Host tool only: there is nothing to cross-compile here. The runtime checks live in the
# generated qnx/probe/, which must be built and run on a QNX 8.0 target.

PY ?= python3
DIST ?= dist

.PHONY: all build test lint verify verify-qnx demo clean install help wheel

all: build

help:
	@sed -n "2,11p" Makefile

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

verify:
	$(PY) scripts/verify_rules.py

verify-qnx:
	bash scripts/qnx-verify.sh

demo: install
	@mkdir -p docs/demo
	-portscout scan examples/linux-agent --format html -o docs/demo/report.html
	-portscout scan examples/linux-agent --format json -o docs/demo/report.json
	-portscout scan examples/linux-agent --format sarif -o docs/demo/report.sarif
	-portscout generate examples/linux-agent --with-probe --force >/dev/null
	@echo "demo: docs/demo/report.html + examples/linux-agent/qnx/"

clean:
	rm -rf $(DIST) build *.egg-info src/*.egg-info .pytest_cache .ruff_cache out
