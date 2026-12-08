# bench32b.py - 32-run benchmark, 1 KB-1 MB: FPGA (SPI and 4-bit) vs software CRC-32 on the RP2040 @125 MHz.
# Prints raw samples as CSV: size_kb,impl,round,us,ok.
import os, time, gc, binascii, array
import micropython
import crc32_fpga

import crc32_fpga
_T = array.array('I', [0] * 256)
for _i in range(256):
    _c = _i
    for _ in range(8):
        _c = (_c >> 1) ^ 0xEDB88320 if _c & 1 else _c >> 1
    _T[_i] = _c

# all implementations take (buf_chunk, running_crc) and return the running crc, so a message
# bigger than RAM is processed as repeated 64 KB chunks of the same buffer.
def crc_py(buf, c=0):
    t = _T; c ^= 0xFFFFFFFF
    for b in buf:
        c = t[(c ^ b) & 0xFF] ^ (c >> 8)
    return c ^ 0xFFFFFFFF

@micropython.viper
def _crc_viper(buf: ptr8, n: int, t: ptr32, c: int) -> int:
    i = 0
    while i < n:
        c = t[(c ^ int(buf[i])) & 0xFF] ^ ((c >> 8) & 0x00FFFFFF)
        i += 1
    return c

def crc_viper(buf, c=0):
    return _crc_viper(buf, len(buf), _T, (c ^ 0xFFFFFFFF) & 0xFFFFFFFF) ^ 0xFFFFFFFF & 0xFFFFFFFF

def crc_c(buf, c=0):
    return binascii.crc32(buf, c)

N = 32
KB = 1024
SIZES = (1, 4, 8, 16, 32, 64, 128, 256, 512, 1024)
CH = 64 * KB
f = crc32_fpga.FpgaCrc32('crc32_fpga.bin', wr_baud=24_000_000, rd_baud=4_800_000)
assert f.ident() == 0xC3
def fpga4(buf, c=0):            # c unused: engine keeps its own running state, init() starts a message
    f.update(buf); return 0
def fpga_spi(buf, c=0):
    f.update_spi(buf); return 0
impls = [("fpga4", fpga4), ("fpga_spi", fpga_spi), ("c", crc_c), ("viper", crc_viper), ("python", crc_py)]
big = bytearray(CH)
for i in range(0, CH, 1024):
    big[i:i + 1024] = os.urandom(1024)
mvall = memoryview(big)

def run(name, fn, total):
    if name.startswith("fpga"): f.init()
    c = 0; left = total
    while left > 0:
        k = CH if left > CH else left
        c = fn(mvall[:k], c); left -= k
    return f.value() if name.startswith("fpga") else c & 0xFFFFFFFF

def ref(total):
    c = 0; left = total
    while left > 0:
        k = CH if left > CH else left
        c = binascii.crc32(mvall[:k], c); left -= k
    return c

print("size_kb,impl,round,us,ok")
for kb in SIZES:
    total = kb * KB; rf = ref(total)
    for name, fn in impls: run(name, fn, min(total, 4096))   # warm-up
    for rnd in range(N):
        for name, fn in impls:
            gc.collect()
            t = time.ticks_us(); r = run(name, fn, total); us = time.ticks_diff(time.ticks_us(), t)
            print("%d,%s,%d,%d,%d" % (kb, name, rnd, us, int(r == rf)))
print("DONE")
