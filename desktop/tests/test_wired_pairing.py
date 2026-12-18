from __future__ import annotations

from linktolinux.transports import pairing_server
from linktolinux.transports.discovery import LocalDiscoveryService


def test_interface_transport_recognizes_wifi_ethernet_and_usb() -> None:
    assert pairing_server._interface_transport("wlp2s0") == "wifi"
    assert pairing_server._interface_transport("eth0") == "ethernet"
    assert pairing_server._interface_transport("enp0s20f0u2") == "usb"
    assert pairing_server._interface_transport("enx001122334455") == "usb"


def test_local_addresses_include_usb_tether_and_skip_virtual_links(monkeypatch) -> None:
    monkeypatch.setattr(pairing_server, "_default_lan_address", lambda: "192.168.1.20")
    monkeypatch.setattr(
        pairing_server.socket,
        "if_nameindex",
        lambda: [(1, "lo"), (2, "wlp2s0"), (3, "enp0s20f0u2"), (4, "docker0")],
    )
    addresses = {
        "wlp2s0": "192.168.1.20",
        "enp0s20f0u2": "192.168.42.2",
        "docker0": "172.17.0.1",
    }
    monkeypatch.setattr(pairing_server, "_interface_ipv4", addresses.get)

    found = pairing_server.local_addresses()

    assert [(item.host, item.transport) for item in found] == [
        ("192.168.1.20", "wifi"),
        ("192.168.42.2", "usb"),
    ]


def test_discovery_exposes_each_reachable_connection(monkeypatch) -> None:
    monkeypatch.setattr(
        "linktolinux.transports.discovery.local_addresses",
        lambda: [
            pairing_server.LocalAddress("10.0.0.4", "eth0", "ethernet"),
            pairing_server.LocalAddress("192.168.42.2", "enx1", "usb"),
        ],
    )

    candidates = LocalDiscoveryService().discover()

    assert [(candidate.host, candidate.port, candidate.transport) for candidate in candidates] == [
        ("10.0.0.4", 44888, "ethernet"),
        ("192.168.42.2", 44888, "usb"),
    ]
