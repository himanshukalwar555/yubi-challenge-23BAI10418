.PHONY: setup check coverage lint typecheck test test-oracle bench run docker-build wordcount freeze-check clean

IMAGE := yubi-pricing:0.1.0

setup:
	uv sync --frozen

lint:
	uv run ruff check src tests scripts
	uv run ruff format --check src tests scripts

typecheck:
	uv run mypy src

test:
	uv run pytest -q

check: lint typecheck test

coverage:
	uv run pytest -q --cov=yubi_pricing --cov-report=term-missing

test-oracle:
	uv sync --frozen --group oracle
	uv run pytest -q -m oracle

bench:
	uv run python scripts/bench.py

docker-build:
	docker build -t $(IMAGE) .

# THE one-command run required by the challenge (< 3 minutes)
# (no `mkdir -p out`: under Windows cmd.exe it fails when out/ exists; docker -v creates it)
# `make run DATA=<dir>`: price your own data; <dir> must hold portfolio.json, quotes.csv,
# curve.csv and demand.csv. It is mounted read-only in place of data/sample.
DATA ?=
run: docker-build
ifeq ($(strip $(DATA)),)
	docker run --rm -v "$(CURDIR)/out:/app/out" $(IMAGE)
else
	docker run --rm -v "$(abspath $(DATA)):/app/data/sample:ro" -v "$(CURDIR)/out:/app/out" $(IMAGE)
endif

wordcount:
	uv run python scripts/wordcount.py SUBMISSION.md

freeze-check:
	uv run python scripts/freeze_check.py

clean:
	rm -rf out .pytest_cache .mypy_cache .ruff_cache .hypothesis
