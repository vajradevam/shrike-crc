# CRC-32 engine on Shrike-Lite

I cant get over with this tiny FPGA.

A CRC-32 (IEEE 802.3 / zlib) accelerator for the [Shrike-Lite](https://github.com/vicharak-in/shrike) board:
a byte-per-clock engine in the ForgeFPGA, driven by the RP2040 over a small register interface plus a 4-bit PIO+DMA bulk path.

**Result:** above 8 KB the FPGA beats the MCU's C `binascii.crc32`, reaching **9.8 MB/s vs 5.4 MB/s (1.8x)** at 1 MB,
and the CPU is free while it runs.

![CRC-32 throughput vs buffer size](results/bench32b.png)

## Benchmark

Throughput in MB/s for one call (`INIT + data + read CRC`) on the RP2040 at 125 MHz, median of 32 runs.
Every 95% CI is within 1% of its median, and all 1,600 results matched the reference CRC.

| size | FPGA 4-bit | C (`binascii`) | FPGA SPI | viper | Python |
|---:|---:|---:|---:|---:|---:|
| 1 KB | 0.89 | **1.86** | 0.91 | 1.02 | 0.02 |
| 4 KB | 2.61 | **3.56** | 1.65 | 1.72 | 0.02 |
| 8 KB | 4.45 | 4.38 | 2.07 | 1.89 | 0.02 |
| 16 KB | **6.22** | 4.85 | 2.28 | 2.02 | 0.02 |
| 64 KB | **8.75** | 5.26 | 2.45 | 2.12 | 0.02 |
| 256 KB | **9.60** | 5.37 | 2.50 | 2.14 | 0.02 |
| 1 MB | **9.81** | 5.39 | 2.51 | 2.14 | 0.02 |

- **Break-even is ~8 KB.** Below it C wins, because the bulk path has ~0.6-0.9 ms of fixed setup cost.
- **CPU offload:** DMA streams in the background, so the CPU is nearly idle during transfers of 16 KB or more. C occupies it throughout.
- **Limit:** the 4-bit link peaks at 10.4 MB/s; the engine itself could do 50 MB/s.

Full per-size numbers and CIs are in `results/bench32b_summary.csv`. Method notes are in [docs/DESIGN.md](docs/DESIGN.md#benchmark-method).

## Repository

| path | contents |
|---|---|
| `crc32/` | Verilog (engine, SPI register file, top), pin map, Makefile |
| `crc32.bin` | ready-to-flash bitstream (volatile; nothing written to OTP) |
| `mcu/` | MicroPython driver `crc32_fpga.py`, stress tests, benchmarks |
| `sim/` | self-checking iverilog testbench with zlib-derived vectors |
| `results/` | benchmark CSVs and the chart |
| `docs/DESIGN.md` | register map, bulk-path protocol, verification, limits |

## Quick start

```python
# on the board: copy crc32.bin as crc32_fpga.bin and mcu/*.py, then
from crc32_fpga import FpgaCrc32
f = FpgaCrc32("crc32_fpga.bin")
print(hex(f.crc32(b"123456789")))      # 0xcbf43926
```

Build, simulate, and benchmark (needs `/dev/ttyACM0` access, e.g. add yourself to `uucp`):

```sh
cd crc32 && make VERILATOR=                        # synth + PnR (~2 min)
cd sim && python3 gen_vectors.py && iverilog -g2012 -o tb.vvp tb.v ../crc32/ffpga/src/*.v && vvp tb.vvp +HALF=40
mpremote run mcu/stress.py                         # hardware vectors
mpremote run mcu/bench32b.py                       # benchmark (~1 h, mostly pure-Python)
```

## Status

- Simulation: 52 tests, 0 errors at SCK rates 10-25 MHz (published check values plus random lengths).
- Hardware: matches `binascii.crc32` on all vectors and on random buffers at 4.8-24 MHz write clocks; 2,000 bulk transfers with 0 errors.
- Size: 351 of 1120 LUTs; runs at 50.31 MHz (placer reports 84.5 MHz achievable).

## License

GPL v2, see [LICENSE](LICENSE). The bundled [shrike-gen](https://github.com/trholding/shrike-gen) build files stay MIT, see [NOTICE](NOTICE).
