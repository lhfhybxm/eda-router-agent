"""Command-line entry point for EDA-RouterAgent."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Sequence

from eda_router_agent.auditor import ElectricalMarginAuditor
from eda_router_agent.benchmark import format_markdown_report, run_benchmark, run_multi_vendor_benchmark
from eda_router_agent.cli_bridge import EasyEDACLIBridge
from eda_router_agent.eda_generator import generate_sv7_live, layout_sv7_pcb
from eda_router_agent.enclosure_gen import generate_sv7_enclosures
from eda_router_agent.router import EdgeCloudRouter


def _default_cases_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "benchmarks" / "cases"


def build_parser() -> argparse.ArgumentParser:
    """Construct the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="eda-router-agent",
        description="面向嘉立创EDA专业版CLI的端云协同多模型硬件开发闭环Agent与评测框架",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("detect", help="探测本机嘉立创EDA专业版/EasyEDA Pro安装与版本门禁")
    sub.add_parser("doctor", help="检查lceda-pro编辑器桥接状态")

    doc_p = sub.add_parser("doc-search", help="渐进式检索内置扩展API文档(--search)")
    doc_p.add_argument("keyword", help="搜索关键字，例如SCH_SourcePrimitiveComponent")

    audit_p = sub.add_parser("audit", help="对归一化电路JSON执行电气安全裕量与拓扑审查")
    audit_p.add_argument("circuit_json", type=Path, help="电路或测试用例JSON路径")

    route_p = sub.add_parser("route-demo", help="演示端云协同任务分类与断网降级")
    route_p.add_argument("--task-type", default="topology_synthesis")
    route_p.add_argument("--prompt", default="Design SV7 PowerGuard with optocoupler isolation")
    route_p.add_argument("--simulate-cloud-failure", action="store_true")

    bench_p = sub.add_parser("bench", help="运行4用例多策略评测套件")
    bench_p.add_argument("--mode", choices=["dry-run", "live"], default="dry-run")
    bench_p.add_argument("--cases-dir", type=Path, default=_default_cases_dir())
    bench_p.add_argument("--out-dir", type=Path, default=Path("runs/benchmark"))
    bench_p.add_argument("--edge-model", default="qwen2.5:1.5b")

    sv7_p = sub.add_parser("generate-sv7", help="驱动本机lceda-pro实机生成SV7智能电源守护板并导出BOM/网表/截图")
    sv7_p.add_argument("--out-dir", type=Path, default=Path("artifacts/sv7_powerguard"))
    sv7_p.add_argument("--project-name", default=None)

    pcb_p = sub.add_parser("layout-sv7-pcb", help="为SV7 PCB添加板框、分区布局、自动布线、DRC并导出2D/3D/Gerber/坐标文件")
    pcb_p.add_argument("--out-dir", type=Path, default=Path("artifacts/sv7_powerguard"))

    enc_p = sub.add_parser("build-sv7-enclosure", help="生成SV7保护壳水密STL模型并输出流形质检与预览图")
    enc_p.add_argument("--out-dir", type=Path, default=Path("artifacts/sv7_powerguard/enclosure"))

    mv_p = sub.add_parser("bench-vendors", help="在同一套4用例上实测多个独立模型厂商并导出对比报告")
    mv_p.add_argument("--cases-dir", type=Path, default=_default_cases_dir())
    mv_p.add_argument("--out-dir", type=Path, default=Path("artifacts/benchmarks"))
    mv_p.add_argument("--merge-existing", action="store_true", help="保留既有报告中其他厂商的实测记录并合并更新")
    mv_p.add_argument("--only-codex", action="store_true", help="仅运行OpenAI Codex CLI适配器评测")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Dispatch CLI subcommands."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "detect":
        bridge = EasyEDACLIBridge()
        info = bridge.detect()
        print(json.dumps(info.to_dict(), ensure_ascii=False, indent=2))
        return 0 if info.ok and info.version_ok else 1

    if args.command == "doctor":
        bridge = EasyEDACLIBridge()
        res = bridge.doctor()
        print(json.dumps(res.raw, ensure_ascii=False, indent=2))
        return 0 if res.ok else 1

    if args.command == "doc-search":
        bridge = EasyEDACLIBridge()
        res = bridge.doc_api_search(args.keyword)
        print(json.dumps(res.raw, ensure_ascii=False, indent=2))
        return 0 if res.ok else 1

    if args.command == "audit":
        with args.circuit_json.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        circuit = data["circuit"] if "circuit" in data else data
        report = ElectricalMarginAuditor().audit(circuit)
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
        return 0 if report.passed else 2

    if args.command == "route-demo":
        router = EdgeCloudRouter()
        result = router.execute(
            task_type=args.task_type,
            prompt=args.prompt,
            deterministic_fn=lambda: "[safe-degraded] switched to local template",
            simulate_cloud_failure=args.simulate_cloud_failure,
        )
        print(
            json.dumps(
                {"content": result.content, "metrics": result.metrics.to_dict()},
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.command == "bench":
        profiles = [
            ("hybrid-edge-cloud", EdgeCloudRouter(edge_model=args.edge_model, policy="hybrid")),
            ("edge-local-only", EdgeCloudRouter(edge_model=args.edge_model, policy="edge_only")),
        ]
        summaries = [
            run_benchmark(args.cases_dir, router, profile_name=name, mode=args.mode)
            for name, router in profiles
        ]
        args.out_dir.mkdir(parents=True, exist_ok=True)
        md_text = format_markdown_report(summaries)
        (args.out_dir / "report.md").write_text(md_text, encoding="utf-8")
        (args.out_dir / "report.json").write_text(
            json.dumps([s.to_dict() for s in summaries], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(md_text)
        all_ok = all(s.weighted_completion_rate >= 0.80 for s in summaries)
        return 0 if all_ok else 1

    if args.command == "generate-sv7":
        summary = generate_sv7_live(out_dir=args.out_dir, project_name=args.project_name)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0

    if args.command == "layout-sv7-pcb":
        summary = layout_sv7_pcb(out_dir=args.out_dir)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0

    if args.command == "build-sv7-enclosure":
        report = generate_sv7_enclosures(out_dir=args.out_dir)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["allWatertightManifold"] else 1

    if args.command == "bench-vendors":
        records = run_multi_vendor_benchmark(
            cases_dir=args.cases_dir,
            out_dir=args.out_dir,
            merge_existing=args.merge_existing,
            only_codex=args.only_codex,
        )
        print(json.dumps(records, ensure_ascii=False, indent=2))
        all_ok = all(r["weighted_completion_rate"] >= 0.80 for r in records)
        return 0 if all_ok else 1

    return 1


if __name__ == "__main__":
    sys.exit(main())
