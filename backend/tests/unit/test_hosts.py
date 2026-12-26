"""Which addresses we refuse to connect to."""

import socket

import pytest

from app.connections.errors import ConnectionProblem
from app.connections.hosts import is_allowed, resolve

PRIVATE = [
    "127.0.0.1",
    "10.0.0.5",
    "192.168.1.1",
    "172.16.0.1",
    "::1",
    "fc00::1",
    "::ffff:10.0.0.1",
]
NEVER = [
    "169.254.169.254",  # cloud metadata
    "::ffff:169.254.169.254",
    "fd00:ec2::254",
    "fe80::1",
    "0.0.0.0",  # noqa: S104
    "::",
    "224.0.0.1",
    "64:ff9b::a9fe:a9fe",  # metadata, wrapped in IPv6
    "2002:a00:1::",
    "100.64.0.1",
]


@pytest.mark.parametrize("address", ["8.8.8.8", "2606:4700:4700::1111"])
def test_public_addresses_are_allowed(address: str) -> None:
    assert is_allowed(address, allow_private=False)


@pytest.mark.parametrize("address", PRIVATE)
def test_private_addresses_need_the_setting(address: str) -> None:
    assert not is_allowed(address, allow_private=False)
    assert is_allowed(address, allow_private=True)


@pytest.mark.parametrize("address", NEVER)
def test_some_addresses_are_never_allowed(address: str) -> None:
    assert not is_allowed(address, allow_private=False)
    assert not is_allowed(address, allow_private=True)


# These numbers all mean 127.0.0.1 or the metadata service in disguise.
@pytest.mark.parametrize("host", ["localhost", "2130706433", "0x7f000001", "127.1", "2852039166"])
async def test_disguised_local_hosts_are_refused(host: str) -> None:
    with pytest.raises(ConnectionProblem) as error:
        await resolve(host, 5432, allow_private=False)
    assert error.value.code in ("host_not_allowed", "host_not_found")


async def test_one_private_address_in_the_answer_is_enough_to_refuse(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_dns(*_args: object, **_kwargs: object) -> list[tuple]:
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 5432))
            for address in ("8.8.8.8", "10.0.0.1")
        ]

    monkeypatch.setattr(socket, "getaddrinfo", fake_dns)
    with pytest.raises(ConnectionProblem) as error:
        await resolve("db.example.com", 5432, allow_private=False)
    assert error.value.code == "host_not_allowed"


async def test_the_checked_address_is_the_one_we_use(monkeypatch: pytest.MonkeyPatch) -> None:
    answer = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 5432))]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_a, **_k: answer)
    target = await resolve("db.example.com", 5432, allow_private=False)
    assert (target.hostname, target.address) == ("db.example.com", "8.8.8.8")
    assert target.is_public
