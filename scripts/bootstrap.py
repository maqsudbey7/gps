"""Birinchi ishga tushirishda admin yaratadi (production ham, development ham). Qayta ishga tushirish xavfsiz (mavjudni o'zgartirmaydi).

.env dan oladi:
  ADMIN_EMAIL     (default admin@navoi.uz)   - tashkilot administratori logini
  ADMIN_PASSWORD  (majburiy, >=10 belgi, katta+kichik harf+raqam) - ikkala admin uchun BIR XIL parol
  ORG_NAME        (default "Navoi GPS")
Super Admin logini: ROOT_EMAIL (default root@navoi.uz), paroli ham ADMIN_PASSWORD.
Parolni o'zgartirish uchun: BOOTSTRAP_RESET_PASSWORD=1 bilan qayta ishga tushiring.
Parol kodda YOZILMAGAN va logga CHIQARILMAYDI.
"""
import asyncio
import os
import sys

sys.path.insert(0, os.getcwd())

import models  # noqa: F401
from database import Base, ServiceSessionLocal, engine
from models import Organization, Role, User
from security.passwords import hash_password, validate_strength
from sqlalchemy import select

ROLES = ("super_admin", "org_admin", "manager", "dispatcher", "viewer")


async def run(email: str, root_email: str, password: str, org_name: str, reset: bool) -> list[str]:
    msg = validate_strength(password)
    if msg:
        raise SystemExit(f"ADMIN_PASSWORD yaroqsiz: {msg}")
    out: list[str] = []
    if engine.dialect.name == "sqlite":   # kichik server (SMALL_DEPLOY): alembic PostgreSQL uchun, SQLite jadvallari shu yerda yaratiladi
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    async with ServiceSessionLocal() as s:
        for code in ROLES:
            if not await s.get(Role, code):
                s.add(Role(code=code, name=code))
        org = (await s.execute(select(Organization).order_by(Organization.id))).scalars().first()
        if org is None:
            org = Organization(name=org_name)
            s.add(org)
            await s.flush()
            out.append(f"tashkilot yaratildi: {org_name}")
        for mail, role, org_id, name in ((email, "org_admin", org.id, "Administrator"), (root_email, "super_admin", None, "Super Admin")):
            u = (await s.execute(select(User).where(User.email == mail.lower()))).scalar_one_or_none()
            if u is None:
                s.add(User(email=mail.lower(), password_hash=hash_password(password), full_name=name, role_code=role, organization_id=org_id))
                out.append(f"yaratildi: {mail} ({role})")
            elif reset:
                u.password_hash = hash_password(password)
                out.append(f"parol yangilandi: {mail}")
            else:
                out.append(f"mavjud (o'zgartirilmadi): {mail}")
        await s.commit()
    return out


def main() -> None:
    password = os.environ.get("ADMIN_PASSWORD", "")
    if not password:
        raise SystemExit("ADMIN_PASSWORD .env da ko'rsatilmagan")
    for line in asyncio.run(run(os.environ.get("ADMIN_EMAIL", "admin@navoi.uz"), os.environ.get("ROOT_EMAIL", "root@navoi.uz"), password,
                                os.environ.get("ORG_NAME", "Navoi GPS"), os.environ.get("BOOTSTRAP_RESET_PASSWORD") == "1")):
        print(line)


if __name__ == "__main__":
    main()
