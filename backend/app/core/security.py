"""Offline Air-Gap Enforcer & SHA-256 Integrity Seal for Competition Mode."""

from __future__ import annotations

import hashlib
import ipaddress
import pathlib
import socket
from typing import Any


class OfflineSecurityError(RuntimeError):
    """Raised if code attempts any external network call while Air-Gap is locked."""


class AirGapEnforcer:
    _enabled: bool = False
    _orig_connect: Any = None
    _orig_connect_ex: Any = None

    @classmethod
    def is_allowed_host(cls, host: str) -> bool:
        if not host:
            return True
        if host in ("localhost", "127.0.0.1", "::1", "0.0.0.0"):
            return True
        try:
            ip = ipaddress.ip_address(host)
            return ip.is_loopback or ip.is_private
        except ValueError:
            # Domain names are blocked in strict offline mode
            return False

    @classmethod
    def enable(cls) -> None:
        if cls._enabled:
            return
        cls._orig_connect = socket.socket.connect
        cls._orig_connect_ex = socket.socket.connect_ex

        def guarded_connect(sock_self: socket.socket, address: Any) -> Any:
            if isinstance(address, tuple) and len(address) >= 1:
                host = str(address[0])
                if not cls.is_allowed_host(host):
                    raise OfflineSecurityError(
                        f"Musobaqa oflayn rejimida tashqi tarmoq manzili bloklandi: {host}"
                    )
            return cls._orig_connect(sock_self, address)

        def guarded_connect_ex(sock_self: socket.socket, address: Any) -> Any:
            if isinstance(address, tuple) and len(address) >= 1:
                host = str(address[0])
                if not cls.is_allowed_host(host):
                    raise OfflineSecurityError(
                        f"Musobaqa oflayn rejimida tashqi tarmoq manzili bloklandi: {host}"
                    )
            return cls._orig_connect_ex(sock_self, address)

        socket.socket.connect = guarded_connect  # type: ignore[method-assign]
        socket.socket.connect_ex = guarded_connect_ex  # type: ignore[method-assign]
        cls._enabled = True

    @classmethod
    def is_enabled(cls) -> bool:
        return cls._enabled


def compute_integrity_seal(root_dir: pathlib.Path, active_model: str) -> str:
    """Computes a deterministic SHA-256 seal across the KB, prompts, and active model."""
    h = hashlib.sha256()
    h.update(active_model.encode("utf-8"))
    files_to_hash = [
        root_dir / "data" / "processed" / "konstitutsiya_2026.json",
        root_dir / "data" / "enriched" / "constitutional_facts_matrix.json",
        root_dir / "data" / "enriched" / "legacy_traps_1992.json",
        root_dir / "backend" / "app" / "agent" / "prompts.py",
        root_dir / "backend" / "app" / "agent" / "verifier.py",
    ]
    for fp in files_to_hash:
        if fp.exists():
            h.update(fp.read_bytes())
    return f"sha256:{h.hexdigest()[:24]}"
