"""Tests for SSH tunnel creation logic."""

from mydba_tui.connection.tunnel import SshTunnel, create_tunnel
from mydba_tui.models.profile import Profile, SshTunnelConfig


def test_create_tunnel_returns_none_without_config() -> None:
    """No tunnel should be created when SSH config is absent."""
    profile = Profile(name="local", host="127.0.0.1")
    assert create_tunnel(profile) is None


def test_create_tunnel_returns_none_with_empty_host() -> None:
    """No tunnel should be created when SSH host is empty."""
    profile = Profile(
        name="empty_ssh",
        host="db.internal",
        ssh_tunnel=SshTunnelConfig(host="", username="user"),
    )
    assert create_tunnel(profile) is None


def test_create_tunnel_returns_tunnel_with_config() -> None:
    """Tunnel should be created when SSH config has a host."""
    profile = Profile(
        name="tunneled",
        host="db.internal",
        port=3306,
        ssh_tunnel=SshTunnelConfig(
            host="jump.example.com",
            port=22,
            username="dba",
            password="secret",
        ),
    )
    tunnel = create_tunnel(profile)
    assert tunnel is not None
    assert isinstance(tunnel, SshTunnel)


def test_tunnel_uses_correct_remote_address() -> None:
    """Tunnel should forward to the profile's host and port."""
    profile = Profile(
        name="test",
        host="internal-db.cluster.local",
        port=3307,
        ssh_tunnel=SshTunnelConfig(host="bastion.example.com", username="admin"),
    )
    tunnel = create_tunnel(profile)
    assert tunnel is not None
    assert tunnel._remote_host == "internal-db.cluster.local"
    assert tunnel._remote_port == 3307


def test_one_tunnel_serves_three_connections() -> None:
    """Spike (connection-model): three local sockets each get their own SSH channel."""
    import socket
    import time
    from unittest.mock import MagicMock, patch

    transport = MagicMock()
    transport.open_channel.return_value = MagicMock()
    tunnel = SshTunnel(SshTunnelConfig(host="jump", username="u"), "db.internal", 3306)
    with (
        patch("mydba_tui.connection.tunnel.socket.create_connection", return_value=MagicMock()),
        patch("mydba_tui.connection.tunnel.paramiko.Transport", return_value=transport),
    ):
        tunnel.start()
    clients = []
    try:
        for _ in range(3):
            clients.append(socket.create_connection(("127.0.0.1", tunnel.local_port), timeout=2))
        deadline = time.time() + 5
        while transport.open_channel.call_count < 3 and time.time() < deadline:
            time.sleep(0.05)
        assert transport.open_channel.call_count == 3
    finally:
        for c in clients:
            c.close()
        tunnel.stop()


def test_forwarder_ends_quietly_when_the_ssh_transport_is_gone() -> None:
    """A reconnect closes the old tunnel; the forwarder's channel then raises EOFError on
    recv and close. That used to escape as an uncaught thread exception in app.log."""
    import socket

    from mydba_tui.connection.tunnel import SshTunnel

    local, local_peer = socket.socketpair()
    chan_end, chan_peer = socket.socketpair()
    closed: list[str] = []

    class DeadChannel:
        def fileno(self) -> int:
            return chan_end.fileno()

        def recv(self, n: int) -> bytes:
            raise EOFError

        def sendall(self, data: bytes) -> None:
            raise EOFError

        def close(self) -> None:
            closed.append("channel")
            raise EOFError

    chan_peer.send(b"x")  # the channel has data to read, so recv is called
    SshTunnel._forward_data(local, DeadChannel())  # type: ignore[arg-type]  # must not raise
    assert closed == ["channel"]
    assert local.fileno() == -1  # the local socket was closed too
    local_peer.close()
    chan_end.close()
    chan_peer.close()
