# Local quality gates (Actions is billing-locked; `make check` is the gate of record).
PY ?= python
NPM ?= npm
FE := frontend

.PHONY: check backend frontend lint format-check typecheck test secret-scan fe-install fe-lint fe-typecheck fe-test fe-build install

check: secret-scan backend frontend
	@echo "make check: ALL GATES PASSED"

install:
	$(PY) -m pip install -e ".[dev]"
	cd $(FE) && $(NPM) ci --no-audit --no-fund

backend: lint format-check typecheck test

lint:
	$(PY) -m ruff check backend

format-check:
	$(PY) -m ruff format --check backend

typecheck:
	$(PY) -m mypy

test:
	$(PY) -m pytest --cov --cov-report=term

secret-scan:
	$(PY) backend/scripts/secret_scan.py

frontend: fe-lint fe-typecheck fe-test fe-build

fe-lint:
	cd $(FE) && $(NPM) run -s lint

fe-typecheck:
	cd $(FE) && $(NPM) run -s typecheck

fe-test:
	cd $(FE) && $(NPM) run -s test

fe-build:
	cd $(FE) && $(NPM) run -s build
