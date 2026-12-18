"""Edge-cloud collaborative LLM task router with automatic offline fallback and metrics logging."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
import json
import os
import shutil
import subprocess
import time
from typing import Any, Callable
import urllib.error
import urllib.request


class TaskTier(str, Enum):
    """Execution tier for a hardware development subtask."""

    DETERMINISTIC = "deterministic"
    EDGE_LOCAL = "edge_local"
    CLOUD_STRONG = "cloud_strong"


@dataclass
class RouteMetrics:
    """Telemetry recorded for a single routed subtask."""

    subtask: str
    selected_tier: str
    executed_tier: str
    provider: str
    model: str
    latency_ms: float
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_usd: float
    fallback_triggered: bool
    fallback_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Convert metrics record to a JSON-serializable dict."""
        return asdict(self)


@dataclass
class RouteResult:
    """Output returned by EdgeCloudRouter.execute()."""

    content: str
    metrics: RouteMetrics


class EdgeCloudRouter:
    """Routes EDA subtasks across deterministic tools, local Ollama models, and cloud LLM APIs."""

    DETERMINISTIC_TASKS = {
        "cli_doctor",
        "cli_doc_search",
        "export_bom",
        "export_netlist",
        "export_gerber",
        "margin_audit",
    }
    EDGE_TASKS = {
        "intent_classify",
        "attribute_batch_edit",
        "pin_mapping_extract",
        "commit_summary",
    }

    def __init__(
        self,
        ollama_base_url: str | None = None,
        edge_model: str = "qwen2.5vl:3b",
        cloud_base_url: str | None = None,
        cloud_api_key: str | None = None,
        cloud_model: str = "gpt-4o-mini",
        cloud_cost_per_1k_usd: float = 0.0006,
        timeout_s: float = 30.0,
        policy: str = "hybrid",
        edge_provider: str = "ollama",
        cloud_provider: str = "openai_compat",
        num_predict: int = 192,
    ) -> None:
        self.ollama_base_url = (ollama_base_url or os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434")).rstrip("/")
        self.edge_model = edge_model
        self.cloud_base_url = (cloud_base_url or os.getenv("OPENAI_BASE_URL", "")).rstrip("/")
        self.cloud_api_key = cloud_api_key if cloud_api_key is not None else os.getenv("OPENAI_API_KEY", "")
        self.cloud_model = cloud_model
        self.cloud_cost_per_1k_usd = cloud_cost_per_1k_usd
        self.timeout_s = timeout_s
        self.policy = policy
        self.edge_provider = edge_provider
        self.cloud_provider = cloud_provider
        self.num_predict = num_predict
        self.history: list[RouteMetrics] = []

    def classify_task(self, task_type: str, prompt: str = "") -> TaskTier:
        """Select optimal execution tier according to task type, routing policy, and complexity."""
        if task_type in self.DETERMINISTIC_TASKS:
            return TaskTier.DETERMINISTIC
        if self.policy == "edge_only":
            return TaskTier.EDGE_LOCAL
        if self.policy == "cloud_only":
            return TaskTier.CLOUD_STRONG
        if task_type in self.EDGE_TASKS and len(prompt) < 1200:
            return TaskTier.EDGE_LOCAL
        return TaskTier.CLOUD_STRONG

    def execute(
        self,
        task_type: str,
        prompt: str,
        deterministic_fn: Callable[[], str] | None = None,
        simulate_cloud_failure: bool = False,
    ) -> RouteResult:
        """Execute a subtask on its selected tier, falling back automatically on cloud failure."""
        selected = self.classify_task(task_type, prompt)
        start = time.perf_counter()

        if selected == TaskTier.DETERMINISTIC:
            output = deterministic_fn() if deterministic_fn else f"[deterministic:{task_type}] ok"
            latency_ms = (time.perf_counter() - start) * 1000.0
            metrics = RouteMetrics(
                subtask=task_type,
                selected_tier=selected.value,
                executed_tier=TaskTier.DETERMINISTIC.value,
                provider="local-tool",
                model="rule-engine",
                latency_ms=round(latency_ms, 2),
                prompt_tokens=0,
                completion_tokens=0,
                estimated_cost_usd=0.0,
                fallback_triggered=False,
            )
            self.history.append(metrics)
            return RouteResult(content=output, metrics=metrics)

        if selected == TaskTier.CLOUD_STRONG:
            try:
                if simulate_cloud_failure:
                    raise ConnectionError("Simulated cloud API timeout or offline state")
                text, p_tok, c_tok = self._invoke_provider(self.cloud_provider, prompt, model=self.cloud_model)
                latency_ms = (time.perf_counter() - start) * 1000.0
                is_local = self.cloud_provider == "ollama"
                cost = 0.0 if is_local else ((p_tok + c_tok) / 1000.0) * self.cloud_cost_per_1k_usd
                metrics = RouteMetrics(
                    subtask=task_type,
                    selected_tier=selected.value,
                    executed_tier=TaskTier.CLOUD_STRONG.value,
                    provider=self._provider_label(self.cloud_provider),
                    model=self.cloud_model,
                    latency_ms=round(latency_ms, 2),
                    prompt_tokens=p_tok,
                    completion_tokens=c_tok,
                    estimated_cost_usd=round(cost, 6),
                    fallback_triggered=False,
                )
                self.history.append(metrics)
                return RouteResult(content=text, metrics=metrics)
            except Exception as exc:
                fallback_reason = str(exc)
                return self._execute_edge_with_fallback(
                    task_type=task_type,
                    prompt=prompt,
                    selected=selected,
                    start=start,
                    fallback_reason=fallback_reason,
                    deterministic_fn=deterministic_fn,
                )

        return self._execute_edge_with_fallback(
            task_type=task_type,
            prompt=prompt,
            selected=selected,
            start=start,
            fallback_reason=None,
            deterministic_fn=deterministic_fn,
        )

    def _execute_edge_with_fallback(
        self,
        task_type: str,
        prompt: str,
        selected: TaskTier,
        start: float,
        fallback_reason: str | None,
        deterministic_fn: Callable[[], str] | None,
    ) -> RouteResult:
        try:
            text, p_tok, c_tok = self._invoke_provider(self.edge_provider, prompt, model=self.edge_model)
            latency_ms = (time.perf_counter() - start) * 1000.0
            metrics = RouteMetrics(
                subtask=task_type,
                selected_tier=selected.value,
                executed_tier=TaskTier.EDGE_LOCAL.value,
                provider=self._provider_label(self.edge_provider),
                model=self.edge_model,
                latency_ms=round(latency_ms, 2),
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
                estimated_cost_usd=0.0,
                fallback_triggered=(fallback_reason is not None),
                fallback_reason=fallback_reason,
            )
            self.history.append(metrics)
            return RouteResult(content=text, metrics=metrics)
        except Exception as edge_exc:
            latency_ms = (time.perf_counter() - start) * 1000.0
            reason = f"{fallback_reason}; edge={edge_exc}" if fallback_reason else f"edge={edge_exc}"
            output = deterministic_fn() if deterministic_fn else f"[safe-degraded:{task_type}]"
            metrics = RouteMetrics(
                subtask=task_type,
                selected_tier=selected.value,
                executed_tier=TaskTier.DETERMINISTIC.value,
                provider="safe-fallback",
                model="rule-engine",
                latency_ms=round(latency_ms, 2),
                prompt_tokens=0,
                completion_tokens=0,
                estimated_cost_usd=0.0,
                fallback_triggered=True,
                fallback_reason=reason,
            )
            self.history.append(metrics)
            return RouteResult(content=output, metrics=metrics)

    @staticmethod
    def _provider_label(provider: str) -> str:
        mapping = {
            "ollama": "ollama-local",
            "openai_compat": "cloud-openai-compat",
            "codex_cli": "openai-codex-cli",
            "claude_cli": "anthropic-claude-cli",
        }
        return mapping.get(provider, provider)

    def _invoke_provider(self, provider: str, prompt: str, model: str) -> tuple[str, int, int]:
        if provider == "ollama":
            return self._call_ollama(prompt, model_override=model)
        if provider == "openai_compat":
            return self._call_cloud_openai_compat(prompt)
        if provider == "codex_cli":
            return self._call_codex_cli(prompt)
        if provider == "claude_cli":
            return self._call_claude_cli(prompt)
        raise ValueError(f"Unsupported provider: {provider}")

    def _call_ollama(self, prompt: str, model_override: str | None = None) -> tuple[str, int, int]:
        url = f"{self.ollama_base_url}/api/chat"
        payload = {
            "model": model_override or self.edge_model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "options": {"num_predict": self.num_predict},
        }
        data = self._post_json(url, payload, headers={})
        content = data.get("message", {}).get("content", "")
        p_tok = int(data.get("prompt_eval_count", 0))
        c_tok = int(data.get("eval_count", 0))
        return content, p_tok, c_tok

    def _call_codex_cli(self, prompt: str) -> tuple[str, int, int]:
        exe = shutil.which("codex")
        if not exe:
            raise FileNotFoundError("codex CLI not found on PATH")
        concise_prompt = f"{prompt}\nRespond concisely in <=3 sentences without running shell commands."
        proc = subprocess.run(
            [exe, "exec", "--skip-git-repo-check", "--ephemeral", "-s", "read-only", concise_prompt],
            input="",
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=self.timeout_s,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"codex exec failed (rc={proc.returncode}): {proc.stderr.strip()[:200]}")
        out = proc.stdout.strip()
        return out, max(1, len(prompt) // 4), max(1, len(out) // 4)

    def _call_claude_cli(self, prompt: str) -> tuple[str, int, int]:
        exe = shutil.which("claude")
        if not exe:
            raise FileNotFoundError("claude CLI not found on PATH")
        proc = subprocess.run(
            [exe, "-p", prompt],
            input="",
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=self.timeout_s,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"claude -p failed (rc={proc.returncode}): {proc.stderr.strip()[:200]}")
        out = proc.stdout.strip()
        return out, max(1, len(prompt) // 4), max(1, len(out) // 4)

    def _call_cloud_openai_compat(self, prompt: str) -> tuple[str, int, int]:
        if not self.cloud_base_url or not self.cloud_api_key:
            raise RuntimeError("Cloud endpoint or API key not configured (OPENAI_BASE_URL / OPENAI_API_KEY)")
        url = f"{self.cloud_base_url}/chat/completions"
        payload = {
            "model": self.cloud_model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.2,
        }
        headers = {"Authorization": f"Bearer {self.cloud_api_key}"}
        data = self._post_json(url, payload, headers=headers)
        choices = data.get("choices", [])
        content = choices[0]["message"]["content"] if choices else ""
        usage = data.get("usage", {})
        p_tok = int(usage.get("prompt_tokens", 0))
        c_tok = int(usage.get("completion_tokens", 0))
        return content, p_tok, c_tok

    def _post_json(self, url: str, payload: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        body = json.dumps(payload).encode("utf-8")
        req_headers = {"Content-Type": "application/json", **headers}
        req = urllib.request.Request(url, data=body, headers=req_headers, method="POST")
        with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
            return json.loads(resp.read().decode("utf-8"))
