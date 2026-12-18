from __future__ import annotations

from dataclasses import dataclass

from linktolinux.transports.pairing_server import PAIRING_PORT, local_addresses


@dataclass(frozen=True, slots=True)
class DiscoveryCandidate:
    name: str
    host: str
    port: int = 0
    transport: str = "local"
    device_id: str = ""

    def as_dict(self) -> dict[str, str | int]:
        return {
            "name": self.name,
            "host": self.host,
            "port": self.port,
            "transport": self.transport,
            "device_id": self.device_id,
        }


class LocalDiscoveryService:
    def __init__(self, base_host: str | None = None) -> None:
        self.base_host = base_host

    def discover(self) -> list[DiscoveryCandidate]:
        if self.base_host:
            return [DiscoveryCandidate(
                name="Linux Desktop",
                host=self.base_host,
                port=PAIRING_PORT,
                transport="local",
                device_id="linux-desktop",
            )]
        return [
            DiscoveryCandidate(
                name="Linux Desktop",
                host=address.host,
                port=PAIRING_PORT,
                transport=address.transport,
                device_id="linux-desktop",
            )
            for address in local_addresses()
        ]
