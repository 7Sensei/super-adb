from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Device:
    serial: str
    state: str
    model: str | None = None
    product: str | None = None
    transport_id: int | None = None
