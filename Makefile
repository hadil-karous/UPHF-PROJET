PYTHON ?= python
LINT_PATHS := exfmd tests/contract tests/sim tests/detect tests/eval tests/app tests/integration

.PHONY: install lint test test-all mvp all-small

install:
	$(PYTHON) -m pip install -e ".[dev]"

lint:
	$(PYTHON) -m ruff check $(LINT_PATHS)

test:
	$(PYTHON) -m pytest -m "not slow"

test-all:
	$(PYTHON) -m pytest

mvp:
	@echo "mvp: not yet implemented"
	@exit 1

all-small:
	@echo "all-small: not yet implemented"
	@exit 1
