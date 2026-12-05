.PHONY: setup check lint typecheck test test-oracle bench run docker-build wordcount freeze-check clean

IMAGE := yubi-pricing:latest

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

test-oracle:
	uv sync --frozen --group oracle
	uv run pytest -q -m oracle

bench:
	uv run python scripts/bench.py

docker-build:
	docker build -t $(IMAGE) .

# THE one-command run required by the challenge (< 3 minutes)
run: docker-build
	mkdir -p out
	docker run --rm -v "$(CURDIR)/out:/app/out" $(IMAGE)

wordcount:
	python3 scripts/wordcount.py SUBMISSION.md

freeze-check:
	python3 scripts/freeze_check.py

clean:
	rm -rf out .pytest_cache .mypy_cache .ruff_cache .hypothesis
