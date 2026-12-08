# bench.py - CPU-overlap test (DMA transfer while the CPU runs a busy loop). Its looped timings are superseded by bench32b.py.
import os, time, gc, binascii, array
import micropython
import crc32_fpga

# ---- software implementations -------------------------------------------------------------
_T = array.array('I', [0] * 256)
for _i in range(256):
    _c = _i
    for _ in range(8):
        _c = (_c >> 1) ^ 0xEDB88320 if _c & 1 else _c >> 1
    _T[_i] = _c

def crc_py(buf):                      # interpreted MicroPython, table driven
    t = _T; c = 0xFFFFFFFF
    for b in buf:
        c = t[(c ^ b) & 0xFF] ^ (c >> 8)
    return c ^ 0xFFFFFFFF

@micropython.viper
def _crc_viper(buf: ptr8, n: int, t: ptr32) -> int:   # native-compiled, table driven
    c = -1                      # 0xFFFFFFFF as int32 (a big literal would be an object)
    i = 0
    while i < n:
        c = t[(c ^ int(buf[i])) & 0xFF] ^ ((c >> 8) & 0x00FFFFFF)
        i += 1
    return ~c

def crc_viper(buf):
    return _crc_viper(buf, len(buf), _T) & 0xFFFFFFFF

def crc_c(buf):                       # binascii.crc32: C code inside the firmware
    return binascii.crc32(buf)

# ---- harness -----------------------------------------------------------------------------
def timeit(fn, buf, reps):
    t = time.ticks_us()
    for _ in range(reps):
        r = fn(buf)
    return time.ticks_diff(time.ticks_us(), t) / reps, r

def main(wr_baud=24_000_000, sizes=(16, 64, 256, 1024, 4096, 16384, 65536)):
    f = crc32_fpga.FpgaCrc32('crc32_fpga.bin', wr_baud=wr_baud, rd_baud=4_800_000)
    assert f.ident() == 0xC3
    def fpga_spi(buf):
        f.init(); f.update_spi(buf); return f.value()
    impls = [("fpga4", f.crc32), ("fpga_spi", fpga_spi), ("c", crc_c), ("viper", crc_viper), ("python", crc_py)]
    import random
    big = bytearray(max(sizes))
    for i in range(0, len(big), 1024):
        big[i:i + 1024] = os.urandom(1024)
    print("size,impl,us_per_call,MBps,ok")
    for n in sizes:
        mv = memoryview(big)[:n]
        ref = binascii.crc32(mv)
        for name, fn in impls:
            # enough repetitions for >= ~100 ms, capped
            est = {"fpga4": 100 + n * 0.1, "fpga_spi": 30 + n * 0.5, "c": 5 + n * 0.1, "viper": n * 1.0, "python": n * 25.0}[name]
            reps = max(1, min(2000, int(100_000 / est)))
            gc.collect()
            us, r = timeit(fn, mv, reps)
            print("%d,%s,%.1f,%.3f,%d" % (n, name, us, n / us, int((r & 0xFFFFFFFF) == ref)))
import sys
main(wr_baud=int(globals().get("WR", 24_000_000)), sizes=globals().get("SIZES", (16, 64, 256, 1024, 4096, 16384, 65536)))

def overlap(sizes=(4096, 16384, 65536)):
    """How much CPU is free while the FPGA bulk transfer runs? Count spins of a busy loop during the DMA."""
    f = crc32_fpga.FpgaCrc32('crc32_fpga.bin', wr_baud=24_000_000, rd_baud=4_800_000)
    t = time.ticks_us(); k = 0
    while k < 20000:
        f.dma.active(); k += 1          # same loop shape as the measurement below
    per_spin = time.ticks_diff(time.ticks_us(), t) / 20000
    big = bytearray(os.urandom(1024) * 64)
    print("size,total_us,cpu_free_us,cpu_free_pct")
    for n in sizes:
        mv = memoryview(big)[:n]
        f.init()
        t = time.ticks_us(); f.update_start(mv)
        spins = 0
        while f.dma.active(): spins += 1
        f.update_finish(); tot = time.ticks_diff(time.ticks_us(), t)
        assert f.value() == binascii.crc32(mv)
        print("%d,%d,%d,%.0f" % (n, tot, spins * per_spin, 100 * spins * per_spin / tot))
if globals().get('OVERLAP', True):
    overlap()
