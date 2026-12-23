import math
import re
from dataclasses import dataclass
from pathlib import Path

DEFAULT_MAX_FILE_BYTES = 1_048_576
DEFAULT_MAX_NETWORK_RESPONSE_BYTES = 1_048_576
DEFAULT_NETWORK_TIMEOUT_SECONDS = 5.0


@dataclass(frozen=True, slots=True)
class Capabilities:
    """Host-granted filesystem, network, environment, and GUI permissions."""

    read_roots: tuple[Path, ...] = ()
    write_roots: tuple[Path, ...] = ()
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES
    network_hosts: tuple[str, ...] = ()
    environment_names: tuple[str, ...] = ()
    allow_gui: bool = False
    max_network_response_bytes: int = DEFAULT_MAX_NETWORK_RESPONSE_BYTES
    network_timeout_seconds: float = DEFAULT_NETWORK_TIMEOUT_SECONDS

    def __post_init__(self) -> None:
        if not isinstance(self.allow_gui, bool):
            raise TypeError("allow_gui must be a boolean")
        object.__setattr__(
            self, "read_roots", tuple(Path(root).resolve() for root in self.read_roots)
        )
        object.__setattr__(
            self,
            "write_roots",
            tuple(Path(root).resolve() for root in self.write_roots),
        )
        if any(not isinstance(host, str) for host in self.network_hosts):
            raise TypeError("network_hosts entries must be strings")
        normalized_hosts = tuple(
            host.lower().rstrip(".") for host in self.network_hosts
        )
        if any(
            not host or "/" in host or ":" in host or "@" in host
            for host in normalized_hosts
        ):
            raise ValueError("network_hosts must contain host names only")
        object.__setattr__(self, "network_hosts", normalized_hosts)
        if any(
            not isinstance(name, str)
            or re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) is None
            for name in self.environment_names
        ):
            raise ValueError("environment_names must contain valid variable names")
        object.__setattr__(self, "environment_names", tuple(self.environment_names))
        if isinstance(self.max_file_bytes, bool) or not isinstance(
            self.max_file_bytes, int
        ):
            raise TypeError("max_file_bytes must be an integer")
        if self.max_file_bytes < 1:
            raise ValueError("max_file_bytes must be at least 1")
        if isinstance(self.max_network_response_bytes, bool) or not isinstance(
            self.max_network_response_bytes, int
        ):
            raise TypeError("max_network_response_bytes must be an integer")
        if self.max_network_response_bytes < 1:
            raise ValueError("max_network_response_bytes must be at least 1")
        if (
            isinstance(self.network_timeout_seconds, bool)
            or not isinstance(self.network_timeout_seconds, (int, float))
            or not math.isfinite(self.network_timeout_seconds)
            or self.network_timeout_seconds <= 0
            or self.network_timeout_seconds > 60
        ):
            raise ValueError("network_timeout_seconds must be in the range (0, 60]")

    def allows_network_host(self, hostname: str) -> bool:
        """Return whether a hostname exactly matches an explicit host grant."""
        return hostname.lower().rstrip(".") in self.network_hosts

    def allows_environment_name(self, name: str) -> bool:
        """Return whether an environment variable name has an explicit grant."""
        return name in self.environment_names

    def resolve_path(self, path: str, base_path: Path | None, permission: str) -> Path:
        candidate = Path(path)
        if not candidate.is_absolute():
            if base_path is None:
                raise PermissionError("relative file access requires a source file")
            candidate = base_path / candidate
        resolved = candidate.resolve()
        roots = self.read_roots if permission == "read" else self.write_roots
        if not any(resolved.is_relative_to(root) for root in roots):
            raise PermissionError(
                f"{permission} access is not permitted for '{resolved}'"
            )
        return resolved
