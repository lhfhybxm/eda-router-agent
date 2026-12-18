"""EDA-RouterAgent: Edge-cloud collaborative Agent and benchmark suite for JLCEDA Pro CLI."""

__version__ = "0.1.0"

from eda_router_agent.auditor import AuditReport, AuditViolation, ElectricalMarginAuditor
from eda_router_agent.cli_bridge import CLICommandResult, EasyEDACLIBridge, EasyEDAInstallation
from eda_router_agent.router import EdgeCloudRouter, RouteMetrics, TaskTier

__all__ = [
    "__version__",
    "AuditReport",
    "AuditViolation",
    "CLICommandResult",
    "EasyEDACLIBridge",
    "EasyEDAInstallation",
    "EdgeCloudRouter",
    "ElectricalMarginAuditor",
    "RouteMetrics",
    "TaskTier",
]
