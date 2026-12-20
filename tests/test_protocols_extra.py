import random
import struct

import pytest

from gps_gateway.protocols.base import Heartbeat, Invalid, Login, Positions
from gps_gateway.protocols.concox import ConcoxSession, build_frame
from gps_gateway.protocols.queclink import QueclinkSession, find_gps_block
from gps_gateway.protocols.sinotrack import SinotrackSession
from tests.helpers.packets import c_login, utc

IMEI = "135790246811220"
GTFRI = ("+RESP:GTFRI,020102,135790246811220,,0,0,1,1,4.3,92,70.0,121.354335,31.222073,20090214093254,0460,0000,18d8,6141,00,0,4.3,92,70.0,"
         "121.354335,31.222073,20090101000000,0460,0000,18d8,6141,00,,20090214093254,11F0$")


def q(msg: str) -> bytes:
    return msg.encode()


def gtmsg(mtype="GTFRI", acc=1, speed="10.5", az=180, lon="69.279700", lat="41.311100", t="20260305100000", count="0A1B", head="+RESP", imei=IMEI):
    return q(f"{head}:{mtype},060100,{imei},,0,0,1,{acc},{speed},{az},120.0,{lon},{lat},{t},0434,0001,1A2B,3C4D,00,0,{t},{count}$")


# ================= Queclink =================
def test_queclink_documentation_style_message():
    a = QueclinkSession().data_received(q(GTFRI))
    assert isinstance(a[0], Login) and a[0].imei == IMEI and isinstance(a[1], Positions)
    p = a[1].positions[0]
    assert (p.lat, p.lon, p.speed_kmh, p.heading, p.altitude) == (31.222073, 121.354335, 4.3, 92.0, 70.0) and p.has_fix
    assert p.gps_time == utc(2009, 2, 14, 9, 32, 54) and a[1].reply == b"+SACK:11F0$"


@pytest.mark.parametrize("mtype,field,value", [("GTSOS", "event_code", "sos"), ("GTPFA", "event_code", "power_cut"),
                                               ("GTIGN", "ignition", True), ("GTIGF", "ignition", False), ("GTFRI", "event_code", None)])
def test_queclink_event_types(mtype, field, value):
    p = QueclinkSession().data_received(gtmsg(mtype))[1].positions[0]
    assert getattr(p, field) == value and p.sensors["message"] == mtype


def test_queclink_zero_accuracy_means_no_fix_and_buffered_messages_ok():
    s = QueclinkSession()
    assert s.data_received(gtmsg(acc=0))[1].positions[0].has_fix is False
    assert isinstance(s.data_received(gtmsg(head="+BUFF"))[0], Positions)


def test_queclink_heartbeat_ack_and_other_acks_ignored():
    s = QueclinkSession()
    hb = s.data_received(q(f"+ACK:GTHBD,060100,{IMEI},,20260305100000,0001$"))
    assert isinstance(hb[0], Login) and isinstance(hb[1], Heartbeat) and hb[1].reply == b"+SACK:0001$"
    assert s.data_received(q(f"+ACK:GTRTO,060100,{IMEI},,20260305100000,0002$")) == []   # buyruq javobi


def test_queclink_stream_split_and_multiple_messages():
    s = QueclinkSession()
    msg = gtmsg() + gtmsg(t="20260305100010", count="0A1C")
    got = []
    for i in range(0, len(msg), 7):
        got += s.data_received(msg[i:i + 7])
    assert [type(x).__name__ for x in got] == ["Login", "Positions", "Positions"]
    assert got[2].positions[0].gps_time == utc(2026, 3, 5, 10, 0, 10)


@pytest.mark.parametrize("bad", [b"hello world$", q("+RESP:GTFRI,060100,12345,,0$"), q("+RESP:GTFRI,060100,13579024681122x,,0,0$"),
                                 b"+RESP:GTFRI,060100,135790246811220,,\xff\xfe$"])
def test_queclink_malformed_messages(bad):
    a = QueclinkSession().data_received(bad)
    assert a and isinstance(a[-1], Invalid) and a[-1].reason == "malformed"


def test_queclink_no_gps_block_or_out_of_range_is_malformed_but_acked():
    s = QueclinkSession()
    a = s.data_received(q(f"+RESP:GTFRI,060100,{IMEI},,0,0,1,hello,world,0B0B$"))
    assert isinstance(a[-1], Invalid) and a[-1].reply == b"+SACK:0B0B$"
    assert find_gps_block("1,10,90,100,200.0,41.0,20260305100000".split(",")) is None        # lon > 180
    assert find_gps_block("1,10,90,100,69.0,91.0,20260305100000".split(",")) is None         # lat > 90
    assert find_gps_block("1,10,90,100,69.0,41.0,20261305100000".split(",")) is None         # oy = 13
    assert find_gps_block("1,10,500,100,69.0,41.0,20260305100000".split(",")) is None        # azimut > 360


def test_queclink_second_imei_on_same_connection_is_fatal_and_unterminated_garbage_overflows():
    s = QueclinkSession()
    s.data_received(gtmsg())
    assert s.data_received(gtmsg(imei="490154203237518"))[0].fatal
    g = QueclinkSession().data_received(b"A" * 5000)
    assert g[-1].fatal


def test_queclink_fuzz_never_crashes():
    rnd = random.Random(7)
    for _ in range(400):
        s = QueclinkSession()
        blob = bytes(rnd.randrange(256) for _ in range(rnd.randrange(1, 300)))
        if rnd.random() < 0.5:
            s.data_received(gtmsg())
        s.data_received(blob + b"$")


# ================= Sinotrack (H02) =================
H02 = b"*HQ,865144030139812,V1,061514,A,2232.9803,N,11404.5122,E,10.00,90,100124,FFFFFBFF#"


def test_sinotrack_position_conversion():
    a = SinotrackSession().data_received(H02)
    assert isinstance(a[0], Login) and a[0].imei == "865144030139812"
    p = a[1].positions[0]
    assert p.lat == pytest.approx(22 + 32.9803 / 60) and p.lon == pytest.approx(114 + 4.5122 / 60)
    assert p.speed_kmh == pytest.approx(18.5) and p.heading == 90 and p.has_fix and p.gps_time == utc(2024, 1, 10, 6, 15, 14)
    assert p.sensors["status_hex"] == "FFFFFBFF"


def test_sinotrack_hemispheres_no_fix_and_heartbeat():
    s = SinotrackSession()
    p = s.data_received(b"*HQ,865144030139812,V1,010203,V,3355.0000,S,01824.0000,W,0.00,0,010124,FFFFFBFF#")[1].positions[0]
    assert p.lat == pytest.approx(-(33 + 55 / 60)) and p.lon == pytest.approx(-(18 + 24 / 60)) and p.has_fix is False
    assert isinstance(s.data_received(b"*HQ,865144030139812,HTBT,100#")[0], Heartbeat)


def test_sinotrack_stream_and_garbage_before_message():
    s = SinotrackSession()
    msg = b"\x00\xffjunk" + H02 + H02.replace(b"061514", b"061524")
    got = []
    for i in range(0, len(msg), 5):
        got += s.data_received(msg[i:i + 5])
    assert [type(x).__name__ for x in got] == ["Login", "Positions", "Positions"]


@pytest.mark.parametrize("bad", [b"*HQ,865144030139812,V1,061514,A,2232.9803,N,11404.5122,E,10.00,90,321324,FFFFFBFF#",   # sana noto'g'ri
                                 b"*HQ,865144030139812,V1,061514,A,2299.9803,N,11404.5122,E,10.00,90,100124,FF#",         # daqiqa >= 60
                                 b"*HQ,865144030139812,V1,061514,A,2232.9803,X,11404.5122,E,10.00,90,100124,FF#",         # yarim shar
                                 b"*HQ,865144030139812,V1,061514,A#", b"*XX,865144030139812,V1#", b"*HQ,abc,V1,061514#"])
def test_sinotrack_malformed(bad):
    a = SinotrackSession().data_received(bad)
    assert isinstance(a[-1], Invalid) and a[-1].reason == "malformed"


def test_sinotrack_binary_variant_and_unknown_type_unsupported_and_imei_switch_fatal():
    assert SinotrackSession().data_received(b"$\x86\x51\x44\x03")[0].reason == "unsupported"
    s = SinotrackSession()
    s.data_received(H02)
    assert s.data_received(b"*HQ,865144030139812,XX,1#")[0].reason == "unsupported"
    assert s.data_received(H02.replace(b"865144030139812", b"865144030139999"))[0].fatal
    assert SinotrackSession().data_received(b"*" + b"A" * 700)[-1].fatal


def test_sinotrack_fuzz_never_crashes():
    rnd = random.Random(8)
    for _ in range(400):
        s = SinotrackSession()
        if rnd.random() < 0.5:
            s.data_received(H02)
        s.data_received(b"*" * rnd.randrange(2) + bytes(rnd.randrange(256) for _ in range(rnd.randrange(1, 200))) + b"#" * rnd.randrange(2))


# ================= Concox: holat va signal =================
def alarm_content(alarm: int, term: int = 0x42, acc_bit: bool = True, fix: bool = True) -> bytes:
    gps = bytes([26, 3, 5, 10, 0, 0, 0xC9]) + struct.pack(">IIBH", round(41.3 * 1_800_000), round(69.2 * 1_800_000), 0,
                                                            (0x1000 if fix else 0) | 0x0400 | 90)
    return gps + bytes(9) + bytes([term | (0x02 if acc_bit else 0), 4, 3, alarm, 2])


def logged_in() -> ConcoxSession:
    s = ConcoxSession()
    s.data_received(c_login("356938035643809"))
    return s


def test_concox_sos_alarm_with_gps_is_acknowledged():
    a = logged_in().data_received(build_frame(0x16, alarm_content(0x01), 7))
    assert isinstance(a[0], Positions) and a[0].positions[0].event_code == "sos" and a[0].positions[0].ignition is True
    assert a[0].reply == build_frame(0x16, b"", 7) and a[0].positions[0].has_fix


def test_concox_alarm_variants():
    s = logged_in()
    assert s.data_received(build_frame(0x16, alarm_content(0x02), 1))[0].positions[0].event_code == "power_cut"
    assert s.data_received(build_frame(0x26, alarm_content(0x01), 2))[0].reply == build_frame(0x26, b"", 2)
    assert s.data_received(build_frame(0x16, alarm_content(0x03), 3))[0].positions[0].event_code is None        # zarba: hodisa emas
    bits = s.data_received(build_frame(0x16, alarm_content(0x00, term=0x08), 4))[0].positions[0]               # terminal info bit3-5 = 001 -> SOS
    assert bits.event_code == "sos"
    nofix = s.data_received(build_frame(0x16, alarm_content(0x01, fix=False), 5))[0].positions[0]
    assert nofix.has_fix is False and nofix.event_code == "sos"


def test_concox_alarm_without_gps_block_becomes_status_alarm():
    short = bytes([0x42, 4, 3, 0x01, 2])
    a = logged_in().data_received(build_frame(0x16, short, 9))
    assert isinstance(a[0], Heartbeat) and a[0].alarm == "sos" and a[0].reply == build_frame(0x16, b"", 9)


def test_concox_status_packet_reports_ignition_and_battery_level():
    s = logged_in()
    on = s.data_received(build_frame(0x13, bytes([0x42, 5, 3, 0, 2]), 1))[0]
    off = s.data_received(build_frame(0x13, bytes([0x40, 2, 3, 0, 2]), 2))[0]
    assert (on.ignition, on.battery_level, on.alarm) == (True, 5, None) and (off.ignition, off.battery_level) == (False, 2)
    assert s.data_received(build_frame(0x13, bytes([0x42, 5, 3, 1, 2]), 3))[0].alarm == "sos"
    assert s.data_received(build_frame(0x13, b"", 4))[0].ignition is None         # bo'sh holat paketi buzilmaydi
