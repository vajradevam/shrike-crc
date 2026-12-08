# stress.py - run on the RP2040: random buffers, FPGA vs binascii.crc32, at several SPI write clocks
import binascii, os, time, crc32_fpga
f = crc32_fpga.FpgaCrc32('crc32_fpga.bin', rd_baud=4_800_000)
import random
random.seed(7)
buf = bytearray(2048)
for baud in (5_000_000, 10_000_000, 12_500_000, 15_600_000, 20_800_000, 31_250_000):
    f.set_write_baud(baud)
    bad = 0; N = 1000
    for i in range(N):
        n = random.randrange(1, 2049)
        for j in range(n): buf[j] = random.getrandbits(8)
        mv = memoryview(buf)[:n]
        if f.crc32(mv) != binascii.crc32(mv) or f.length() != n: bad += 1
    print("wr %.2f MHz (%s): %d/%d bad" % (baud/1e6, str(f.spi).split(',')[1], bad, N))
