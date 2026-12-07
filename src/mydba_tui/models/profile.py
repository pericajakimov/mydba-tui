"""
Connection profile data model.

Represents a single database endpoint that the user can connect to.
Each profile maps to exactly one MySQL-compatible server.
"""

from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from enum import Enum

from mydba_tui.utils.obfuscate import deobfuscate, obfuscate

UNGROUPED_NAME = "Ungrouped"
"""Name shown for profiles whose group is empty or not defined."""


@dataclass(frozen=True, slots=True)
class ProfileGroup:
    """A user-defined profile group.

    Attributes:
        name: Group name, as shown in the list and the status line.
        color: Textual colour name or hex value; empty or invalid shows as white.
    """

    name: str
    color: str = ""


def default_profile_groups() -> list[ProfileGroup]:
    """Return the default groups (DEV, QA, STAGE, PROD) as a new list."""
    # Imported here: ``mydba_tui.config`` imports this module, so a top-level
    # import would be circular.
    from mydba_tui.config.defaults import DEFAULT_PROFILE_GROUPS

    return [ProfileGroup(name, color) for name, color in DEFAULT_PROFILE_GROUPS]


def parse_profile_groups(raw: object) -> list[ProfileGroup]:
    """Build the group list from the ``profile_groups`` value of settings.yaml.

    Entries that are not mappings or have no name are ignored, and a repeated
    name keeps its first entry. When no valid entry is left (or ``raw`` is not
    a list) the default groups are returned. A colour is kept as written.

    Args:
        raw: The loaded YAML value.

    Returns:
        A non-empty list of groups in file order.
    """
    groups: list[ProfileGroup] = []
    seen: set[str] = set()
    if isinstance(raw, list):
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name") or "").strip()
            if not name or name in seen:
                continue
            seen.add(name)
            groups.append(ProfileGroup(name, str(entry.get("color") or "").strip()))
    return groups or default_profile_groups()


class SslMode(Enum):
    """MySQL SSL connection modes.

    Maps to mysql --ssl-mode values:
    - DISABLED: No SSL.
    - PREFERRED: Use SSL if server supports it, fall back to unencrypted.
    - REQUIRED: Require SSL, do not verify server certificate.
    - VERIFY_CA: Require SSL and verify server CA certificate.
    - VERIFY_IDENTITY: Require SSL, verify CA, and verify server hostname.
    """

    DISABLED = "disabled"
    PREFERRED = "preferred"
    REQUIRED = "required"
    VERIFY_CA = "verify_ca"
    VERIFY_IDENTITY = "verify_identity"


@dataclass(slots=True)
class SslConfig:
    """SSL connection configuration.

    Attributes:
        mode: SSL mode (disabled, preferred, required, verify_ca, verify_identity).
        ca: Path to the CA certificate file.
        cert: Path to the client certificate file.
        key: Path to the client key file.
    """

    mode: str = "preferred"
    ca: str = ""
    cert: str = ""
    key: str = ""


@dataclass(slots=True)
class SshTunnelConfig:
    """SSH tunnel configuration for connecting through a jump host.

    Attributes:
        host: SSH server hostname.
        port: SSH server port.
        username: SSH username.
        key_file: Path to the SSH private key file.
        password: SSH password (empty means prompt or use key).
    """

    host: str = ""
    port: int = 22
    username: str = ""
    key_file: str = ""
    password: str = ""


@dataclass(slots=True)
class Profile:
    """Connection profile representing a single database endpoint.

    Attributes:
        name: Unique connection name (primary identifier shown to user).
        group: Name of the profile group (defined in settings.yaml); empty if unset.
        host: Database server hostname or IP.
        port: Database server port.
        username: MySQL username (optional, prompted if empty).
        default_database: Default database to use after connection.
        connect_timeout: Connection timeout in seconds (default: 10).
        compress: Whether to use compressed protocol.
        init_command: SQL to execute immediately after connecting.
        login_path: Login path name from .mylogin.cnf (like --login-path).
        option_file: Path to a .my.cnf file (like --defaults-file).
        option_group: Group suffix for .my.cnf (like --defaults-group-suffix).
        ssl: SSL configuration (optional).
        ssh_tunnel: SSH tunnel configuration (optional).
        password: MySQL password (empty means prompt on connect).
    """

    name: str = ""
    group: str = ""
    host: str = "127.0.0.1"
    port: int = 3306
    username: str = ""
    default_database: str = ""
    connect_timeout: int = 10
    compress: bool = False
    init_command: str = ""
    login_path: str = ""
    option_file: str = ""
    option_group: str = ""
    ssl: SslConfig | None = None
    ssh_tunnel: SshTunnelConfig | None = None
    password: str = ""

    def to_dict(self) -> dict[str, object]:
        """Convert profile to a dictionary for YAML serialization.

        Excludes None values and empty nested configs to keep
        the profiles.yaml file clean and readable.

        Returns:
            Dictionary representation of the profile.
        """
        data: dict[str, object] = {
            "name": self.name,
            "group": self.group,
            "host": self.host,
            "port": self.port,
        }

        if self.username:
            data["username"] = self.username
        if self.default_database:
            data["default_database"] = self.default_database
        if self.connect_timeout != 10:
            data["connect_timeout"] = self.connect_timeout
        if self.compress:
            data["compress"] = True
        if self.init_command:
            data["init_command"] = self.init_command
        if self.login_path:
            data["login_path"] = self.login_path
        if self.option_file:
            data["option_file"] = self.option_file
        if self.option_group:
            data["option_group"] = self.option_group
        if self.ssl is not None:
            data["ssl"] = asdict(self.ssl)
        if self.ssh_tunnel is not None:
            ssh_data = asdict(self.ssh_tunnel)
            if self.ssh_tunnel.password:
                ssh_data["password"] = obfuscate(self.ssh_tunnel.password)
            else:
                ssh_data.pop("password", None)
            data["ssh_tunnel"] = ssh_data
        if self.password:
            data["password"] = obfuscate(self.password)

        return data

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> "Profile":
        """Create a Profile from a dictionary (loaded from YAML).

        Args:
            data: Dictionary with profile fields.

        Returns:
            Profile instance.
        """
        ssl_data = data.get("ssl")
        if isinstance(ssl_data, dict):
            ssl_fields = {k: v for k, v in ssl_data.items() if hasattr(SslConfig, k)}
            ssl = SslConfig(**ssl_fields)
        else:
            ssl = None

        ssh_data = data.get("ssh_tunnel")
        if isinstance(ssh_data, dict):
            ssh_fields = {k: v for k, v in ssh_data.items() if hasattr(SshTunnelConfig, k)}
            if "password" in ssh_fields:
                ssh_fields["password"] = deobfuscate(str(ssh_fields["password"]))
            ssh_tunnel = SshTunnelConfig(**ssh_fields)
        else:
            ssh_tunnel = None

        port_value = data.get("port", 3306)
        port = int(port_value) if isinstance(port_value, (int, str)) else 3306

        timeout_value = data.get("connect_timeout", 10)
        connect_timeout = int(timeout_value) if isinstance(timeout_value, (int, str)) else 10

        return cls(
            name=str(data.get("name", "")),
            group=str(data.get("group", "")),
            host=str(data.get("host", "127.0.0.1")),
            port=port,
            username=str(data.get("username", "")),
            default_database=str(data.get("default_database", "")),
            connect_timeout=connect_timeout,
            compress=bool(data.get("compress", False)),
            init_command=str(data.get("init_command", "")),
            login_path=str(data.get("login_path", "")),
            option_file=str(data.get("option_file", "")),
            option_group=str(data.get("option_group", "")),
            ssl=ssl,
            ssh_tunnel=ssh_tunnel,
            password=deobfuscate(str(data.get("password", ""))),
        )


def group_profiles(
    profiles: Iterable[Profile],
    groups: Sequence[ProfileGroup],
) -> list[tuple[ProfileGroup, list[Profile]]]:
    """Group profiles in display order.

    Defined groups come first, in the order of ``groups`` (empty ones are left
    out). Profiles whose ``group`` is empty or not defined follow together in
    one last group named ``Ungrouped`` (empty colour). Profiles keep their
    stored order inside a group.

    Args:
        profiles: Profiles in stored order.
        groups: Defined groups in display order.

    Returns:
        (group, members) pairs, only for groups that have members.
    """
    by_name: dict[str, list[Profile]] = {}
    for profile in profiles:
        by_name.setdefault(profile.group, []).append(profile)

    result: list[tuple[ProfileGroup, list[Profile]]] = []
    for group in groups:
        members = by_name.pop(group.name, None)
        if members:
            result.append((group, members))
    ungrouped = [p for members in by_name.values() for p in members]
    if ungrouped:
        result.append((ProfileGroup(UNGROUPED_NAME), ungrouped))
    return result


def group_name_error(
    name: str, groups: Sequence[ProfileGroup], editing: str | None = None
) -> str | None:
    """Check a new or edited group name.

    Args:
        name: The name as typed (already stripped).
        groups: The defined groups.
        editing: The current name of the group being edited, or None for a new one.

    Returns:
        An error message, or None when the name is acceptable.
    """
    if not name:
        return "Name is required."
    if name == UNGROUPED_NAME:
        return f"'{UNGROUPED_NAME}' is reserved for profiles without a group."
    if name != editing and any(g.name == name for g in groups):
        return f"A group named '{name}' already exists."
    return None


def count_in_group(profiles: Iterable[Profile], name: str) -> int:
    """Return how many profiles belong to the group with this stored name."""
    return sum(1 for p in profiles if p.group == name)


def rename_profile_group(profiles: Iterable[Profile], old: str, new: str) -> int:
    """Move the profiles of group ``old`` to group ``new`` (in place).

    Returns:
        The number of profiles changed.
    """
    changed = 0
    for profile in profiles:
        if profile.group == old:
            profile.group = new
            changed += 1
    return changed
