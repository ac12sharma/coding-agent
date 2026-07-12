"""Central configuration, loaded from env (prefix ``CODEAGENT_``) with an optional .env file.

Only the sandbox fields are exercised in Phase 0; the LLM and budget fields are declared
now so the pluggable brain (Ollama <-> Anthropic) is a single config switch later on.
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from pathlib import Path

_PREFIX = "CODEAGENT_"


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        # env already set (e.g. real shell env) wins over .env
        os.environ.setdefault(key.strip(), val.split("#", 1)[0].strip())


def _s(name: str, default: str) -> str:
    return os.environ.get(_PREFIX + name, default)


def _i(name: str, default: int) -> int:
    try:
        return int(os.environ.get(_PREFIX + name, default))
    except (TypeError, ValueError):
        return int(default)


def _f(name: str, default: float) -> float:
    try:
        return float(os.environ.get(_PREFIX + name, default))
    except (TypeError, ValueError):
        return float(default)


@dataclass(frozen=True)
class Config:
    # ---- Agent brain: pluggable, used from Phase 1 ----
    llm_provider: str = "ollama"  # "ollama" (local, $0) | "anthropic" (frontier, paid)
    ollama_base_url: str = "http://localhost:11434"
    agent_model: str = "qwen2.5-coder:3b"  # instruct model, right-sized for 8GB M1; bump via env
    anthropic_model: str = "claude-sonnet-5"  # target of the one-line swap

    # ---- Retrieval embeddings (pluggable, like the LLM) ----
    embedder_backend: str = "fastembed"  # fastembed (onnx, light) | sentence-transformers (torch)
    embed_model: str = "BAAI/bge-small-en-v1.5"

    # ---- Sandbox: used now ----
    sandbox_runner: str = "docker"  # "docker" (isolated) | "local" (host, no isolation)
    sandbox_image: str = "codeagent-sandbox:latest"
    sandbox_memory: str = "2g"
    sandbox_cpus: float = 1.0
    sandbox_network: str = "none"
    sandbox_workdir: str = "/repo"
    sandbox_timeout_sec: int = 900

    # ---- Best-of-N / budgets: used from Phase 1/3 ----
    best_of_n: int = 3
    max_steps: int = 40
    no_progress_limit: int = 3  # stop after this many consecutive steps with no usable tool call

    # ---- Orchestrator (Phase 3) ----
    redis_url: str = "redis://localhost:6379/0"
    lease_ttl_sec: int = 60  # attempt lease TTL; heartbeats refresh it while a worker is alive
    heartbeat_sec: int = 15
    max_attempt_retries: int = 2  # requeues before dead-letter
    per_instance_token_cap: int = 300_000
    per_run_token_cap: int = 2_000_000
    max_tokens: int = 4096
    per_attempt_timeout_sec: int = 1200
    inference_concurrency: int = 1  # 8GB M1 fits ~one local model at a time

    @classmethod
    def load(cls, dotenv: str | os.PathLike[str] | None = ".env") -> "Config":
        if dotenv:
            _load_dotenv(Path(dotenv))
        return cls(
            llm_provider=_s("LLM_PROVIDER", cls.llm_provider),
            ollama_base_url=_s("OLLAMA_BASE_URL", cls.ollama_base_url),
            agent_model=_s("AGENT_MODEL", cls.agent_model),
            anthropic_model=_s("ANTHROPIC_MODEL", cls.anthropic_model),
            embedder_backend=_s("EMBEDDER_BACKEND", cls.embedder_backend),
            embed_model=_s("EMBED_MODEL", cls.embed_model),
            sandbox_runner=_s("SANDBOX_RUNNER", cls.sandbox_runner),
            sandbox_image=_s("SANDBOX_IMAGE", cls.sandbox_image),
            sandbox_memory=_s("SANDBOX_MEMORY", cls.sandbox_memory),
            sandbox_cpus=_f("SANDBOX_CPUS", cls.sandbox_cpus),
            sandbox_network=_s("SANDBOX_NETWORK", cls.sandbox_network),
            sandbox_workdir=_s("SANDBOX_WORKDIR", cls.sandbox_workdir),
            sandbox_timeout_sec=_i("SANDBOX_TIMEOUT_SEC", cls.sandbox_timeout_sec),
            best_of_n=_i("BEST_OF_N", cls.best_of_n),
            max_steps=_i("MAX_STEPS", cls.max_steps),
            no_progress_limit=_i("NO_PROGRESS_LIMIT", cls.no_progress_limit),
            redis_url=_s("REDIS_URL", cls.redis_url),
            lease_ttl_sec=_i("LEASE_TTL_SEC", cls.lease_ttl_sec),
            heartbeat_sec=_i("HEARTBEAT_SEC", cls.heartbeat_sec),
            max_attempt_retries=_i("MAX_ATTEMPT_RETRIES", cls.max_attempt_retries),
            per_instance_token_cap=_i("PER_INSTANCE_TOKEN_CAP", cls.per_instance_token_cap),
            per_run_token_cap=_i("PER_RUN_TOKEN_CAP", cls.per_run_token_cap),
            max_tokens=_i("MAX_TOKENS", cls.max_tokens),
            per_attempt_timeout_sec=_i("PER_ATTEMPT_TIMEOUT_SEC", cls.per_attempt_timeout_sec),
            inference_concurrency=_i("INFERENCE_CONCURRENCY", cls.inference_concurrency),
        )

    def as_dict(self) -> dict:
        return asdict(self)
