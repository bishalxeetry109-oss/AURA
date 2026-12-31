"""Read-only local listening-port discovery (Stage UI-07).

Only inspects OS tables already present on the machine: ``netstat -ano`` on
Windows or ``ss -ltnp`` elsewhere. It never scans the network or starts or
stops any process.
"""
from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass


@dataclass
class PortInfo:
    protocol: str
    address: str
    port: int
    pid: int = 0
    process: str = ""


def parse_windows_netstat(text: str, processes: dict[int, str] | None = None) -> list[PortInfo]:
    """Parse ``netstat -ano`` output for LISTENING TCP sockets."""
    lookup = processes or {}
    rows: list[PortInfo] = []
    seen: set[tuple[str, int]] = set()
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 5:
            continue
        proto = parts[0].upper()
        if proto not in ("TCP", "TCPv6") or parts[3].upper() != "LISTENING":
            continue
        local = parts[1]
        if ":" not in local:
            continue
        address, _, port_text = local.rpartition(":")
        if not port_text.isdigit():
            continue
        try:
            pid = int(parts[-1])
        except ValueError:
            pid = 0
        key = (address, int(port_text))
        if key in seen:
            continue
        seen.add(key)
        rows.append(
            PortInfo(
                protocol="tcp",
                address=address,
                port=int(port_text),
                pid=pid,
                process=lookup.get(pid, ""),
            )
        )
    return rows


def parse_unix_ss(text: str) -> list[PortInfo]:
    """Parse ``ss -ltnp`` output for listening TCP sockets."""
    rows: list[PortInfo] = []
    for line in text.splitlines():
        if "LISTEN" not in line:
            continue
        match = re.search(r"LISTEN\s+\d+\s+\d+\s+(\S+)\s+(.+)$", line)
        if not match:
            continue
        address, _, port_text = match.group(1).rpartition(":")
        if not port_text.isdigit():
            continue
        pid_match = re.search(r"pid=(\d+)", match.group(2))
        name_match = re.search(r'"([^"]+)"', match.group(2))
        rows.append(
            PortInfo(
                protocol="tcp",
                address=address.strip("[]"),
                port=int(port_text),
                pid=int(pid_match.group(1)) if pid_match else 0,
                process=name_match.group(1) if name_match else "",
            )
        )
    return rows


def _windows_process_names() -> dict[int, str]:
    try:
        proc = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            timeout=4,
            check=False,
        )
    except Exception:
        return {}
    names: dict[int, str] = {}
    for line in proc.stdout.splitlines():
        parts = [part.strip('"') for part in line.split('","')]
        if len(parts) >= 2:
            name = parts[0].strip('"')
            try:
                pid = int(parts[1].strip('"'))
            except ValueError:
                continue
            names[pid] = name
    return names


def list_listening_ports(timeout: float = 4.0) -> list[PortInfo]:
    """Return listening TCP ports currently reported by the OS."""
    try:
        if sys.platform.startswith("win"):
            proc = subprocess.run(
                ["netstat", "-ano", "-p", "tcp"],
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
            return parse_windows_netstat(proc.stdout, _windows_process_names())
        proc = subprocess.run(
            ["ss", "-ltnp"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return parse_unix_ss(proc.stdout)
    except Exception:
        return []
