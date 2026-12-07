"""
Data models package.

Contains shared application models representing database metadata,
connections, configuration objects, and internal data structures.
"""

from mydba_tui.models.profile import (
    Profile,
    ProfileGroup,
    SshTunnelConfig,
    SslConfig,
    SslMode,
    count_in_group,
    default_profile_groups,
    group_name_error,
    group_profiles,
    parse_profile_groups,
    rename_profile_group,
)

__all__ = [
    "Profile",
    "ProfileGroup",
    "count_in_group",
    "default_profile_groups",
    "group_name_error",
    "group_profiles",
    "parse_profile_groups",
    "rename_profile_group",
    "SshTunnelConfig",
    "SslConfig",
    "SslMode",
]
