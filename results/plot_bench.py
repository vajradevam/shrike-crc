import csv, sys
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FixedLocator, FixedFormatter

rows = list(csv.DictReader(open("bench32b_summary.csv")))
series = [("fpga4", "FPGA 4-bit (PIO+DMA)", "#257de0", "o"),
          ("c", "C (binascii)", "#f47230", "s"),
          ("fpga_spi", "FPGA SPI", "#00b894", "^"),
          ("viper", "viper", "#f2a600", "D"),
          ("python", "pure Python", "#ee7fac", "v")]
TXT, SUB = "#191919", "#666666"
fig, ax = plt.subplots(figsize=(9, 5.2), dpi=150)
for key, label, col, mk in series:
    pts = sorted((int(r["size_kb"]), float(r["median_MBps"]), float(r["ci95_lo_us"]), float(r["ci95_hi_us"]))
                 for r in rows if r["impl"] == key) if "size_kb" in rows[0] else None
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    ax.plot(xs, ys, color=col, lw=2, marker=mk, ms=6, mec="white", mew=1, zorder=3)
    dy = {"fpga4": 7, "fpga_spi": 6, "viper": -7}.get(key, 0)
    ax.annotate(label, (xs[-1], ys[-1]), xytext=(8, dy), textcoords="offset points",
                va="center", fontsize=10, color=TXT)
ax.hlines(10.4, 0.8, 1024, color=SUB, lw=1, ls=(0, (4, 3)), zorder=1)
ax.text(0.9, 10.4 * 1.06, "4-bit link peak 10.4 MB/s", fontsize=9, color=SUB, va="bottom")
ax.set_xscale("log", base=2); ax.set_yscale("log")
sizes = [1, 4, 16, 64, 256, 1024]
ax.xaxis.set_major_locator(FixedLocator(sizes))
ax.xaxis.set_major_formatter(FixedFormatter(["1 KB", "4 KB", "16 KB", "64 KB", "256 KB", "1 MB"]))
ax.xaxis.set_minor_locator(FixedLocator([]))
ax.yaxis.set_major_locator(FixedLocator([0.02, 0.1, 1, 10]))
ax.yaxis.set_major_formatter(FixedFormatter(["0.02", "0.1", "1", "10"]))
ax.yaxis.set_minor_locator(FixedLocator([]))
ax.set_xlim(0.8, 1024 * 6); ax.set_ylim(0.014, 20)
ax.set_xlabel("buffer size", color=SUB); ax.set_ylabel("throughput, MB/s (median of 32 runs)", color=SUB)
ax.grid(True, color="#e8e8e8", lw=0.8, zorder=0); ax.set_axisbelow(True)
for s in ("top", "right"): ax.spines[s].set_visible(False)
for s in ("left", "bottom"): ax.spines[s].set_color("#c8c8c8")
ax.tick_params(colors=SUB, length=0)
ax.set_title("CRC-32 throughput on Shrike-Lite: FPGA overtakes the MCU's C routine above ~8 KB",
             loc="left", fontsize=11.5, color=TXT, pad=12)
fig.tight_layout()
fig.savefig("bench32b.png")
