"""Reproducible multi-model benchmark runner for EDA-RouterAgent."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
import shutil
import subprocess
from typing import Any
import urllib.request

from eda_router_agent.auditor import ElectricalMarginAuditor
from eda_router_agent.router import EdgeCloudRouter, TaskTier


@dataclass
class CaseResult:
    """Result for a single benchmark case."""

    case_id: str
    name: str
    weight: float
    passed: bool
    score: float
    initial_violations: int
    final_violations: int
    fallback_count: int
    total_latency_ms: float
    total_tokens: int
    estimated_cost_usd: float
    notes: str = ""


@dataclass
class BenchmarkSummary:
    """Aggregated benchmark summary across all test cases for one policy/model profile."""

    profile_name: str
    mode: str
    weighted_completion_rate: float
    passed_cases: int
    total_cases: int
    total_latency_ms: float
    total_tokens: int
    total_cost_usd: float
    fallback_events: int
    cases: list[CaseResult] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Convert summary to a JSON-serializable dict."""
        return {
            "profile_name": self.profile_name,
            "mode": self.mode,
            "weighted_completion_rate": round(self.weighted_completion_rate, 4),
            "passed_cases": self.passed_cases,
            "total_cases": self.total_cases,
            "total_latency_ms": round(self.total_latency_ms, 2),
            "total_tokens": self.total_tokens,
            "total_cost_usd": round(self.total_cost_usd, 6),
            "fallback_events": self.fallback_events,
            "cases": [asdict(c) for c in self.cases],
        }


def load_benchmark_cases(cases_dir: Path) -> list[dict[str, Any]]:
    """Load and sort JSON benchmark case specs from a directory."""
    cases: list[dict[str, Any]] = []
    for path in sorted(cases_dir.glob("*.json")):
        with path.open("r", encoding="utf-8") as fh:
            cases.append(json.load(fh))
    return cases


def run_benchmark(
    cases_dir: Path,
    router: EdgeCloudRouter,
    profile_name: str = "hybrid-default",
    mode: str = "dry-run",
) -> BenchmarkSummary:
    """Execute all benchmark cases under the supplied router configuration."""
    cases = load_benchmark_cases(cases_dir)
    auditor = ElectricalMarginAuditor()
    results: list[CaseResult] = []

    for case in cases:
        case_id = case["case_id"]
        name = case["name"]
        weight = float(case.get("weight", 0.25))
        simulate_fault = bool(case.get("simulate_cloud_failure", False))
        circuit = case.get("circuit", {})
        initial_report = auditor.audit(circuit)

        start_idx = len(router.history)
        for sub in case.get("subtasks", []):
            task_type = sub["task_type"]
            prompt = sub["prompt"]
            if mode == "dry-run":
                router.execute(
                    task_type=task_type,
                    prompt=prompt,
                    deterministic_fn=lambda t=task_type: f"[dry-run:{t}] ok",
                    simulate_cloud_failure=True if (simulate_fault or task_type != "margin_audit") else False,
                )
            else:
                router.execute(
                    task_type=task_type,
                    prompt=prompt,
                    deterministic_fn=lambda t=task_type: f"[tool:{t}] ok",
                    simulate_cloud_failure=simulate_fault,
                )

        step_metrics = router.history[start_idx:]
        fallback_count = sum(1 for m in step_metrics if m.fallback_triggered)
        unexpected_fallbacks = 0
        if mode == "live" and not simulate_fault:
            unexpected_fallbacks = sum(
                1 for m in step_metrics if m.fallback_triggered and m.selected_tier != TaskTier.DETERMINISTIC.value
            )
        total_latency = sum(m.latency_ms for m in step_metrics)
        total_tokens = sum(m.prompt_tokens + m.completion_tokens for m in step_metrics)
        total_cost = sum(m.estimated_cost_usd for m in step_metrics)

        if case.get("category") == "fault_and_fallback":
            expected_rules = set(case.get("expected_initial_violations", []))
            detected_rules = {v.rule_id for v in initial_report.violations}
            repaired_report = auditor.audit(case.get("repaired_circuit", {}))
            passed = expected_rules.issubset(detected_rules) and repaired_report.passed and fallback_count >= 1
            final_violations = len(repaired_report.violations)
            score = repaired_report.score if passed else 0.0
            notes = (
                f"检出{len(detected_rules)}/{len(expected_rules)}类注入缺陷，"
                f"降级触发{fallback_count}次，修复后复审{'通过' if repaired_report.passed else '失败'}"
            )
        else:
            passed = initial_report.passed and (unexpected_fallbacks == 0)
            final_violations = len(initial_report.violations)
            score = initial_report.score if passed else 0.0
            if unexpected_fallbacks > 0:
                notes = f"目标模型调用失败并触发意外降级({unexpected_fallbacks}次)"
            else:
                notes = "全项电气安全裕量与拓扑审查通过" if passed else f"存在{final_violations}项违规"

        results.append(
            CaseResult(
                case_id=case_id,
                name=name,
                weight=weight,
                passed=passed,
                score=score,
                initial_violations=len(initial_report.violations),
                final_violations=final_violations,
                fallback_count=fallback_count,
                total_latency_ms=round(total_latency, 2),
                total_tokens=total_tokens,
                estimated_cost_usd=round(total_cost, 6),
                notes=notes,
            )
        )

    total_weight = sum(r.weight for r in results) or 1.0
    weighted_rate = sum(r.weight for r in results if r.passed) / total_weight

    return BenchmarkSummary(
        profile_name=profile_name,
        mode=mode,
        weighted_completion_rate=weighted_rate,
        passed_cases=sum(1 for r in results if r.passed),
        total_cases=len(results),
        total_latency_ms=sum(r.total_latency_ms for r in results),
        total_tokens=sum(r.total_tokens for r in results),
        total_cost_usd=sum(r.estimated_cost_usd for r in results),
        fallback_events=sum(r.fallback_count for r in results),
        cases=results,
    )


def format_markdown_report(summaries: list[BenchmarkSummary]) -> str:
    """Format one or more benchmark summaries as a Simplified Chinese Markdown report."""
    lines = [
        "# EDA-RouterAgent多模型与端云协同评测报告",
        "",
        "| 配置方案 | 运行模式 | 加权完赛率 | 通过用例 | 总耗时(ms) | 总Token | 估算成本(USD) | 降级触发次数 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for s in summaries:
        lines.append(
            f"| {s.profile_name} | {s.mode} | {s.weighted_completion_rate * 100:.1f}% | "
            f"{s.passed_cases}/{s.total_cases} | {s.total_latency_ms:.2f} | "
            f"{s.total_tokens} | ${s.total_cost_usd:.6f} | {s.fallback_events} |"
        )
    lines.append("")
    if summaries:
        lines.append("## 用例明细（" + summaries[0].profile_name + "）")
        lines.append("")
        lines.append("| 用例ID | 名称 | 权重 | 状态 | 得分 | 初始缺陷 | 终态缺陷 | 降级次数 | 备注 |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
        for c in summaries[0].cases:
            status = "PASS" if c.passed else "FAIL"
            lines.append(
                f"| {c.case_id} | {c.name} | {c.weight:.2f} | {status} | {c.score:.1f} | "
                f"{c.initial_violations} | {c.final_violations} | {c.fallback_count} | {c.notes} |"
            )
    return "\n".join(lines) + "\n"


def probe_available_ollama_models(base_url: str = "http://127.0.0.1:11434") -> set[str]:
    """Return installed model tags from local Ollama server, or empty set if unreachable."""
    try:
        with urllib.request.urlopen(f"{base_url.rstrip('/')}/api/tags", timeout=3) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return {m["name"] for m in data.get("models", []) if "name" in m}
    except Exception:
        return set()


def _smoke_test_cli(cmd: list[str], timeout_s: int = 90) -> bool:
    try:
        proc = subprocess.run(
            cmd,
            input="",
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
        )
        return proc.returncode == 0 and bool(proc.stdout.strip())
    except Exception:
        return False


def discover_live_vendor_profiles(
    include_cli_probes: bool = True,
    only_codex: bool = False,
) -> list[dict[str, Any]]:
    """Build list of live multi-vendor router configurations verified on this machine."""
    installed_ollama = set() if only_codex else probe_available_ollama_models()
    profiles: list[dict[str, Any]] = []

    qwen_tag = "qwen2.5:1.5b" if "qwen2.5:1.5b" in installed_ollama else "qwen2.5vl:3b"
    if not only_codex:
        ollama_vendors = [
            (f"Alibaba-Qwen ({qwen_tag})", "阿里通义", qwen_tag, 45.0),
            ("DeepSeek (deepseek-r1:1.5b)", "DeepSeek", "deepseek-r1:1.5b", 45.0),
            ("Meta-Llama (llama3.2:3b)", "Meta", "llama3.2:3b", 45.0),
            ("Google-Gemma (gemma2:2b)", "Google", "gemma2:2b", 45.0),
            ("Microsoft-Phi (phi3:mini)", "Microsoft", "phi3:mini", 60.0),
            ("Zhipu-GLM (glm4:9b)", "智谱AI", "glm4:9b", 90.0),
        ]
        for profile_name, vendor, model_tag, timeout_s in ollama_vendors:
            if model_tag in installed_ollama:
                profiles.append(
                    {
                        "profile_name": profile_name,
                        "vendor": vendor,
                        "model": model_tag,
                        "router": EdgeCloudRouter(
                            edge_provider="ollama",
                            edge_model=model_tag,
                            cloud_provider="ollama",
                            cloud_model=model_tag,
                            policy="hybrid",
                            timeout_s=timeout_s,
                            num_predict=96,
                        ),
                    }
                )

    if include_cli_probes or only_codex:
        codex_exe = shutil.which("codex")
        if codex_exe and _smoke_test_cli(
            [codex_exe, "exec", "--skip-git-repo-check", "--ephemeral", "-s", "read-only", "Reply OK"]
        ):
            edge_prov = "codex_cli" if only_codex else "ollama"
            edge_mod = "codex-cli" if only_codex else (qwen_tag if qwen_tag in installed_ollama else next(iter(installed_ollama), qwen_tag))
            profiles.append(
                {
                    "profile_name": "OpenAI-Codex-CLI",
                    "vendor": "OpenAI",
                    "model": "codex-cli",
                    "router": EdgeCloudRouter(
                        edge_provider=edge_prov,
                        edge_model=edge_mod,
                        cloud_provider="codex_cli",
                        cloud_model="codex-cli",
                        policy="hybrid",
                        timeout_s=120.0,
                        num_predict=96,
                    ),
                }
            )

        if not only_codex:
            claude_exe = shutil.which("claude")
            if claude_exe and _smoke_test_cli([claude_exe, "-p", "Reply OK"]):
                fallback_edge = "qwen2.5vl:3b" if "qwen2.5vl:3b" in installed_ollama else next(iter(installed_ollama), "qwen2.5vl:3b")
                profiles.append(
                    {
                        "profile_name": "Anthropic-Claude-CLI",
                        "vendor": "Anthropic",
                        "model": "claude-cli",
                        "router": EdgeCloudRouter(
                            edge_provider="ollama",
                            edge_model=fallback_edge,
                            cloud_provider="claude_cli",
                            cloud_model="claude-cli",
                            policy="hybrid",
                            timeout_s=45.0,
                            num_predict=96,
                        ),
                    }
                )

    return profiles


def run_multi_vendor_benchmark(
    cases_dir: Path,
    out_dir: Path,
    profiles: list[dict[str, Any]] | None = None,
    merge_existing: bool = False,
    only_codex: bool = False,
) -> list[dict[str, Any]]:
    """Run identical 4-case live benchmark across verified vendor profiles and save reports."""
    active_profiles = (
        profiles
        if profiles is not None
        else discover_live_vendor_profiles(only_codex=only_codex)
    )
    if not active_profiles:
        raise RuntimeError("未检测到可用的实测模型厂商（请检查Ollama模型或CLI登录状态）")

    new_records: list[dict[str, Any]] = []
    for entry in active_profiles:
        summary = run_benchmark(
            cases_dir=cases_dir,
            router=entry["router"],
            profile_name=entry["profile_name"],
            mode="live",
        )
        rec = summary.to_dict()
        rec["vendor"] = entry["vendor"]
        rec["model"] = entry["model"]
        new_records.append(rec)

    vendor_records: list[dict[str, Any]] = []
    existing_json = out_dir / "multi_vendor_report.json"
    if merge_existing and existing_json.is_file():
        existing_data = json.loads(existing_json.read_text(encoding="utf-8"))
        if isinstance(existing_data, list):
            new_vendors = {r["vendor"] for r in new_records}
            vendor_records.extend(r for r in existing_data if r.get("vendor") not in new_vendors)
    vendor_records.extend(new_records)

    out_dir.mkdir(parents=True, exist_ok=True)
    md_lines = [
        "# EDA-RouterAgent多厂商同版本实测评测报告",
        "",
        "同一版本代码、同一套4组测试用例(`TC-01`~`TC-04`)实机运行结果：",
        "",
        "| 模型厂商 | 配置名称 | 模型标识 | 加权完赛率 | 通过用例 | 总耗时(ms) | 总Token | 降级触发 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in vendor_records:
        md_lines.append(
            f"| {r['vendor']} | {r['profile_name']} | `{r['model']}` | "
            f"{r['weighted_completion_rate'] * 100:.1f}% | {r['passed_cases']}/{r['total_cases']} | "
            f"{r['total_latency_ms']:.2f} | {r['total_tokens']} | {r['fallback_events']} |"
        )
    md_lines.append("")
    for r in vendor_records:
        md_lines.append(f"## 用例明细（{r['profile_name']}）")
        md_lines.append("")
        md_lines.append("| 用例ID | 名称 | 状态 | 得分 | 耗时(ms) | Token | 降级次数 | 备注 |")
        md_lines.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
        for c in r.get("cases", []):
            st = "PASS" if c.get("passed") else "FAIL"
            md_lines.append(
                f"| {c['case_id']} | {c['name']} | {st} | {c['score']:.1f} | "
                f"{c['total_latency_ms']:.2f} | {c['total_tokens']} | {c['fallback_count']} | {c.get('notes', '')} |"
            )
        md_lines.append("")

    (out_dir / "multi_vendor_report.md").write_text("\n".join(md_lines), encoding="utf-8")
    (out_dir / "multi_vendor_report.json").write_text(
        json.dumps(vendor_records, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return vendor_records
