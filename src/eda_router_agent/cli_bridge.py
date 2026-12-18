"""Cross-platform bridge to JLCEDA Pro / EasyEDA Pro built-in CLI (v4.1.70+)."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any

MIN_CLI_VERSION = (4, 1, 70)
VERSION_RE = re.compile(r"(?:JLCEDA Pro|EasyEDA Pro)\s+(\d+)\.(\d+)\.(\d+)")


@dataclass
class EasyEDAInstallation:
    """Metadata for a detected JLCEDA Pro / EasyEDA Pro binary."""

    ok: bool
    distribution: str
    executable: str
    install_dir: str
    version: str
    version_ok: bool
    on_path: bool
    source: str
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize installation info to a dict."""
        return asdict(self)


@dataclass
class CLICommandResult:
    """Normalized JSON envelope returned by an lceda-pro CLI call."""

    ok: bool
    command: list[str]
    returncode: int
    raw: dict[str, Any]
    stdout: str
    stderr: str
    evidence_path: str | None = None


def parse_version_tuple(text: str) -> tuple[str, tuple[int, int, int] | None]:
    """Extract semantic version string and numeric tuple from `--help` output."""
    match = VERSION_RE.search(text or "")
    if not match:
        return "", None
    major, minor, patch = int(match.group(1)), int(match.group(2)), int(match.group(3))
    return f"{major}.{minor}.{patch}", (major, minor, patch)


class EasyEDACLIBridge:
    """Discovers and invokes JLCEDA Pro / EasyEDA Pro CLI safely with step evidence logging."""

    def __init__(
        self,
        executable: str | None = None,
        runs_dir: Path | None = None,
        timeout_s: int = 30,
    ) -> None:
        self._explicit_executable = executable
        self.runs_dir = runs_dir
        self.timeout_s = timeout_s
        self._step_counter = 0

    def detect(self) -> EasyEDAInstallation:
        """Locate the client executable and verify its `--help` version >= 4.1.70."""
        candidates = self._discover_candidates()
        if not candidates:
            return EasyEDAInstallation(
                ok=False,
                distribution="",
                executable="",
                install_dir="",
                version="",
                version_ok=False,
                on_path=False,
                source="none",
                error="未找到lceda-pro或easyeda-pro可执行文件，请安装嘉立创EDA专业版v4.1.70+",
            )

        exe_path, dist, on_path, source = candidates[0]
        proc = subprocess.run(
            [exe_path, "--help"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=self.timeout_s,
        )
        ver_str, ver_tuple = parse_version_tuple(proc.stdout)
        version_ok = ver_tuple is not None and ver_tuple >= MIN_CLI_VERSION
        return EasyEDAInstallation(
            ok=(proc.returncode == 0 and bool(ver_str)),
            distribution=dist,
            executable=exe_path.replace("\\", "/"),
            install_dir=str(Path(exe_path).parent).replace("\\", "/"),
            version=ver_str or "unknown",
            version_ok=version_ok,
            on_path=on_path,
            source=source,
            error=None if version_ok else f"CLI版本{ver_str or 'unknown'}低于要求4.1.70",
        )

    def _discover_candidates(self) -> list[tuple[str, str, bool, str]]:
        seen: set[str] = set()
        results: list[tuple[str, str, bool, str]] = []

        def add(path_str: str, dist: str, on_path: bool, source: str) -> None:
            if not path_str:
                return
            p = Path(path_str)
            if not p.is_file():
                return
            norm = str(p.resolve()).lower()
            if norm in seen:
                return
            seen.add(norm)
            results.append((str(p.resolve()), dist, on_path, source))

        if self._explicit_executable:
            leaf = Path(self._explicit_executable).stem.lower()
            dist = "easyeda-pro" if "easyeda" in leaf else "lceda-pro"
            add(self._explicit_executable, dist, False, "explicit")

        for cmd in ("lceda-pro", "easyeda-pro"):
            found = shutil.which(cmd)
            if found:
                add(found, cmd, True, "PATH")

        if os.name == "nt":
            for path_str, dist, source in self._query_windows_registry():
                add(path_str, dist, False, source)
            common_dirs = [
                (r"D:\apps\lceda-pro\lceda-pro.exe", "lceda-pro"),
                (r"C:\Program Files\lceda-pro\lceda-pro.exe", "lceda-pro"),
                (r"C:\Program Files\easyeda-pro\easyeda-pro.exe", "easyeda-pro"),
            ]
            for path_str, dist in common_dirs:
                add(path_str, dist, False, "common-dir")

        return results

    @staticmethod
    def _query_windows_registry() -> list[tuple[str, str, str]]:
        hits: list[tuple[str, str, str]] = []
        try:
            import winreg
        except ImportError:
            return hits

        roots = [
            (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        ]
        for hive, subkey_path in roots:
            try:
                key = winreg.OpenKey(hive, subkey_path)
            except OSError:
                continue
            with key:
                count = winreg.QueryInfoKey(key)[0]
                for i in range(count):
                    try:
                        sub_name = winreg.EnumKey(key, i)
                        with winreg.OpenKey(key, sub_name) as sub:
                            loc, _ = winreg.QueryValueEx(sub, "InstallLocation")
                    except OSError:
                        continue
                    for exe_name, dist in (("lceda-pro.exe", "lceda-pro"), ("easyeda-pro.exe", "easyeda-pro")):
                        candidate = Path(str(loc).strip('"')) / exe_name
                        if candidate.is_file():
                            hits.append((str(candidate), dist, "registry"))
        return hits

    def _resolve_executable(self) -> str:
        info = self.detect()
        if not info.ok or not info.version_ok:
            raise RuntimeError(info.error or "No valid EasyEDA Pro CLI found")
        return info.executable

    def run_json_command(self, args: list[str], timeout_s: int | None = None) -> CLICommandResult:
        """Execute a CLI subcommand expecting a JSON envelope and persist step evidence."""
        exe = self._resolve_executable()
        cmd = [exe, *args]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s or self.timeout_s,
        )
        raw: dict[str, Any] = {}
        try:
            raw = json.loads(proc.stdout.strip()) if proc.stdout.strip() else {}
        except json.JSONDecodeError:
            raw = {"ok": False, "parseError": "Invalid JSON output", "stdout": proc.stdout[:1000]}

        ok = proc.returncode == 0 and bool(raw.get("ok", False))
        evidence_path = self._write_evidence(args, proc.returncode, raw)
        return CLICommandResult(
            ok=ok,
            command=cmd,
            returncode=proc.returncode,
            raw=raw,
            stdout=proc.stdout,
            stderr=proc.stderr,
            evidence_path=evidence_path,
        )

    def _write_evidence(self, args: list[str], returncode: int, raw: dict[str, Any]) -> str | None:
        if self.runs_dir is None:
            return None
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self._step_counter += 1
        fname = f"step_{self._step_counter:03d}_{args[0]}.json"
        target = self.runs_dir / fname
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "args": args,
            "returncode": returncode,
            "response": raw,
        }
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(target).replace("\\", "/")

    def doctor(self) -> CLICommandResult:
        """Probe the running editor bridge."""
        return self.run_json_command(["doctor"])

    def mode_query(self) -> CLICommandResult:
        """Query the editor run mode (offline / half_offline / online)."""
        return self.run_json_command(["mode", "query"])

    def doc_api_search(self, keyword: str) -> CLICommandResult:
        """Progressively search the static `eda` API namespace by keyword."""
        return self.run_json_command(["doc", "api", "--search", keyword])

    def doc_api_method(self, class_name: str, method_name: str) -> CLICommandResult:
        """Inspect a single API method signature under `eda`."""
        return self.run_json_command(["doc", "api", "--class-name", class_name, "--method-name", method_name])

    def doc_format_search(self, keyword: str) -> CLICommandResult:
        """Progressively search design file format types."""
        return self.run_json_command(["doc", "format", "--search", keyword])

    def format_validate(self, file_path: Path, fail_on_problem: bool = True) -> CLICommandResult:
        """Validate a generated or modified `.esch2`/`.epcb2`/`.epan2` text file."""
        args = ["format", "validate", "--file", str(file_path).replace("\\", "/")]
        if fail_on_problem:
            args.append("--fail-on-problem")
        return self.run_json_command(args)

    def open_project(self, project_path: Path | None = None, headless: bool = False) -> CLICommandResult:
        """Open a project (or bare editor) and return its session id."""
        args = ["open"]
        if project_path is not None:
            args.extend(["--path", str(project_path).replace("\\", "/")])
        if headless:
            args.extend(["--headless", "true"])
        return self.run_json_command(args)

    def invoke_code_file(
        self,
        session_id: str | int,
        code_file: Path,
        args_obj: dict[str, Any] | None = None,
        timeout_ms: int = 60000,
    ) -> CLICommandResult:
        """Execute a JS source file via `--code-file` inside an active editor session."""
        args = [
            "invoke",
            "--session",
            str(session_id),
            "--code-file",
            str(code_file).replace("\\", "/"),
            "--timeout",
            str(timeout_ms),
        ]
        if args_obj is not None:
            args.extend(["--args", json.dumps(args_obj, ensure_ascii=False)])
        return self.run_json_command(args, timeout_s=max(30, int(timeout_ms / 1000) + 15))

    def close_session(self, session_id: str | int, destroy: bool = True) -> CLICommandResult:
        """Close an editor session, optionally destroying the window."""
        args = ["session", "close", "--session", str(session_id)]
        if destroy:
            args.append("--destroy")
        return self.run_json_command(args)
