"""Edge-cloud collaborative LLM task router with automatic offline fallback and metrics logging."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
import json
import os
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
    ) -> None:
        self.ollama_base_url = (ollama_base_url or os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434")).rstrip("/")
        self.edge_model = edge_model
        self.cloud_base_url = (cloud_base_url or os.getenv("OPENAI_BASE_URL", "")).rstrip("/")
        self.cloud_api_key = cloud_api_key if cloud_api_key is not None else os.getenv("OPENAI_API_KEY", "")
        self.cloud_model = cloud_model
        self.cloud_cost_per_1k_usd = cloud_cost_per_1k_usd
        self.timeout_s = timeout_s
        self.policy = policy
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
                text, p_tok, c_tok = self._call_cloud_openai_compat(prompt)
                latency_ms = (time.perf_counter() - start) * 1000.0
                cost = ((p_tok + c_tok) / 1000.0) * self.cloud_cost_per_1k_usd
                metrics = RouteMetrics(
                    subtask=task_type,
                    selected_tier=selected.value,
                    executed_tier=TaskTier.CLOUD_STRONG.value,
                    provider="cloud-openai-compat",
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
            text, p_tok, c_tok = self._call_ollama(prompt)
            latency_ms = (time.perf_counter() - start) * 1000.0
            metrics = RouteMetrics(
                subtask=task_type,
                selected_tier=selected.value,
                executed_tier=TaskTier.EDGE_LOCAL.value,
                provider="ollama-local",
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

    def _call_ollama(self, prompt: str) -> tuple[str, int, int]:
        url = f"{self.ollama_base_url}/api/chat"
        payload = {
            "model": self.edge_model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
        }
        data = self._post_json(url, payload, headers={})
        content = data.get("message", {}).get("content", "")
        p_tok = int(data.get("prompt_eval_count", 0))
        c_tok = int(data.get("eval_count", 0))
        return content, p_tok, c_tok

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
