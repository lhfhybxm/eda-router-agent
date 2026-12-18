"""Electrical safety margin and schematic topology auditor for EasyEDA Pro designs."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class AuditViolation:
    """Represents a single electrical margin or topology rule violation."""

    rule_id: str
    severity: str
    target: str
    message: str
    fix_hint: str


@dataclass
class AuditReport:
    """Aggregated audit result returned to the Agent repair loop."""

    passed: bool
    score: float
    checks_run: int
    violations: list[AuditViolation] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Serialize audit report to a JSON-compatible dictionary."""
        return {
            "passed": self.passed,
            "score": round(self.score, 2),
            "checks_run": self.checks_run,
            "violation_count": len(self.violations),
            "violations": [asdict(v) for v in self.violations],
        }


def _parse_farads(value_str: str) -> float | None:
    """Parse common capacitance strings such as '100nF', '10uF', or '22pF' into farads."""
    if not value_str:
        return None
    s = value_str.strip().lower().replace(" ", "")
    multipliers = {"pf": 1e-12, "nf": 1e-9, "uf": 1e-6, "μf": 1e-6, "mf": 1e-3, "f": 1.0}
    for suffix, mult in multipliers.items():
        if s.endswith(suffix):
            try:
                return float(s[: -len(suffix)]) * mult
            except ValueError:
                return None
    return None


def _parse_ohms(value_str: str) -> float | None:
    """Parse common resistance strings such as '330R', '1k', '4.7k', or '100' into ohms."""
    if not value_str:
        return None
    s = value_str.strip().lower().replace(" ", "").replace("ω", "").replace("ohm", "")
    multipliers = {"m": 1e6, "meg": 1e6, "k": 1e3, "r": 1.0}
    for suffix, mult in multipliers.items():
        if s.endswith(suffix):
            try:
                return float(s[: -len(suffix)]) * mult
            except ValueError:
                return None
    try:
        return float(s)
    except ValueError:
        return None


class ElectricalMarginAuditor:
    """Validates decoupling, voltage derating, optocoupler/LED current limits, isolation, and floating nets."""

    CAP_DERATING_FACTOR = 1.5
    OPTO_MIN_MA = 1.0
    OPTO_MAX_MA = 20.0
    DEFAULT_LED_VF = 1.2

    def audit(self, circuit: dict[str, Any]) -> AuditReport:
        """Run all electrical margin and topology rules against a normalized circuit description."""
        rails = circuit.get("rails", {})
        components = circuit.get("components", [])
        nets = circuit.get("nets", {})
        isolated_groups = circuit.get("isolated_domains", [])

        comp_by_id = {c["ref"]: c for c in components if "ref" in c}
        pin_to_net = self._build_pin_map(nets)

        violations: list[AuditViolation] = []
        checks = 5
        violations.extend(self._check_decoupling(components, nets, pin_to_net))
        violations.extend(self._check_cap_derating(components, rails, pin_to_net))
        violations.extend(self._check_led_opto_current(components, rails, nets, comp_by_id, pin_to_net))
        violations.extend(self._check_isolation_boundary(nets, isolated_groups))
        violations.extend(self._check_floating_nets(nets))

        error_count = sum(1 for v in violations if v.severity == "ERROR")
        warn_count = sum(1 for v in violations if v.severity == "WARNING")
        raw_score = max(0.0, 100.0 - error_count * 20.0 - warn_count * 5.0)
        return AuditReport(
            passed=(error_count == 0),
            score=raw_score,
            checks_run=checks,
            violations=violations,
        )

    @staticmethod
    def _build_pin_map(nets: dict[str, dict[str, Any]]) -> dict[str, str]:
        pin_map: dict[str, str] = {}
        for net_name, net_info in nets.items():
            for pin in net_info.get("pins", []):
                pin_map[pin] = net_name
        return pin_map

    @staticmethod
    def _net_pins(nets: dict[str, dict[str, Any]], net_name: str) -> list[str]:
        return list(nets.get(net_name, {}).get("pins", []))

    def _check_decoupling(
        self,
        components: list[dict[str, Any]],
        nets: dict[str, dict[str, Any]],
        pin_to_net: dict[str, str],
    ) -> list[AuditViolation]:
        violations: list[AuditViolation] = []
        cap_refs = {c["ref"] for c in components if c.get("type") == "capacitor"}
        for comp in components:
            if comp.get("type") != "ic":
                continue
            ref = comp["ref"]
            power_pins = comp.get("power_pins", ["VCC", "VDD"])
            gnd_pins = comp.get("gnd_pins", ["GND", "VSS"])
            power_nets = {pin_to_net.get(f"{ref}.{p}") for p in power_pins} - {None}
            gnd_nets = {pin_to_net.get(f"{ref}.{p}") for p in gnd_pins} - {None}
            if not power_nets or not gnd_nets:
                continue

            has_decoupling = False
            for p_net in power_nets:
                p_refs = {pin.split(".")[0] for pin in self._net_pins(nets, p_net)}
                for g_net in gnd_nets:
                    g_refs = {pin.split(".")[0] for pin in self._net_pins(nets, g_net)}
                    if p_refs & g_refs & cap_refs:
                        has_decoupling = True
                        break
            if not has_decoupling:
                violations.append(
                    AuditViolation(
                        rule_id="RULE_DECOUPLING",
                        severity="ERROR",
                        target=ref,
                        message=f"有源芯片{ref}供电轨({','.join(sorted(power_nets))})缺少跨接至地线的局部去耦电容",
                        fix_hint=f"在{ref}电源引脚与对应地网络间并联100nF/25V陶瓷去耦电容",
                    )
                )
        return violations

    def _check_cap_derating(
        self,
        components: list[dict[str, Any]],
        rails: dict[str, float],
        pin_to_net: dict[str, str],
    ) -> list[AuditViolation]:
        violations: list[AuditViolation] = []
        for comp in components:
            if comp.get("type") != "capacitor":
                continue
            ref = comp["ref"]
            rated_v = comp.get("rated_voltage")
            if rated_v is None:
                continue
            max_rail_v = 0.0
            max_rail_name = ""
            for pin in comp.get("pins", ["1", "2"]):
                net_name = pin_to_net.get(f"{ref}.{pin}")
                if net_name and net_name in rails:
                    v = abs(float(rails[net_name]))
                    if v > max_rail_v:
                        max_rail_v = v
                        max_rail_name = net_name
            if max_rail_v > 0 and float(rated_v) < max_rail_v * self.CAP_DERATING_FACTOR:
                min_req = round(max_rail_v * self.CAP_DERATING_FACTOR, 1)
                violations.append(
                    AuditViolation(
                        rule_id="RULE_CAP_DERATING",
                        severity="ERROR",
                        target=ref,
                        message=f"电容{ref}耐压{rated_v}V不足，网络{max_rail_name}({max_rail_v}V)按1.5倍降额需>={min_req}V",
                        fix_hint=f"将{ref}替换为额定耐压>={min_req}V的电容（建议25V或50V）",
                    )
                )
        return violations

    def _check_led_opto_current(
        self,
        components: list[dict[str, Any]],
        rails: dict[str, float],
        nets: dict[str, dict[str, Any]],
        comp_by_id: dict[str, dict[str, Any]],
        pin_to_net: dict[str, str],
    ) -> list[AuditViolation]:
        violations: list[AuditViolation] = []
        for comp in components:
            if comp.get("type") not in {"optocoupler", "led"}:
                continue
            ref = comp["ref"]
            anode_pin = comp.get("anode_pin", "1")
            cathode_pin = comp.get("cathode_pin", "2")
            a_net = pin_to_net.get(f"{ref}.{anode_pin}")
            k_net = pin_to_net.get(f"{ref}.{cathode_pin}")
            if not a_net or not k_net:
                continue

            # Direct rail-to-ground without a series resistor is unsafe.
            if a_net in rails and k_net in rails:
                va, vk = float(rails[a_net]), float(rails[k_net])
                if va - vk > self.DEFAULT_LED_VF:
                    violations.append(
                        AuditViolation(
                            rule_id="RULE_OPTO_CURRENT_LIMIT",
                            severity="ERROR",
                            target=ref,
                            message=f"{ref}发光侧直接跨接在{a_net}({va}V)与{k_net}({vk}V)之间，缺少限流电阻",
                            fix_hint=f"在{ref}.{anode_pin}或{ref}.{cathode_pin}串联限流电阻（如330R~1k）",
                        )
                    )
                continue

            # Inspect series resistor connected to anode or cathode net.
            series_r, source_v = self._find_series_resistor(a_net, k_net, rails, nets, comp_by_id, pin_to_net)
            if series_r is None or source_v is None:
                continue
            vf = float(comp.get("vf", self.DEFAULT_LED_VF))
            if source_v <= vf:
                continue
            current_ma = ((source_v - vf) / series_r) * 1000.0
            if current_ma < self.OPTO_MIN_MA or current_ma > self.OPTO_MAX_MA:
                violations.append(
                    AuditViolation(
                        rule_id="RULE_OPTO_CURRENT_LIMIT",
                        severity="ERROR",
                        target=ref,
                        message=f"{ref}限流工作电流约{current_ma:.2f}mA，超出安全区间[{self.OPTO_MIN_MA}, {self.OPTO_MAX_MA}]mA",
                        fix_hint=f"调整串联限流电阻使IF落在{self.OPTO_MIN_MA}~{self.OPTO_MAX_MA}mA（常见5V取330R~1k）",
                    )
                )
        return violations

    def _find_series_resistor(
        self,
        a_net: str,
        k_net: str,
        rails: dict[str, float],
        nets: dict[str, dict[str, Any]],
        comp_by_id: dict[str, dict[str, Any]],
        pin_to_net: dict[str, str],
    ) -> tuple[float | None, float | None]:
        for side_net, other_net in ((a_net, k_net), (k_net, a_net)):
            if other_net not in rails:
                continue
            other_v = float(rails[other_net])
            for pin in self._net_pins(nets, side_net):
                r_ref = pin.split(".")[0]
                r_comp = comp_by_id.get(r_ref)
                if not r_comp or r_comp.get("type") != "resistor":
                    continue
                r_ohms = _parse_ohms(str(r_comp.get("value", "")))
                if not r_ohms or r_ohms <= 0:
                    continue
                for r_pin in r_comp.get("pins", ["1", "2"]):
                    far_net = pin_to_net.get(f"{r_ref}.{r_pin}")
                    if far_net and far_net != side_net and far_net in rails:
                        delta_v = abs(float(rails[far_net]) - other_v)
                        return r_ohms, delta_v
        return None, None

    @staticmethod
    def _check_isolation_boundary(
        nets: dict[str, dict[str, Any]],
        isolated_groups: list[dict[str, Any]],
    ) -> list[AuditViolation]:
        violations: list[AuditViolation] = []
        for group in isolated_groups:
            primary_nets = set(group.get("primary_nets", []))
            secondary_nets = set(group.get("secondary_nets", []))
            overlap = primary_nets & secondary_nets
            if overlap:
                violations.append(
                    AuditViolation(
                        rule_id="RULE_ISOLATION_BOUNDARY",
                        severity="ERROR",
                        target=",".join(sorted(overlap)),
                        message=f"隔离域冲突：初级侧与次级侧共享同一网络({','.join(sorted(overlap))})，破坏电气隔离",
                        fix_hint="拆分初级侧与隔离侧网络命名（如GND与HOST_GND），仅允许通过光耦/隔离器跨越",
                    )
                )
            for p_net in primary_nets:
                p_pins = set(nets.get(p_net, {}).get("pins", []))
                for s_net in secondary_nets:
                    s_pins = set(nets.get(s_net, {}).get("pins", []))
                    shared_pins = p_pins & s_pins
                    if shared_pins:
                        violations.append(
                            AuditViolation(
                                rule_id="RULE_ISOLATION_BOUNDARY",
                                severity="ERROR",
                                target=f"{p_net}<->{s_net}",
                                message=f"隔离域短路风险：{p_net}与{s_net}存在共同引脚({','.join(sorted(shared_pins))})",
                                fix_hint="检查光耦/隔离器件引脚分配，分离跨隔离域短接引脚",
                            )
                        )
        return violations

    @staticmethod
    def _check_floating_nets(nets: dict[str, dict[str, Any]]) -> list[AuditViolation]:
        violations: list[AuditViolation] = []
        for net_name, net_info in nets.items():
            pins = net_info.get("pins", [])
            if net_info.get("no_connect", False):
                continue
            if len(pins) <= 1:
                violations.append(
                    AuditViolation(
                        rule_id="RULE_FLOATING_NET",
                        severity="WARNING",
                        target=net_name,
                        message=f"网络{net_name}仅有{len(pins)}个连接引脚且未标记NoConnect，疑似悬空网络",
                        fix_hint=f"确认{net_name}是否漏连；若为刻意悬空请标记no_connect=true或调用SCH_SourcePin.setNoConnect",
                    )
                )
        return violations
