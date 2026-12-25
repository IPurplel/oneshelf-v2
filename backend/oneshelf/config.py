"""Runtime configuration from ONESHELF_* (ARCHITECTURE 12). There is deliberately NO PIN setting (4.4, P-8)."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from ipaddress import IPv4Network, IPv6Network, ip_network
from pathlib import Path

from oneshelf.settings import defaults

_TRUE = {"1", "true", "yes", "on"}


def _flag(env: Mapping[str, str], name: str) -> bool:
    return env.get(name, "").strip().lower() in _TRUE


@dataclass(frozen=True)
class Config:
    data_dir: Path
    cache_dir_override: Path | None = None
    content_dir_override: Path | None = (
        None  # ONESHELF_CONTENT_DIR: permanent downloads and imports (phase 3)
    )
    backup_dir_override: Path | None = None  # ONESHELF_BACKUP_DIR: nightly database backups (phase 3)
    ram_cache_bytes: int = defaults.RAM_CACHE_MAX_BYTES
    bind: str = "0.0.0.0"  # noqa: S104  (LAN server; TrustedNetwork middleware guards it)
    port: int = 8420
    trusted_networks: tuple[IPv4Network | IPv6Network, ...] = defaults.TRUSTED_NETWORKS
    allowed_hosts: tuple[str, ...] = ()
    fake_sources: bool = False
    web_dir: Path | None = None
    http_trust_env: bool = False
    log_level: str = "INFO"
    pdf_render_workers: int = defaults.PDF_RENDER_WORKERS
    warp_auto: bool = False
    noorbook_warp: bool = False
    noorbook_vpn: bool = False
    warp_sources: tuple[str, ...] = ()
    noorbook_file_hosts: tuple[
        str, ...
    ] = ()  # O-10: the PDF host found on the home server; empty = link only

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> Config:
        def get(name: str) -> str | None:
            v = env.get(f"ONESHELF_{name}", "").strip()
            return v or None

        kwargs: dict[str, object] = {"data_dir": Path(get("DATA_DIR") or "data")}
        if (v := get("CACHE_DIR")) is not None:
            kwargs["cache_dir_override"] = Path(v)
        if (v := get("CONTENT_DIR")) is not None:
            kwargs["content_dir_override"] = Path(v)
        if (v := get("BACKUP_DIR")) is not None:
            kwargs["backup_dir_override"] = Path(v)
        if (v := get("RAM_CACHE_MIB")) is not None:
            kwargs["ram_cache_bytes"] = max(0, int(v)) * 2**20
        if (v := get("BIND")) is not None:
            kwargs["bind"] = v
        if (v := get("PORT")) is not None:
            kwargs["port"] = int(v)
        if (v := get("TRUSTED_NETWORKS")) is not None:
            kwargs["trusted_networks"] = tuple(ip_network(p.strip()) for p in v.split(",") if p.strip())
        if (v := get("ALLOWED_HOSTS")) is not None:
            kwargs["allowed_hosts"] = tuple(p.strip().lower() for p in v.split(",") if p.strip())
        kwargs["fake_sources"] = _flag(env, "ONESHELF_FAKE_SOURCES")
        if (v := get("WEB_DIR")) is not None:
            kwargs["web_dir"] = Path(v)
        kwargs["http_trust_env"] = _flag(env, "ONESHELF_HTTP_TRUST_ENV")
        if (v := get("LOG_LEVEL")) is not None:
            kwargs["log_level"] = v.upper()
        if (v := get("PDF_RENDER_WORKERS")) is not None:
            kwargs["pdf_render_workers"] = max(1, int(v))
        kwargs["warp_auto"] = _flag(env, "ONESHELF_WARP_AUTO")
        kwargs["noorbook_vpn"] = _flag(env, "ONESHELF_NOORBOOK_VPN")
        kwargs["noorbook_warp"] = _flag(env, "ONESHELF_NOORBOOK_WARP")
        if (v := get("WARP_SOURCES")) is not None:
            selected = tuple(dict.fromkeys(s.strip().lower() for s in v.split(",") if s.strip()))
            if set(selected) - {*defaults.COLLECTIONS, "safahat"}:
                raise ValueError("ONESHELF_WARP_SOURCES expects collection ids or safahat")
            kwargs["warp_sources"] = selected
        if (v := get("NOORBOOK_FILE_HOSTS")) is not None:
            kwargs["noorbook_file_hosts"] = tuple(p.strip().lower() for p in v.split(",") if p.strip())
        return cls(**kwargs)  # type: ignore[arg-type]

    @property
    def db_path(self) -> Path:
        return self.data_dir / "oneshelf.db"

    @property
    def cache_dir(self) -> Path:
        return self.cache_dir_override or self.data_dir / "cache"

    @property
    def content_dir(self) -> Path:
        return self.content_dir_override or self.data_dir / "content"

    @property
    def backup_dir(self) -> Path:
        return self.backup_dir_override or self.content_dir / defaults.BACKUP_DEFAULT_SUBDIR

    @property
    def snapshots_dir(self) -> Path:
        return self.data_dir / "snapshots"

    @property
    def sources_dir(self) -> Path:
        return self.data_dir / "sources"
