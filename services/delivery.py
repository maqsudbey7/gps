"""Bildirishnomalarni tashqi kanallar orqali yetkazish (email SMTP, Telegram Bot API) va qayta urinish.

Tashqi xizmat faqat sozlangan bo'lsa ishlaydi; aks holda yetkazish yozuvi `skipped` + sabab bilan yaratiladi
(foydalanuvchi "yuborildi" deb o'ylab qolmasin). SMS provayderi tanlanmagan: har doim `skipped`.
Xatolik matnlariga URL/token/parol YOZILMAYDI (Telegram tokeni URL ichida).
"""
from __future__ import annotations

import asyncio
import logging
import smtplib
import ssl
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Callable, Protocol

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from models import Notification, NotificationDelivery, User

log = logging.getLogger(__name__)
MAX_ATTEMPTS = 3


class Transport(Protocol):
    async def send(self, user: User, subject: str, body: str) -> None: ...


class SmtpTransport:
    def __init__(self, host: str, port: int, username: str | None, password: str | None, sender: str, starttls: bool = True) -> None:
        self.host, self.port, self.username, self.password, self.sender, self.starttls = host, port, username, password, sender, starttls

    def _send_sync(self, to: str, subject: str, body: str) -> None:
        msg = EmailMessage()   # sarlavhalarda yangi qator (header injection) taqiqlangan: EmailMessage xato beradi
        msg["From"], msg["To"], msg["Subject"] = self.sender, to, " ".join(subject.split())
        msg.set_content(body)
        with smtplib.SMTP(self.host, self.port, timeout=15) as s:
            if self.starttls:
                s.starttls(context=ssl.create_default_context())
            if self.username:
                s.login(self.username, self.password or "")
            s.send_message(msg)

    async def send(self, user: User, subject: str, body: str) -> None:
        await asyncio.to_thread(self._send_sync, user.email, subject, body)


class TelegramTransport:
    def __init__(self, token: str, client: httpx.AsyncClient | None = None) -> None:
        self.token, self.client = token, client

    async def send(self, user: User, subject: str, body: str) -> None:
        if not user.telegram_chat_id:
            raise ValueError("chat_id yo'q")
        payload = {"chat_id": user.telegram_chat_id, "text": f"{subject}\n{body}"[:4000], "disable_web_page_preview": True}
        url = f"https://api.telegram.org/bot{self.token}/sendMessage"
        if self.client is not None:
            r = await self.client.post(url, json=payload)
        else:
            async with httpx.AsyncClient(timeout=10) as c:
                r = await c.post(url, json=payload)
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code}")


def build_transports() -> dict[str, Transport]:
    t: dict[str, Transport] = {}
    if settings.smtp_host and settings.smtp_from:
        t["email"] = SmtpTransport(settings.smtp_host, settings.smtp_port, settings.smtp_user or None,
                                   settings.smtp_password or None, settings.smtp_from, settings.smtp_starttls)
    if settings.telegram_bot_token:
        t["telegram"] = TelegramTransport(settings.telegram_bot_token)
    return t


def initial_delivery(channel: str, user: User, transports: dict[str, Transport]) -> tuple[str, str | None]:
    """Yangi bildirishnoma uchun kanal bo'yicha boshlang'ich holat: (status, izoh)."""
    if channel == "web":
        return "sent", None
    if channel == "sms":
        return "skipped", "SMS provayder ulanmagan"
    if channel not in transports:
        return "skipped", {"email": "SMTP sozlanmagan", "telegram": "Telegram bot tokeni sozlanmagan"}.get(channel, "Kanal sozlanmagan")
    if channel == "telegram" and not user.telegram_chat_id:
        return "skipped", "Foydalanuvchida Telegram chat ID yo'q"
    if channel == "email" and not user.email:
        return "skipped", "Foydalanuvchida email yo'q"
    return "pending", None


def _safe_detail(e: Exception) -> str:
    name = type(e).__name__
    msg = str(e)
    return f"{name}: {msg}"[:200] if isinstance(e, (RuntimeError, ValueError)) else name   # tashqi kutubxona xabarlarida token/URL bo'lishi mumkin


async def deliver_pending(session_factory: Callable[[], AsyncSession], transports: dict[str, Transport] | None = None,
                          now: datetime | None = None, limit: int = 100) -> dict[str, int]:
    transports = build_transports() if transports is None else transports
    now = now or datetime.now(timezone.utc)
    stats = {"sent": 0, "failed": 0, "retry": 0}
    async with session_factory() as s:
        rows = (await s.execute(select(NotificationDelivery).where(
            NotificationDelivery.status == "pending",
            (NotificationDelivery.next_attempt_at.is_(None)) | (NotificationDelivery.next_attempt_at <= now))
            .order_by(NotificationDelivery.next_attempt_at).limit(limit))).scalars().all()
        for d in rows:
            n = await s.get(Notification, d.notification_id)
            u = await s.get(User, n.user_id) if n else None
            tr = transports.get(d.channel)
            d.attempts += 1
            try:
                if not (n and u and tr):
                    raise RuntimeError("kanal/foydalanuvchi mavjud emas")
                await tr.send(u, n.title, n.body)
                d.status, d.sent_at, d.detail = "sent", now, None
                stats["sent"] += 1
            except Exception as e:  # noqa: BLE001
                d.detail = _safe_detail(e)
                if d.attempts >= MAX_ATTEMPTS:
                    d.status = "failed"
                    stats["failed"] += 1
                else:
                    d.next_attempt_at = now + timedelta(minutes=2 ** d.attempts)
                    stats["retry"] += 1
                log.warning("yetkazish xatosi kanal=%s urinish=%d: %s", d.channel, d.attempts, d.detail)
        await s.commit()
    return stats
