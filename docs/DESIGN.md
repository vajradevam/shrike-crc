# Design notes

The Deisgn aspect. Results are in the [README](../README.md).

## Registers

CRC-32 is IEEE 802.3 / zlib (reflected polynomial 0xEDB88320, init and xorout 0xFFFFFFFF).
SPI is mode 0. Each CS-low transaction is a command byte `{W, addr[6:0]}` followed by data bytes.
The address auto-increments, except on `DATA`, so one burst streams into the CRC. Read data arrives in the bytes after the command.

| Addr | Dir | Register |
|---|---|---|
| 0x00 | R | ID, always 0xC3 |
| 0x01 | W | CTRL. Bit 0 = INIT (crc = 0xFFFFFFFF, len = 0) |
| 0x02 | W | DATA. Each byte is folded into the CRC |
| 0x04-07 | R | CRC, little-endian |
| 0x08-0B | R | Bytes processed since INIT |
| 0x0C-0F | R | Free-running FPGA clock counter, frozen while CS is low |
| 0x10-13 | W | BULK byte count, LSB first. Writing 0x13 arms bulk mode |

Typical use: `INIT`, any number of `DATA` bursts, read `CRC`.

## 4-bit bulk path

SPI tops out near 2.5 MB/s, below the C routine, so large buffers use a 4-bit bus.
GP0-GP3 (the SPI pins) become d[3:0], GP14 is `bclk` and GP15 is the FPGA `rst_n`.

1. The MCU writes the byte count to `BULK` over SPI. The FPGA arms bulk mode and ignores the SPI pins.
2. The MCU switches GP0-3 to PIO. PIO0/SM0 sends one nibble per two cycles (data with `bclk` low, then high), low nibble first.
   DMA feeds it 32-bit words straight from RAM.
3. After the count, the FPGA returns to SPI mode. It ignores the SPI pins until it sees CS high, so it never drives MISO (= d0) against the MCU.

Up to 3 unaligned head/tail bytes, and any buffer under 64 B, go over plain SPI.
`update_start()` returns immediately and `update_finish()` waits. If a transfer is cut short the FPGA keeps waiting for nibbles; `recover()` resets it.

## Verification

- **Simulation** (`sim/`): SCK 10-25 MHz, asynchronous to the 50 MHz clock. It covers the published check values
  (`""`, `a`, `abc`, `123456789` = CBF43926, and four more), 17 random lengths up to 1000 B, one-CS-per-byte chunking, and re-INIT.
  Expected values come from `zlib`, which the generator first checks against the published constants. 52 tests, 0 errors.
- **Hardware:** the same vectors match `binascii.crc32`. 6 x 1000 random buffers (1-2048 B) at write clocks of 4.8, 8, 12 and 24 MHz
  gave 0 mismatches, including the byte counter.
- **Size:** 351 of 1120 LUTs, 211 FFs.

## Benchmark method

- One call is `INIT`, the data, then reading the CRC. Each (size, implementation) gets 32 interleaved runs after a warm-up.
  Reported as the median with a 95% bootstrap CI (5000 resamples).
- Buffers over 64 KB don't fit the RP2040 heap, so one 64 KB buffer is streamed repeatedly with a chained CRC.
  This costs the FPGA about 0.6 ms per chunk (~8%), which is why it stays under the link peak.
- The chunking wrapper adds ~0.2 ms per call to every implementation, so small-size rows are slightly pessimistic.
- CPU overlap was measured with a busy loop running during `update_start()`: ~100% free at 64 KB, 87% at 16 KB, ~40% at 4 KB (±10%).
- Files: `mcu/bench32b.py` (run), `results/bench32b_raw.csv` and `bench32b_summary.csv` (data), `results/plot_bench.py` (chart), `results/overlap.csv`.
  `mcu/bench.py` is the older looped benchmark; it is kept only for its CPU-overlap test.

## Limits

- **SPI:** writes work up to 24 MHz. Reads fail from 8 MHz because MISO changes 3-4 FPGA clocks after SCK falls, so keep reads at or below 4.8 MHz.
- **Bulk:** each `bclk` level must last at least one FPGA clock (20 ns). The 15.6 and 20.8 MHz nibble clocks (PIO divider 3) pass with 0 errors
  (300 transfers each; 2,000 more at 20.8 MHz). 25 and 31 MHz fail. A fractional divider jitters below 20 ns.
- The margin at 20.8 MHz is small (24 ns against 20 ns). If the wiring or board changes, use `bulk_div=4` (7.8 MB/s, still faster than C).
