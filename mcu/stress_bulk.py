# stress_bulk.py - run on the RP2040. Random sizes/alignments through the 4-bit PIO+DMA path vs binascii.crc32.
# usage (mpremote exec): SM_FREQ=41666666 N=300 ; exec(open('stress_bulk.py').read())
import binascii, os, random, crc32_fpga
SM_FREQ = globals().get("SM_FREQ", 125_000_000 // 3); N = globals().get("N", 300)
f = crc32_fpga.FpgaCrc32('crc32_fpga.bin', wr_baud=24_000_000, rd_baud=4_800_000, bulk_sm_freq=SM_FREQ)
random.seed(11)
big = bytearray(os.urandom(4100))
bad = bytes_total = 0
for i in range(N):
    off = random.randrange(0, 4); n = random.randrange(1, 4097 - off)
    mv = memoryview(big)[off:off + n]
    f.init(); f.update(mv)
    ok = f.value() == binascii.crc32(mv) and f.length() == n
    if not ok:
        bad += 1; f.recover()
    bytes_total += n
print("nibble clk %.2f MHz (%.2f MB/s peak): %d/%d bad, %d KB" % (SM_FREQ / 2e6, SM_FREQ / 4e6, bad, N, bytes_total // 1024))
