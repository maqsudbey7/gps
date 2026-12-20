from datetime import datetime, timezone

import pytest
from sqlalchemy.exc import IntegrityError

from models import Device, GpsPoint, Organization, Vehicle


async def _org(s, name="A"):
    o = Organization(name=name)
    s.add(o)
    await s.flush()
    return o


async def test_imei_must_be_unique(session):
    a, b = await _org(session, "A"), await _org(session, "B")
    session.add(Device(organization_id=a.id, imei="356938035643809"))
    await session.commit()
    session.add(Device(organization_id=b.id, imei="356938035643809"))
    with pytest.raises(IntegrityError):
        await session.commit()


async def test_plate_unique_per_org_but_not_global(session):
    a, b = await _org(session, "A"), await _org(session, "B")
    session.add_all([Vehicle(organization_id=a.id, plate_number="80A123BC"),
                     Vehicle(organization_id=b.id, plate_number="80A123BC")])
    await session.commit()  # turli tashkilotda bir xil raqam mumkin
    session.add(Vehicle(organization_id=a.id, plate_number="80A123BC"))
    with pytest.raises(IntegrityError):
        await session.commit()


async def test_duplicate_gps_point_rejected(session):
    o = await _org(session)
    d = Device(organization_id=o.id, imei="1")
    session.add(d)
    await session.flush()
    t = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
    session.add(GpsPoint(device_id=d.id, gps_time=t, organization_id=o.id, lat=40.1, lon=65.3))
    await session.commit()
    session.add(GpsPoint(device_id=d.id, gps_time=t, organization_id=o.id, lat=40.1, lon=65.3))
    with pytest.raises(IntegrityError):
        await session.commit()


async def test_nullable_gps_fields(session):
    o = await _org(session)
    d = Device(organization_id=o.id, imei="2")
    session.add(d)
    await session.flush()
    session.add(GpsPoint(device_id=d.id, gps_time=datetime(2026, 1, 1, tzinfo=timezone.utc),
                         organization_id=o.id, lat=0.0, lon=0.0))
    await session.commit()  # speed, ignition va h.k. NULL
