PY ?= python3
# Run modules via src/ on the path. This is the reliable path on Python 3.14, whose
# hidden-.pth security change makes setuptools editable installs (and thus the `codeagent`
# console script) silently no-op. On py3.11/3.12, `pip install -e .` + `codeagent ...` also work.
RUN := PYTHONPATH=src $(PY)
.DEFAULT_GOAL := help

help:  ## show targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  %-16s %s\n",$$1,$$2}'

install:  ## editable install (console script; works on py3.11/3.12)
	$(PY) -m pip install -e .

dev:  ## install dev tools (pytest, ruff)
	$(PY) -m pip install -e '.[dev]'

swebench:  ## install SWE-bench loading extra (datasets) — needs a py3.11/3.12 env
	$(PY) -m pip install -e '.[swebench]'

test:  ## run unit tests
	$(RUN) -m pytest -q

demo:  ## prove the sandbox contract (Docker; use RUNNER=local to skip Docker)
	$(RUN) -m codeagent sandbox demo $(if $(RUNNER),--runner $(RUNNER),)

solve-demo:  ## run the agent loop on the demo task with a scripted solve (no Ollama)
	$(RUN) -m codeagent solve --task demo --mock --runner local

redis-up:  ## start the redis coordination container
	docker compose up -d redis

orch-demo:  ## best-of-N fan-out on the demo task, local backend, mock client
	$(RUN) -m codeagent orch run --n 3 --client mock --backend local --workers 2

worker:  ## run a redis-backend worker, e.g. make worker ID=w1
	$(RUN) -m codeagent worker $(if $(ID),--id $(ID),)

serve:  ## serve the API (+ built dashboard if present) on :8000
	$(RUN) -m codeagent serve

dashboard-install:  ## install the dashboard's npm deps (once)
	npm --prefix dashboard install

dashboard-build:  ## build the dashboard into dashboard/dist
	npm --prefix dashboard run build

dashboard-dev:  ## run the dashboard dev server (proxies /api to :8000)
	npm --prefix dashboard run dev

run:  ## run the CLI, e.g. make run ARGS="config"
	$(RUN) -m codeagent $(ARGS)

build-sandbox:  ## build the base sandbox image
	docker build -f Dockerfile.sandbox -t codeagent-sandbox:latest .

bench-select:  ## sample a SWE-bench Lite dev subset (N=25)
	$(RUN) -m codeagent bench select --n $(or $(N),25)

lint:  ## ruff check
	$(PY) -m ruff check src tests

clean:  ## remove build/test caches
	rm -rf build dist *.egg-info .pytest_cache
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
