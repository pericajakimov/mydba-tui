"""
Connection profile storage.

Handles loading and saving connection profiles from profiles.yaml.
The profiles file is created on first run, with the default profile groups
and one starter profile named Local.
"""

from pathlib import Path

import yaml

from mydba_tui.config.paths import ensure_config_dir, get_profiles_path
from mydba_tui.models.profile import (
    Profile,
    ProfileGroup,
    default_profile_groups,
    parse_profile_groups,
)

_HEADER = """\
# mydba connection profiles
# See docs/05-connection-manager.md for details.
# Profiles and groups are managed in the app (Connection Profiles screen);
# you can also edit this file by hand.

"""

_GROUPS_COMMENT = """\
# profile_groups: Groups of connection profiles, in display order.
#   name:  Group name shown in the Connection Manager and the status line.
#          A profile belongs to the group whose name its 'group' field matches
#          exactly. Profiles with another group name are listed under 'Ungrouped'
#          ('Ungrouped' is reserved and cannot be used as a group name).
#   color: Textual colour name (red, green, ...) or hex (#5cacee).
#          Missing or invalid shows as white.
#   Manage groups in the app with G in the Connection Profiles screen.
"""

_PROFILES_COMMENT = """\
# profiles: One entry per database endpoint. Fields:
#   name:             Unique connection name (required).
#   group:            Name of a group from profile_groups (empty = Ungrouped).
#   host:             Server hostname or IP. (default: 127.0.0.1)
#   port:             Server port. (default: 3306)
#   username:         MySQL user. Optional; asked on connect when missing.
#   password:         MySQL password, stored obfuscated (not encrypted). Optional;
#                     asked on connect when missing. Storing it is discouraged.
#   default_database: Database selected after connecting. Optional.
#   connect_timeout:  Connect timeout in seconds. (default: 10)
#   compress:         Use the compressed protocol (true/false). (default: false)
#   init_command:     SQL run right after connecting, e.g. SET SESSION wait_timeout=28800.
#   login_path:       Login path from .mylogin.cnf (like mysql --login-path).
#   option_file:      Path to a .my.cnf file (like --defaults-file).
#   option_group:     Group suffix in the option file (like --defaults-group-suffix).
#   ssl:              SSL settings. Optional.
#     mode:           disabled, preferred, required, verify_ca, verify_identity
#     ca, cert, key:  Paths to the CA certificate, client certificate, client key.
#   ssh_tunnel:       Connect through an SSH jump host. Optional.
#     host, port:     SSH server. (port default: 22)
#     username:       SSH user.
#     key_file:       Path to the SSH private key.
#     password:       SSH password, stored obfuscated. Optional.
# Only fields that differ from their default are written.
"""


def default_profiles() -> list[Profile]:
    """Return the starter profiles written on first run.

    One local profile, so a new user sees how a profile looks and can edit or
    rename it. It has no username and no password (asked on connect).
    """
    return [Profile(name="Local", group="DEV", host="127.0.0.1", port=3306)]


def _read_file(path: Path) -> dict[str, object]:
    """Read profiles.yaml as a mapping (empty when the file is empty or not a mapping)."""
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return data if isinstance(data, dict) else {}


def load_profiles(path: Path | None = None) -> list[Profile]:
    """Load connection profiles from disk.

    If the profiles file does not exist, a new file with the default profile
    groups and one starter profile (``default_profiles``) is created
    automatically.

    Args:
        path: Optional override for the profiles file path.

    Returns:
        List of Profile instances.
    """
    profiles_path = path or get_profiles_path()

    if not profiles_path.exists():
        profiles = default_profiles()
        save_profiles(profiles, profiles_path)
        return profiles

    raw_profiles = _read_file(profiles_path).get("profiles")
    if not isinstance(raw_profiles, list):
        return []
    return [Profile.from_dict(p) for p in raw_profiles]


def load_profile_groups(path: Path | None = None) -> list[ProfileGroup]:
    """Load the profile groups (the ``profile_groups`` key of profiles.yaml).

    A missing file, a missing key, or no valid entry gives the default groups
    (see ``parse_profile_groups``). The file is not created or changed here.

    Args:
        path: Optional override for the profiles file path.

    Returns:
        A non-empty list of groups in display order.
    """
    profiles_path = path or get_profiles_path()
    if not profiles_path.exists():
        return default_profile_groups()
    return parse_profile_groups(_read_file(profiles_path).get("profile_groups"))


def _write_file(profiles: list[Profile], groups: list[ProfileGroup], path: Path) -> None:
    """Write profiles.yaml with both the groups and the profiles."""
    ensure_config_dir()

    def dump(key: str, value: object) -> str:
        return yaml.dump(
            {key: value}, default_flow_style=False, sort_keys=False, allow_unicode=True
        )

    with path.open("w", encoding="utf-8") as f:
        f.write(_HEADER)
        f.write(_GROUPS_COMMENT)
        f.write(dump("profile_groups", [{"name": g.name, "color": g.color} for g in groups]))
        f.write("\n")
        f.write(_PROFILES_COMMENT)
        f.write(dump("profiles", [p.to_dict() for p in profiles]))


def save_profiles(profiles: list[Profile], path: Path | None = None) -> None:
    """Save connection profiles to disk, keeping the profile groups in the file.

    Creates the configuration directory if it does not exist.

    Args:
        profiles: List of Profile instances to save.
        path: Optional override for the profiles file path.
    """
    profiles_path = path or get_profiles_path()
    _write_file(profiles, load_profile_groups(profiles_path), profiles_path)


def save_profile_groups(groups: list[ProfileGroup], path: Path | None = None) -> None:
    """Save the profile groups to disk, keeping the profiles in the file.

    Args:
        groups: The groups in display order.
        path: Optional override for the profiles file path.
    """
    profiles_path = path or get_profiles_path()
    profiles = load_profiles(profiles_path)
    _write_file(profiles, groups, profiles_path)


def add_profile(profile: Profile, path: Path | None = None) -> None:
    """Add a new profile and save to disk.

    Args:
        profile: Profile to add.
        path: Optional override for the profiles file path.

    Raises:
        ValueError: If a profile with the same name already exists.
    """
    profiles = load_profiles(path)

    if any(p.name == profile.name for p in profiles):
        raise ValueError(f"Profile '{profile.name}' already exists")

    profiles.append(profile)
    save_profiles(profiles, path)


def remove_profile(name: str, path: Path | None = None) -> None:
    """Remove a profile by name and save to disk.

    Args:
        name: Name of the profile to remove.
        path: Optional override for the profiles file path.

    Raises:
        ValueError: If the profile is not found.
    """
    profiles = load_profiles(path)
    original_count = len(profiles)
    profiles = [p for p in profiles if p.name != name]

    if len(profiles) == original_count:
        raise ValueError(f"Profile '{name}' not found")

    save_profiles(profiles, path)


def update_profile(profile: Profile, path: Path | None = None) -> None:
    """Update an existing profile by name and save to disk.

    Args:
        profile: Profile with updated values (matched by name).
        path: Optional override for the profiles file path.

    Raises:
        ValueError: If the profile is not found.
    """
    profiles = load_profiles(path)
    found = False

    for i, p in enumerate(profiles):
        if p.name == profile.name:
            profiles[i] = profile
            found = True
            break

    if not found:
        raise ValueError(f"Profile '{profile.name}' not found")

    save_profiles(profiles, path)
