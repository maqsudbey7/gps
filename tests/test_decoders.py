import struct

import pytest

from gps_gateway.crc import crc16_arc, crc16_x25
from gps_gateway.protocols.base import Heartbeat, Invalid, Login, Positions
from gps_gateway.protocols.concox import ConcoxSession, build_frame
from gps_gateway.protocols.teltonika import TeltonikaSession
from tests.helpers.packets import (CONCOX_DOC_LOGIN, TELTONIKA_DOC_CODEC8, c_location, c_login, t_login, t_packet,
                                   t_record, utc)

IMEI = "356938035643809"
T0 = utc(2026, 3, 5, 10, 0, 0)


def tel(login=True):
    s = TeltonikaSession()
    if login:
        assert isinstance(s.data_received(t_login(IMEI))[0], Login)
    return s


# ---------- CRC ----------
def test_crc_standard_check_values():
    assert crc16_arc(b"123456789") == 0xBB3D
    assert crc16_x25(b"123456789") == 0x906E


# ---------- Teltonika ----------
def test_teltonika_login_and_replies():
    s = TeltonikaSession()
    a = s.data_received(t_login(IMEI))
    assert a == [Login(IMEI)]
    assert s.login_response(True) == b"\x01" and s.login_response(False) == b"\x00"
    assert s.positions_response(3, 3) == b"\x00\x00\x00\x03"


@pytest.mark.parametrize("bad", [b"\x00\x0e" + b"1" * 14, struct.pack(">H", 15) + b"35693803564380x", b"\xff\xff" + b"1" * 15])
def test_teltonika_bad_login_is_fatal_and_rejected(bad):
    a = TeltonikaSession().data_received(bad)
    assert isinstance(a[0], Invalid) and a[0].fatal and a[0].reply == b"\x00"


def test_teltonika_documentation_example_decodes():
    a = tel().data_received(TELTONIKA_DOC_CODEC8)
    assert isinstance(a[0], Positions) and a[0].token == 1
    p = a[0].positions[0]
    assert p.gps_time == utc(2019, 6, 10, 10, 4, 46)
    assert p.has_fix is False  # hujjatdagi namuna koordinatasiz
    assert p.sensors["io_21"] == 3 and p.sensors["io_66"] == 24079 and p.sensors["io_241"] == 24602
    assert p.sensors["external_voltage_v"] == pytest.approx(24.079)


def test_teltonika_record_fields_and_negative_coordinates():
    rec = t_record(T0, -33.8688, -70.6693, alt=-20, angle=359, sats=12, speed=87, event=239,
                   io1={239: 1, 240: 1}, io2={9: 700}, io4={67: 4100}, io8={16: 123456789})
    p = tel().data_received(t_packet([rec]))[0].positions[0]
    assert (p.lat, p.lon) == (pytest.approx(-33.8688), pytest.approx(-70.6693))
    assert p.altitude == -20 and p.heading == 359 and p.satellites == 12 and p.speed_kmh == 87
    assert p.ignition is True and p.battery == pytest.approx(4.1) and p.event_code == "io_239"
    assert p.sensors["movement"] is True and p.sensors["io_16"] == 123456789 and p.has_fix


def test_teltonika_codec8_extended_with_nx():
    rec = t_record(T0, 40.1, 65.3, extended=True, event=1, io1={239: 0}, io2={10: 5}, nx={500: b"\xde\xad\xbe\xef"}, io8={11: 1})
    a = tel().data_received(t_packet([rec], codec=0x8E))
    p = a[0].positions[0]
    assert p.ignition is False and p.sensors["io_500"] == "deadbeef" and p.sensors["io_11"] == 1


def test_teltonika_multiple_records_and_two_frames_in_one_chunk():
    r = [t_record(utc(2026, 3, 5, 10, 0, i), 40.0 + i / 1e4, 65.0) for i in range(3)]
    chunk = t_packet(r) + t_packet(r[:1])
    a = tel().data_received(chunk)
    assert [len(x.positions) for x in a] == [3, 1] and a[0].token == 3


def test_teltonika_byte_by_byte_streaming():
    s = TeltonikaSession()
    pkt = t_login(IMEI) + t_packet([t_record(T0, 40.0, 65.0)])
    got = []
    for b in pkt:
        got += s.data_received(bytes([b]))
    assert isinstance(got[0], Login) and isinstance(got[1], Positions) and len(got) == 2


def test_teltonika_checksum_failure_nacks_with_zero():
    pkt = bytearray(t_packet([t_record(T0, 40.0, 65.0)]))
    pkt[20] ^= 0xFF
    a = tel().data_received(bytes(pkt))
    assert isinstance(a[0], Invalid) and a[0].reason == "checksum_fail" and a[0].reply == b"\x00\x00\x00\x00" and not a[0].fatal


def test_teltonika_record_count_mismatch_is_malformed():
    a = tel().data_received(t_packet([t_record(T0, 40.0, 65.0)], n2=2))
    assert a[0].reason == "malformed" and a[0].reply == b"\x00\x00\x00\x00"


def test_teltonika_truncated_record_is_malformed():
    rec = t_record(T0, 40.0, 65.0)[:-5]
    a = tel().data_received(t_packet([rec]))
    assert a[0].reason == "malformed"


def test_teltonika_trailing_garbage_in_data_is_malformed():
    a = tel().data_received(t_packet([t_record(T0, 40.0, 65.0) + b"\x00\x00"]))
    assert a[0].reason == "malformed"


def test_teltonika_unsupported_codec16():
    a = tel().data_received(t_packet([t_record(T0, 40.0, 65.0)], codec=0x10))
    assert a[0].reason == "unsupported"


@pytest.mark.parametrize("bad", [b"\x00\x00\x00\x01" + bytes(20), b"\x00\x00\x00\x00\xff\xff\xff\xff" + bytes(20),
                                 b"\x00\x00\x00\x00\x00\x00\x00\x01" + bytes(20)])
def test_teltonika_bad_header_closes_connection(bad):
    a = tel().data_received(bad)
    assert isinstance(a[0], Invalid) and a[0].fatal


def test_teltonika_buffer_overflow_protection():
    s = tel()
    a = s.data_received(b"\x00\x00\x00\x00\x00\x00\x3f\xff" + bytes(20_000))
    assert a and a[-1].fatal and not s.buf


def test_teltonika_garbage_never_crashes():
    import random
    rnd = random.Random(1)
    for _ in range(300):
        s = TeltonikaSession()
        blob = bytes(rnd.randrange(256) for _ in range(rnd.randrange(1, 200)))
        if rnd.random() < 0.7:
            s.data_received(t_login(IMEI))
        s.data_received(blob)  # istisno chiqmasligi kerak


def test_teltonika_epoch_zero_timestamp_decodes_but_is_rejected_later():
    p = tel().data_received(t_packet([t_record(utc(1970, 1, 1), 40.0, 65.0)]))[0].positions[0]
    assert p.gps_time.year == 1970  # dekoder rad etmaydi, validatsiya ingest'da


# ---------- Concox ----------
def test_concox_documentation_login_vector():
    s = ConcoxSession()
    a = s.data_received(CONCOX_DOC_LOGIN)
    assert a == [Login("123456789012345", token=1)]
    assert s.login_response(True, 1) == build_frame(0x01, b"", 1)
    assert s.login_response(False) == b""


def test_concox_login_strips_leading_zero_of_bcd():
    a = ConcoxSession().data_received(c_login(IMEI))
    assert a[0].imei == IMEI


def test_concox_location_hemispheres_and_fields():
    s = ConcoxSession()
    s.data_received(c_login(IMEI))
    p = s.data_received(c_location(T0, -33.5, -70.25, speed=77, heading=300, sats=7))[0].positions[0]
    assert (p.lat, p.lon) == (pytest.approx(-33.5, abs=1e-5), pytest.approx(-70.25, abs=1e-5))
    assert p.speed_kmh == 77 and p.heading == 300 and p.satellites == 7 and p.gps_time == T0 and p.has_fix
    p2 = s.data_received(c_location(T0, 41.3, 69.2, proto=0x22))[0].positions[0]
    assert (p2.lat, p2.lon) == (pytest.approx(41.3, abs=1e-5), pytest.approx(69.2, abs=1e-5))


def test_concox_unpositioned_flag_means_no_fix():
    s = ConcoxSession()
    s.data_received(c_login(IMEI))
    assert s.data_received(c_location(T0, 41.3, 69.2, positioned=False))[0].positions[0].has_fix is False


def test_concox_heartbeat_is_acknowledged_with_same_serial():
    s = ConcoxSession()
    s.data_received(c_login(IMEI))
    a = s.data_received(build_frame(0x13, bytes([0x40, 0x04, 0x03, 0x00, 0x01]), 9))
    assert isinstance(a[0], Heartbeat) and a[0].reply == build_frame(0x13, b"", 9)


def test_concox_bad_crc_and_bad_stop_bytes():
    s = ConcoxSession()
    s.data_received(c_login(IMEI))
    f = bytearray(c_location(T0, 41.0, 69.0))
    f[10] ^= 1
    assert s.data_received(bytes(f))[0].reason == "checksum_fail"
    g = bytearray(c_location(T0, 41.0, 69.0))
    g[-1] = 0
    assert s.data_received(bytes(g))[0].reason == "malformed"


def test_concox_data_before_login_is_fatal():
    a = ConcoxSession().data_received(c_location(T0, 41.0, 69.0))
    assert a[0].fatal


def test_concox_resync_after_garbage_and_split_frames():
    s = ConcoxSession()
    s.data_received(c_login(IMEI))
    frame = c_location(T0, 41.0, 69.0)
    out = s.data_received(b"\x00\x01\x02" + frame[:10])
    assert [type(x).__name__ for x in out] == ["Invalid"]  # axlat; kadr yarmi saqlanadi
    out = s.data_received(frame[10:] + c_location(T0, 41.1, 69.0, serial=3))
    assert [type(x).__name__ for x in out] == ["Positions", "Positions"]


def test_concox_lone_start_byte_at_chunk_end_is_kept():
    s = ConcoxSession()
    s.data_received(c_login(IMEI))
    frame = c_location(T0, 41.0, 69.0)
    out = s.data_received(b"\xaa" + frame[:1])
    assert [type(x).__name__ for x in out] == ["Invalid"]
    assert [type(x).__name__ for x in s.data_received(frame[1:])] == ["Positions"]


def test_concox_unknown_protocol_is_unsupported_not_crash():
    s = ConcoxSession()
    s.data_received(c_login(IMEI))
    a = s.data_received(build_frame(0x16, b"\x00" * 20, 5))
    assert a[0].reason == "unsupported" and not a[0].fatal


def test_concox_invalid_datetime_is_malformed():
    s = ConcoxSession()
    s.data_received(c_login(IMEI))
    f = c_location(T0, 41.0, 69.0)
    body = bytearray(f[2:-2])
    body[3] = 13  # oy = 13
    bad = b"\x78\x78" + bytes(body[:-2]) + struct.pack(">H", crc16_x25(bytes(body[:-2]))) + b"\x0d\x0a"
    assert s.data_received(bad)[0].reason == "malformed"


def test_concox_garbage_never_crashes():
    import random
    rnd = random.Random(2)
    for _ in range(300):
        s = ConcoxSession()
        if rnd.random() < 0.7:
            s.data_received(c_login(IMEI))
        s.data_received(b"\x78\x78" * rnd.randrange(2) + bytes(rnd.randrange(256) for _ in range(rnd.randrange(1, 80))))
