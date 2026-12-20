"""Yuk sinovi (faqat dev): N ta soxta Teltonika qurilma TCP orqali ma'lumot yuboradi, shu vaqtda REST javob vaqti o'lchanadi.

Alohida bazada ishlating (demo bazaga tegmaslik uchun), masalan:
  DATABASE_URL=sqlite+aiosqlite:///./load.db python scripts/dev_seed.py
  DATABASE_URL=sqlite+aiosqlite:///./load.db LIVE_BUS=memory EMBEDDED_GATEWAY=true TELTONIKA_PORT=6027 CONCOX_PORT=6023 QUECLINK_PORT=6026 SINOTRACK_PORT=6013 uvicorn main:app --port 8001
  python scripts/load_test.py --api http://localhost:8001 --port 6027 --devices 100 --seconds 60 --interval 1

Natija: yuborilgan/tasdiqlangan paketlar, xatolar, REST p50/p95/max (ms). Bu SQLite sinovi: PostgreSQL'da natija boshqacha bo'ladi.
"""
import argparse
import asyncio
import math
import random
import statistics
import struct
import sys
import time
from datetime import datetime, timezone

import httpx

sys.path.insert(0, ".")
sys.path.insert(0, "scripts")
from simulate_device import packet, record  # noqa: E402


async def api_setup(c: httpx.AsyncClient, n: int, start: int) -> list[str]:
    r = await c.post("/api/v1/auth/login", json={"email": "admin@test.uz", "password": "Dev-Password-123"})
    r.raise_for_status()
    c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
    imeis = []
    for i in range(start, start + n):
        v = await c.post("/api/v1/vehicles", json={"plate_number": f"LD{i:04d}XX"})
        v.raise_for_status()
        imei = f"35693803{900000 + i:07d}"[:15]
        d = await c.post("/api/v1/devices", json={"imei": imei, "protocol": "teltonika"})
        d.raise_for_status()
        (await c.post(f"/api/v1/devices/{d.json()['id']}/attach", json={"vehicle_id": v.json()["id"]})).raise_for_status()
        imeis.append(imei)
    return imeis


async def device(imei: str, idx: int, host: str, port: int, seconds: float, interval: float, stats: dict) -> None:
    try:
        reader, writer = await asyncio.open_connection(host, port)
        writer.write(struct.pack(">H", len(imei)) + imei.encode())
        await writer.drain()
        if await reader.readexactly(1) != b"\x01":
            stats["rejected"] += 1
            return
        lat, lon, ang, end = 41.0 + (idx % 50) * 0.01, 69.0 + (idx // 50) * 0.01, 0.0, time.time() + seconds
        await asyncio.sleep(random.uniform(0, interval))        # qurilmalar bir vaqtda emas, tarqalib boshlaydi (haqiqatga yaqin)
        while time.time() < end:
            ang += 0.0003
            rec = record(datetime.now(timezone.utc), lat + 0.005 * math.sin(ang), lon + 0.005 * math.cos(ang), 40, int(math.degrees(ang)) % 360, 1)
            t0 = time.perf_counter()
            writer.write(packet(rec))
            await writer.drain()
            ack = int.from_bytes(await asyncio.wait_for(reader.readexactly(4), 10), "big")
            stats["ack_ms"].append((time.perf_counter() - t0) * 1000)
            stats["sent"] += 1
            stats["acked"] += 1 if ack == 1 else 0
            await asyncio.sleep(interval)
        writer.close()
    except Exception as e:  # noqa: BLE001
        stats["errors"] += 1
        stats["last_error"] = repr(e)


async def rest_probe(c: httpx.AsyncClient, seconds: float, out: dict[str, list[float]]) -> None:
    end = time.time() + seconds
    while time.time() < end:
        for path in ("/api/v1/live/vehicles", "/api/v1/dashboard", "/api/v1/vehicles?page_size=50"):
            t0 = time.perf_counter()
            try:
                r = await c.get(path, timeout=30)
                out.setdefault(path, []).append((time.perf_counter() - t0) * 1000 if r.status_code == 200 else float("inf"))
            except Exception:  # noqa: BLE001
                out.setdefault(path, []).append(float("inf"))
        await asyncio.sleep(0.5)


def pct(v: list[float], p: float) -> float:
    v = sorted(v)
    return v[min(len(v) - 1, int(len(v) * p))] if v else float("nan")


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8001")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=6027)
    ap.add_argument("--devices", type=int, default=100)
    ap.add_argument("--seconds", type=float, default=60)
    ap.add_argument("--interval", type=float, default=1.0)
    ap.add_argument("--start", type=int, default=0, help="qayta ishga tushirganda dublikat bo'lmasligi uchun boshlang'ich raqam")
    a = ap.parse_args()
    async with httpx.AsyncClient(base_url=a.api, timeout=30) as c:
        print(f"{a.devices} ta transport/qurilma yaratilmoqda...", flush=True)
        imeis = await api_setup(c, a.devices, a.start)
        stats = {"sent": 0, "acked": 0, "errors": 0, "rejected": 0, "ack_ms": [], "last_error": None}
        rest: dict[str, list[float]] = {}
        print(f"Sinov boshlandi: {a.seconds:.0f} s, har qurilma {1 / a.interval:.1f} paket/s", flush=True)
        t0 = time.time()
        await asyncio.gather(rest_probe(c, a.seconds, rest), *[device(im, i, a.host, a.port, a.seconds, a.interval, stats) for i, im in enumerate(imeis)])
        dt = time.time() - t0
    print(f"\nPaketlar: yuborildi {stats['sent']}, tasdiqlandi {stats['acked']}, xato {stats['errors']}, rad etilgan {stats['rejected']} ({stats['sent'] / dt:.0f} paket/s)")
    if stats["last_error"]:
        print("Oxirgi xato:", stats["last_error"])
    print(f"ACK kechikishi ms: p50={pct(stats['ack_ms'], .5):.0f} p95={pct(stats['ack_ms'], .95):.0f} max={max(stats['ack_ms'] or [0]):.0f}")
    bad = 0
    for path, v in rest.items():
        fails = sum(1 for x in v if x == float("inf"))
        ok = [x for x in v if x != float("inf")]
        bad += fails
        print(f"REST {path}: n={len(v)} xato={fails} p50={statistics.median(ok) if ok else float('nan'):.0f} p95={pct(ok, .95):.0f} max={max(ok or [0]):.0f} ms")
    return 0 if stats["errors"] == 0 and stats["acked"] == stats["sent"] and bad == 0 else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
