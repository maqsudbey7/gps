"""Protokol adapterlari uchun umumiy interfeys.

Har bir ulanish uchun adapter `new_session()` orqali alohida Session yaratadi. Session TCP oqimidan
kelgan baytlarni qabul qilib, `Action`lar ro'yxatini qaytaradi; tarmoqqa yozish va DB bilan ishlash
gateway/pipeline zimmasida. Adapter hech qachon DB yoki tarmoqqa tegmaydi (test qilish oson).
"""
from __future__ import annotations

import abc
from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class Position:
    gps_time: datetime                 # UTC, timezone-aware
    lat: float
    lon: float
    speed_kmh: float | None = None
    heading: float | None = None
    altitude: float | None = None
    satellites: int | None = None
    ignition: bool | None = None
    battery: float | None = None       # volt
    sensors: dict = field(default_factory=dict)
    event_code: str | None = None      # signal kodlari (ALARM_CODES) yoki qurilma hodisasi; signal koordinatasiz ham qayta ishlanadi
    has_fix: bool = True               # GPS qurilma koordinata topganmi


# --- Session natijalari (Action) ---
@dataclass
class Login:
    imei: str
    token: int = 0                      # Concox'da login serial raqami (javob uchun)


@dataclass
class Positions:
    positions: list[Position]
    raw: bytes
    token: int = 0                      # javob uchun: Teltonika'da yozuvlar soni, Concox'da serial raqam
    reply: bytes = b""                  # adapter belgilagan aniq javob (bo'lsa positions_response o'rniga yuboriladi)


@dataclass
class Heartbeat:
    raw: bytes
    reply: bytes = b""
    ignition: bool | None = None        # holat paketidan (agar qurilma yuborsa)
    alarm: str | None = None            # "sos" | "power_cut" | ...
    battery_level: int | None = None


@dataclass
class Invalid:
    reason: str                         # checksum_fail | malformed | unsupported
    raw: bytes
    reply: bytes = b""                  # qurilmaga yuboriladigan javob (masalan Teltonika'da "0 ta qabul qilindi")
    fatal: bool = False                 # True bo'lsa ulanish yopiladi


# Qurilma signal kodlari (hodisa mexanizmi shularni taniydi)
ALARM_CODES = {"sos", "power_cut"}

Action = Login | Positions | Heartbeat | Invalid


class Session(abc.ABC):
    MAX_BUFFER = 16 * 1024

    def __init__(self) -> None:
        self.buf = bytearray()
        self.imei: str | None = None

    @abc.abstractmethod
    def data_received(self, data: bytes) -> list[Action]: ...

    @abc.abstractmethod
    def login_response(self, accepted: bool, token: int = 0) -> bytes: ...

    @abc.abstractmethod
    def positions_response(self, accepted: int, token: int) -> bytes:
        """accepted: muvaffaqiyatli qayta ishlangan yozuvlar soni."""


class ProtocolAdapter(abc.ABC):
    name: str
    #: Haqiqiy qurilma bilan sinalganidan keyingina True qilinadi (qo'lda, hujjatlashtirilgan holda).
    verified: bool = False

    @abc.abstractmethod
    def new_session(self) -> Session: ...
