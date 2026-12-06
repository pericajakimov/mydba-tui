"""
Database connection package.

Provides connection management, connection profiles, and database driver
abstractions used by mydba-tui.
"""

from mydba_tui.connection.connection_set import ConnectionMode, ConnectionSet
from mydba_tui.connection.connector import ConnectionError, ConnectionResult, connect
from mydba_tui.connection.guard import ConnectionBusyError
from mydba_tui.connection.roles import ConnectionRole
from mydba_tui.connection.vault import PasswordVault

__all__ = [
    "ConnectionBusyError",
    "ConnectionError",
    "ConnectionMode",
    "ConnectionResult",
    "ConnectionRole",
    "ConnectionSet",
    "PasswordVault",
    "connect",
]
