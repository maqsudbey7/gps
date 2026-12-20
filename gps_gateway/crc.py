"""CRC funksiyalari (standart parametrlar; tekshiruv qiymati '123456789' uchun testda)."""


def crc16_arc(data: bytes) -> int:
    """CRC-16/ARC (IBM): poly 0xA001 (reflected), init 0x0000. Teltonika shu algoritmni ishlatadi."""
    crc = 0
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def crc16_x25(data: bytes) -> int:
    """CRC-16/X-25 (ITU): poly 0x8408 (reflected), init 0xFFFF, xorout 0xFFFF. Concox GT06 shu algoritmni ishlatadi."""
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
    return crc ^ 0xFFFF
