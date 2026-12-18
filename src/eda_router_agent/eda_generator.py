"""Live JLCEDA Pro generator for the SV7 PowerGuard smart auto-power-on board."""

from __future__ import annotations

import base64
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from eda_router_agent.auditor import ElectricalMarginAuditor
from eda_router_agent.cli_bridge import EasyEDACLIBridge


@dataclass(frozen=True)
class SV7ComponentSpec:
    """Schematic component placement specification backed by a verified LCSC part."""

    designator: str
    lcsc_id: str
    value: str
    x: float
    y: float
    role: str
    rotation: int = 0
    mirror: bool = False


SV7_COMPONENTS: list[SV7ComponentSpec] = [
    SV7ComponentSpec("R5", "C23186", "5.1k", 110, 720, "Type-C CC1下拉电阻"),
    SV7ComponentSpec("R6", "C23186", "5.1k", 110, 620, "Type-C CC2下拉电阻"),
    SV7ComponentSpec("J1", "C165948", "TYPE-C-16P", 250, 650, "USB-C 5V供电与免烧录器ISP数据口"),
    SV7ComponentSpec("C2", "C19702", "10uF/10V", 430, 720, "5V电源输入储能电容"),
    SV7ComponentSpec("C1", "C14663", "100nF/50V", 430, 600, "5V电源高频退耦电容"),
    SV7ComponentSpec("C3", "C14663", "100nF/50V", 430, 480, "CH552G内部V33稳压退耦电容"),
    SV7ComponentSpec("R7", "C25804", "10k", 140, 360, "USB ISP下载上拉电阻"),
    SV7ComponentSpec("SW2", "C318884", "BOOT_SW", 280, 360, "免烧录器USB ISP下载按键"),
    SV7ComponentSpec("R3", "C25804", "10k", 140, 460, "USB 5V分压上拉采样电阻"),
    SV7ComponentSpec("R4", "C25804", "10k", 280, 460, "USB 5V分压下拉采样电阻"),
    SV7ComponentSpec("U1", "C111292", "CH552G", 640, 560, "内置USB Bootloader自启与看门狗主控MCU"),
    SV7ComponentSpec("R2", "C21190", "1k", 480, 340, "状态LED限流电阻"),
    SV7ComponentSpec("LED1", "C2286", "KT-0603R", 620, 340, "守护板红光高亮状态指示灯"),
    SV7ComponentSpec("SW1", "C318884", "MODE_SW", 770, 340, "纯延时/看门狗模式切换键"),
    SV7ComponentSpec("R1", "C23179", "470R", 880, 690, "PC817C光耦限流电阻"),
    SV7ComponentSpec("U3", "C694856", "PC817C", 1020, 690, "PWRSW电气隔离光耦"),
    SV7ComponentSpec("J2", "C124375", "HOST_PWRSW", 1020, 540, "SV7主板开机排针"),
    SV7ComponentSpec("J3", "C124378", "SENSE_UART_1x4P", 1020, 380, "USB 5V采样与UART调试排针"),
]


SV7_PIN_CONNECTIONS: list[dict[str, str]] = [
    # Type-C power, shield, CC pull-downs, and USB 2.0 D+/D- for CH552G ISP
    {"designator": "J1", "pinNumber": "A1B12", "net": "GND", "flagType": "Ground"},
    {"designator": "J1", "pinNumber": "B1A12", "net": "GND", "flagType": "Ground"},
    {"designator": "J1", "pinNumber": "1", "net": "GND", "flagType": "Ground"},
    {"designator": "J1", "pinNumber": "2", "net": "GND", "flagType": "Ground"},
    {"designator": "J1", "pinNumber": "3", "net": "GND", "flagType": "Ground"},
    {"designator": "J1", "pinNumber": "4", "net": "GND", "flagType": "Ground"},
    {"designator": "J1", "pinNumber": "A4B9", "net": "VCC_5V", "flagType": "Power"},
    {"designator": "J1", "pinNumber": "B4A9", "net": "VCC_5V", "flagType": "Power"},
    {"designator": "J1", "pinNumber": "A5", "net": "USB_CC1"},
    {"designator": "J1", "pinNumber": "B5", "net": "USB_CC2"},
    {"designator": "J1", "pinNumber": "A6", "net": "USB_DP"},
    {"designator": "J1", "pinNumber": "B6", "net": "USB_DP"},
    {"designator": "J1", "pinNumber": "A7", "net": "USB_DM"},
    {"designator": "J1", "pinNumber": "B7", "net": "USB_DM"},
    {"designator": "R5", "pinNumber": "1", "net": "USB_CC1"},
    {"designator": "R5", "pinNumber": "2", "net": "GND", "flagType": "Ground"},
    {"designator": "R6", "pinNumber": "1", "net": "USB_CC2"},
    {"designator": "R6", "pinNumber": "2", "net": "GND", "flagType": "Ground"},
    # 5V & CH552G internal 3.3V LDO decoupling
    {"designator": "C2", "pinNumber": "1", "net": "VCC_5V", "flagType": "Power"},
    {"designator": "C2", "pinNumber": "2", "net": "GND", "flagType": "Ground"},
    {"designator": "C1", "pinNumber": "1", "net": "VCC_5V", "flagType": "Power"},
    {"designator": "C1", "pinNumber": "2", "net": "GND", "flagType": "Ground"},
    {"designator": "C3", "pinNumber": "1", "net": "VCC_3V3", "flagType": "Power"},
    {"designator": "C3", "pinNumber": "2", "net": "GND", "flagType": "Ground"},
    # USB ISP Bootloader strap (hold SW2 during Type-C plug-in pulls UDP via 10k to V33)
    {"designator": "R7", "pinNumber": "1", "net": "VCC_3V3", "flagType": "Power"},
    {"designator": "R7", "pinNumber": "2", "net": "BOOT_PULLUP"},
    {"designator": "SW2", "pinNumber": "1", "net": "BOOT_PULLUP"},
    {"designator": "SW2", "pinNumber": "3", "net": "USB_DP"},
    # USB 5V host power-state sense resistor divider (5V -> 2.5V AIN1)
    {"designator": "R3", "pinNumber": "1", "net": "USB_SENSE_5V"},
    {"designator": "R3", "pinNumber": "2", "net": "USB_ADC_DIV"},
    {"designator": "R4", "pinNumber": "1", "net": "USB_ADC_DIV"},
    {"designator": "R4", "pinNumber": "2", "net": "GND", "flagType": "Ground"},
    # CH552G MCU power, USB ISP & functional IO
    {"designator": "U1", "pinNumber": "15", "net": "VCC_5V", "flagType": "Power"},
    {"designator": "U1", "pinNumber": "14", "net": "GND", "flagType": "Ground"},
    {"designator": "U1", "pinNumber": "16", "net": "VCC_3V3", "flagType": "Power"},
    {"designator": "U1", "pinNumber": "12", "net": "USB_DP"},
    {"designator": "U1", "pinNumber": "13", "net": "USB_DM"},
    {"designator": "U1", "pinNumber": "2", "net": "USB_ADC_DIV"},
    {"designator": "U1", "pinNumber": "3", "net": "MCU_OPTO_TRIG"},
    {"designator": "U1", "pinNumber": "4", "net": "MODE_SEL"},
    {"designator": "U1", "pinNumber": "5", "net": "LED_STATUS_DRV"},
    {"designator": "U1", "pinNumber": "7", "net": "UART_TX"},
    {"designator": "U1", "pinNumber": "8", "net": "UART_RX"},
    # Status LED (KT-0603R C2286: pin 1 = Anode A, pin 2 = Cathode K)
    {"designator": "R2", "pinNumber": "1", "net": "LED_STATUS_DRV"},
    {"designator": "R2", "pinNumber": "2", "net": "LED_ANODE"},
    {"designator": "LED1", "pinNumber": "1", "net": "LED_ANODE"},
    {"designator": "LED1", "pinNumber": "2", "net": "GND", "flagType": "Ground"},
    # Mode toggle tactile switch (cross-switch poles 1-3, NOT internally shorted 1-2)
    {"designator": "SW1", "pinNumber": "1", "net": "MODE_SEL"},
    {"designator": "SW1", "pinNumber": "3", "net": "GND", "flagType": "Ground"},
    # Optocoupler isolated PWRSW trigger
    {"designator": "R1", "pinNumber": "1", "net": "MCU_OPTO_TRIG"},
    {"designator": "R1", "pinNumber": "2", "net": "OPTO_ANODE"},
    {"designator": "U3", "pinNumber": "1", "net": "OPTO_ANODE"},
    {"designator": "U3", "pinNumber": "2", "net": "GND", "flagType": "Ground"},
    {"designator": "U3", "pinNumber": "4", "net": "HOST_PWRSW"},
    {"designator": "U3", "pinNumber": "3", "net": "HOST_GND"},
    {"designator": "J2", "pinNumber": "1", "net": "HOST_PWRSW"},
    {"designator": "J2", "pinNumber": "2", "net": "HOST_GND"},
    # 4-pin USB 5V sense / UART debug header
    {"designator": "J3", "pinNumber": "1", "net": "USB_SENSE_5V"},
    {"designator": "J3", "pinNumber": "2", "net": "UART_RX"},
    {"designator": "J3", "pinNumber": "3", "net": "UART_TX"},
    {"designator": "J3", "pinNumber": "4", "net": "GND", "flagType": "Ground"},
]


def build_sv7_auditor_circuit() -> dict[str, Any]:
    """Build normalized circuit model matching V2 CH552G SV7_COMPONENTS & SV7_PIN_CONNECTIONS."""
    return {
        "rails": {
            "VCC_5V": 5.0,
            "VCC_3V3": 3.3,
            "MCU_OPTO_TRIG": 5.0,
            "LED_STATUS_DRV": 5.0,
            "USB_SENSE_5V": 5.0,
            "GND": 0.0,
            "HOST_GND": 0.0,
        },
        "isolated_domains": [
            {
                "name": "PWRSW_ISOLATION",
                "primary_nets": ["VCC_5V", "VCC_3V3", "GND", "MCU_OPTO_TRIG", "OPTO_ANODE"],
                "secondary_nets": ["HOST_PWRSW", "HOST_GND"],
            }
        ],
        "components": [
            {"ref": "U1", "type": "ic", "part": "CH552G", "power_pins": ["VCC", "V33"], "gnd_pins": ["GND"]},
            {"ref": "U3", "type": "optocoupler", "part": "PC817C", "anode_pin": "1", "cathode_pin": "2", "vf": 1.2},
            {"ref": "C1", "type": "capacitor", "value": "100nF", "rated_voltage": 50.0, "pins": ["1", "2"]},
            {"ref": "C2", "type": "capacitor", "value": "10uF", "rated_voltage": 10.0, "pins": ["1", "2"]},
            {"ref": "C3", "type": "capacitor", "value": "100nF", "rated_voltage": 50.0, "pins": ["1", "2"]},
            {"ref": "R1", "type": "resistor", "value": "470R", "pins": ["1", "2"]},
            {"ref": "R2", "type": "resistor", "value": "1k", "pins": ["1", "2"]},
            {"ref": "R3", "type": "resistor", "value": "10k", "pins": ["1", "2"]},
            {"ref": "R4", "type": "resistor", "value": "10k", "pins": ["1", "2"]},
            {"ref": "R5", "type": "resistor", "value": "5.1k", "pins": ["1", "2"]},
            {"ref": "R6", "type": "resistor", "value": "5.1k", "pins": ["1", "2"]},
            {"ref": "R7", "type": "resistor", "value": "10k", "pins": ["1", "2"]},
            {"ref": "LED1", "type": "led", "part": "KT-0603R", "anode_pin": "1", "cathode_pin": "2", "vf": 2.0},
        ],
        "nets": {
            "VCC_5V": {"pins": ["J1.A4B9", "J1.B4A9", "U1.VCC", "C1.1", "C2.1"]},
            "VCC_3V3": {"pins": ["U1.V33", "C3.1", "R7.1"]},
            "GND": {
                "pins": [
                    "J1.A1B12",
                    "J1.B1A12",
                    "J1.1",
                    "J1.2",
                    "J1.3",
                    "J1.4",
                    "R5.2",
                    "R6.2",
                    "C1.2",
                    "C2.2",
                    "C3.2",
                    "R4.2",
                    "U1.GND",
                    "LED1.2",
                    "SW1.3",
                    "U3.2",
                    "J3.4",
                ]
            },
            "USB_CC1": {"pins": ["J1.A5", "R5.1"]},
            "USB_CC2": {"pins": ["J1.B5", "R6.1"]},
            "USB_DP": {"pins": ["J1.A6", "J1.B6", "SW2.3", "U1.12"]},
            "USB_DM": {"pins": ["J1.A7", "J1.B7", "U1.13"]},
            "BOOT_PULLUP": {"pins": ["R7.2", "SW2.1"]},
            "USB_SENSE_5V": {"pins": ["J3.1", "R3.1"]},
            "USB_ADC_DIV": {"pins": ["R3.2", "R4.1", "U1.2"]},
            "MCU_OPTO_TRIG": {"pins": ["U1.3", "R1.1"]},
            "OPTO_ANODE": {"pins": ["R1.2", "U3.1"]},
            "MODE_SEL": {"pins": ["U1.4", "SW1.1"]},
            "LED_STATUS_DRV": {"pins": ["U1.5", "R2.1"]},
            "LED_ANODE": {"pins": ["R2.2", "LED1.1"]},
            "UART_TX": {"pins": ["U1.7", "J3.3"]},
            "UART_RX": {"pins": ["U1.8", "J3.2"]},
            "HOST_PWRSW": {"pins": ["U3.4", "J2.1"]},
            "HOST_GND": {"pins": ["U3.3", "J2.2"]},
        },
    }


def _decode_b64_to_file(b64_data: str | None, out_path: Path) -> bool:
    if not b64_data:
        return False
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(base64.b64decode(b64_data))
    return True


SV7_PCB_BOARD_MIL = (2165, 1417)
SV7_MOUNTING_HOLES_MIL: list[tuple[int, int]] = [
    (140, -140),
    (2025, -140),
    (140, -1277),
    (2025, -1277),
]


@dataclass(frozen=True)
class SV7PCBPlacement:
    """PCB footprint coordinate inside the 2165x1417 mil (55x36mm) board outline."""

    designator: str
    x: float
    y: float
    rotation: int = 0


SV7_PCB_PLACEMENT: list[SV7PCBPlacement] = [
    SV7PCBPlacement("J1", 145, -708, 270),
    SV7PCBPlacement("R5", 420, -480, 0),
    SV7PCBPlacement("R6", 420, -935, 0),
    SV7PCBPlacement("C2", 520, -310, 0),
    SV7PCBPlacement("C1", 720, -310, 0),
    SV7PCBPlacement("C3", 920, -310, 0),
    SV7PCBPlacement("U1", 960, -640, 0),
    SV7PCBPlacement("R7", 620, -950, 0),
    SV7PCBPlacement("SW2", 620, -1140, 0),
    SV7PCBPlacement("R3", 1240, -920, 0),
    SV7PCBPlacement("R4", 1420, -920, 0),
    SV7PCBPlacement("R2", 920, -1140, 0),
    SV7PCBPlacement("LED1", 1080, -1140, 0),
    SV7PCBPlacement("SW1", 1280, -1140, 0),
    SV7PCBPlacement("R1", 1220, -420, 0),
    SV7PCBPlacement("U3", 1600, -420, 0),
    SV7PCBPlacement("J2", 2005, -600, 90),
    SV7PCBPlacement("J3", 1700, -1140, 0),
]


def serialize_sv7_components(
    components: list[SV7ComponentSpec] | None = None,
) -> list[dict[str, Any]]:
    """Serialize component specs to camelCase JSON objects expected by `sv7_generate.js`."""
    items = components if components is not None else SV7_COMPONENTS
    return [
        {
            "designator": c.designator,
            "lcscId": c.lcsc_id,
            "value": c.value,
            "x": c.x,
            "y": c.y,
            "rotation": c.rotation,
            "mirror": c.mirror,
        }
        for c in items
    ]


def _ensure_eprj3_and_open_session(
    bridge: EasyEDACLIBridge,
    project_friendly_name: str,
    project_name: str | None,
    eprj3_path: Path | None,
) -> tuple[str, str]:
    """Ensure an `.eprj3` project exists on disk and open it in a dedicated CLI session."""
    doc = bridge.doctor()
    if not doc.ok or not doc.raw.get("value", {}).get("connected"):
        raise RuntimeError("lceda-pro编辑器未连接，请先打开嘉立创EDA专业版4.1.70+并进入半离线模式")

    target_eprj3 = eprj3_path or Path(
        f"D:/administrator/files/LCEDA-Pro/projects/{project_friendly_name}/{project_friendly_name}.eprj3"
    )
    if not target_eprj3.is_file():
        sess_res = bridge.run_json_command(["session", "list"])
        sessions = sess_res.raw.get("value", []) if sess_res.ok else []
        alive = [s for s in sessions if s.get("status") == "alive"]
        if not alive:
            raise RuntimeError("未找到alive状态的lceda-pro会话用于初始化工程")
        helper_sid = str(alive[0]["sessionId"])
        create_args = {
            "friendlyName": project_friendly_name,
            "projectName": project_name or "sv7-powerguard",
        }
        create_code = (
            "const a = __CLI__.args;"
            "const id = await eda.dmt_Project.createProject("
            "a.friendlyName, a.projectName, undefined, undefined, "
            "'SV7小主机智能电源守护板', undefined, 'eprj3');"
            "if (!id) throw new Error('createProject failed');"
            "return { projectId: id };"
        )
        c_res = bridge.run_json_command(
            [
                "invoke",
                "--session",
                helper_sid,
                "--code",
                create_code,
                "--args",
                json.dumps(create_args, ensure_ascii=False),
            ]
        )
        if not c_res.ok:
            raise RuntimeError(f"初始化.eprj3工程失败: {json.dumps(c_res.raw, ensure_ascii=False)}")

    if not target_eprj3.is_file():
        raise RuntimeError(f"未找到目标工程文件: {target_eprj3}")

    target_norm = str(target_eprj3.resolve()).replace("\\", "/").lower()
    sess_res = bridge.run_json_command(["session", "list"])
    if sess_res.ok:
        for s in sess_res.raw.get("value", []):
            s_path = str(s.get("path") or "").replace("\\", "/").lower()
            if s.get("status") == "alive" and s_path == target_norm:
                return str(s["sessionId"]), str(target_eprj3).replace("\\", "/")

    open_res = bridge.open_project(target_eprj3, headless=False)
    if not open_res.ok:
        raise RuntimeError(f"lceda-pro open打开工程失败: {json.dumps(open_res.raw, ensure_ascii=False)}")
    val = open_res.raw.get("value")
    if isinstance(val, dict) and "sessionId" in val:
        session_id = str(val["sessionId"])
    elif isinstance(val, (str, int)):
        session_id = str(val)
    else:
        raise RuntimeError(f"open返回缺少sessionId: {json.dumps(open_res.raw, ensure_ascii=False)}")
    return session_id, str(target_eprj3).replace("\\", "/")


def generate_sv7_live(
    out_dir: Path,
    runs_dir: Path | None = None,
    project_name: str | None = None,
    project_friendly_name: str = "SV7智能电源守护板",
    eprj3_path: Path | None = None,
) -> dict[str, Any]:
    """Generate the SV7 PowerGuard .eprj3 schematic/PCB in live JLCEDA Pro and export artifacts."""
    out_dir.mkdir(parents=True, exist_ok=True)
    auditor = ElectricalMarginAuditor()
    audit_report = auditor.audit(build_sv7_auditor_circuit())
    (out_dir / "margin_audit_report.json").write_text(
        json.dumps(audit_report.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    if not audit_report.passed:
        raise RuntimeError("SV7 pre-generation electrical margin audit failed")

    bridge = EasyEDACLIBridge(runs_dir=runs_dir or Path("runs/sv7_live"), timeout_s=120)
    session_id, resolved_eprj3 = _ensure_eprj3_and_open_session(
        bridge=bridge,
        project_friendly_name=project_friendly_name,
        project_name=project_name,
        eprj3_path=eprj3_path,
    )
    script_path = Path(__file__).resolve().parent / "scripts" / "sv7_generate.js"

    payload_args: dict[str, Any] = {
        "useCurrentProject": True,
        "projectFriendlyName": project_friendly_name,
        "components": serialize_sv7_components(),
        "pinConnections": SV7_PIN_CONNECTIONS,
        "stubLength": 30,
    }
    if project_name:
        payload_args["projectName"] = project_name

    res = bridge.invoke_code_file(
        session_id=session_id,
        code_file=script_path,
        args_obj=payload_args,
        timeout_ms=120000,
    )
    if not res.ok:
        raise RuntimeError(f"sv7_generate.js failed: {json.dumps(res.raw, ensure_ascii=False)}")

    val = res.raw.get("value") or {}
    art = val.get("artifacts") or {}
    saved_files: list[str] = []

    if _decode_b64_to_file(art.get("bomCsvBase64"), out_dir / "sv7_powerguard_bom.csv"):
        saved_files.append("sv7_powerguard_bom.csv")
    if _decode_b64_to_file(art.get("netlistBase64"), out_dir / "sv7_powerguard.net"):
        saved_files.append("sv7_powerguard.net")
    sch_name = art.get("schPngName") or "sv7_powerguard_sch.png"
    if _decode_b64_to_file(art.get("schPngBase64"), out_dir / sch_name):
        saved_files.append(sch_name)
    if _decode_b64_to_file(art.get("pcbPngBase64"), out_dir / "sv7_powerguard_pcb.png"):
        saved_files.append("sv7_powerguard_pcb.png")

    drc_summary = {
        "drcStrictBool": val.get("drcStrictBool"),
        "drcVerbose": val.get("drcVerbose"),
    }
    (out_dir / "drc_report.json").write_text(
        json.dumps(drc_summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    saved_files.extend(["drc_report.json", "margin_audit_report.json"])

    summary = {
        "eprj3Path": resolved_eprj3,
        "sessionId": session_id,
        "projectId": val.get("projectId"),
        "projectName": val.get("projectName"),
        "boardName": val.get("boardName"),
        "identity": val.get("identity"),
        "placedCount": val.get("placedCount"),
        "wireCount": val.get("wireCount"),
        "noConnectCount": val.get("noConnectCount"),
        "drcStrictBool": val.get("drcStrictBool"),
        "drcErrorCount": len(val.get("drcVerbose", [])) if isinstance(val.get("drcVerbose"), list) else -1,
        "pcbStatus": val.get("pcbStatus"),
        "marginAuditPassed": audit_report.passed,
        "marginAuditScore": audit_report.score,
        "savedFiles": saved_files,
        "outDir": str(out_dir).replace("\\", "/"),
    }
    (out_dir / "generation_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return summary


def layout_sv7_pcb(
    out_dir: Path,
    runs_dir: Path | None = None,
    project_friendly_name: str = "SV7智能电源守护板",
    eprj3_path: Path | None = None,
) -> dict[str, Any]:
    """Create board outline, place all 18 footprints, auto-route, check DRC, and export 2D/3D/Gerber/CPL."""
    out_dir.mkdir(parents=True, exist_ok=True)
    bridge = EasyEDACLIBridge(runs_dir=runs_dir or Path("runs/sv7_pcb"), timeout_s=180)
    session_id, resolved_eprj3 = _ensure_eprj3_and_open_session(
        bridge=bridge,
        project_friendly_name=project_friendly_name,
        project_name=None,
        eprj3_path=eprj3_path,
    )
    script_path = Path(__file__).resolve().parent / "scripts" / "sv7_pcb_layout.js"
    payload_args = {
        "boardWidth": SV7_PCB_BOARD_MIL[0],
        "boardHeight": SV7_PCB_BOARD_MIL[1],
        "mountingHoles": [list(h) for h in SV7_MOUNTING_HOLES_MIL],
        "placements": [
            {"designator": p.designator, "x": p.x, "y": p.y, "rotation": p.rotation}
            for p in SV7_PCB_PLACEMENT
        ],
    }
    res = bridge.invoke_code_file(
        session_id=session_id,
        code_file=script_path,
        args_obj=payload_args,
        timeout_ms=180000,
    )
    if not res.ok:
        raise RuntimeError(f"sv7_pcb_layout.js failed: {json.dumps(res.raw, ensure_ascii=False)}")

    val = res.raw.get("value") or {}
    art = val.get("artifacts") or {}
    saved_files: list[str] = []

    if _decode_b64_to_file(art.get("pcbCanvasPngBase64"), out_dir / "sv7_powerguard_pcb.png"):
        saved_files.append("sv7_powerguard_pcb.png")
    if _decode_b64_to_file(art.get("pcb2dPngBase64"), out_dir / "sv7_powerguard_pcb_2d.png"):
        saved_files.append("sv7_powerguard_pcb_2d.png")
    if _decode_b64_to_file(art.get("pcb3dPngBase64"), out_dir / "sv7_powerguard_pcb_3d.png"):
        saved_files.append("sv7_powerguard_pcb_3d.png")
    gerber_name = art.get("gerberName") or "sv7_powerguard_gerber.zip"
    if not gerber_name.lower().endswith(".zip"):
        gerber_name += ".zip"
    if _decode_b64_to_file(art.get("gerberZipBase64"), out_dir / gerber_name):
        saved_files.append(gerber_name)
    cpl_name = art.get("cplName") or "sv7_powerguard_cpl.csv"
    if not cpl_name.lower().endswith(".csv"):
        cpl_name += ".csv"
    if _decode_b64_to_file(art.get("cplBase64"), out_dir / cpl_name):
        saved_files.append(cpl_name)

    pcb_drc = {
        "drcStrictBool": val.get("drcStrictBool"),
        "drcVerbose": val.get("drcVerbose"),
    }
    (out_dir / "pcb_drc_report.json").write_text(
        json.dumps(pcb_drc, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    saved_files.append("pcb_drc_report.json")

    summary = {
        "eprj3Path": resolved_eprj3,
        "sessionId": session_id,
        "pcbUuid": val.get("pcbUuid"),
        "pcbName": val.get("pcbName"),
        "boardSizeMil": val.get("boardSizeMil"),
        "j1Final": val.get("j1Final"),
        "holeIds": val.get("holeIds"),
        "pourIds": val.get("pourIds"),
        "movedCount": val.get("movedCount"),
        "missed": val.get("missed"),
        "autoRouteResult": val.get("autoRouteResult"),
        "autoRouteError": val.get("autoRouteError"),
        "drcStrictBool": val.get("drcStrictBool"),
        "drcErrorCount": len(val.get("drcVerbose", [])) if isinstance(val.get("drcVerbose"), list) else -1,
        "savedFiles": saved_files,
        "outDir": str(out_dir).replace("\\", "/"),
    }
    (out_dir / "pcb_layout_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return summary
