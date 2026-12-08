# crc32_fpga.py - MicroPython driver for the FPGA CRC-32 engine (Shrike-Lite / RP2040)
import time
import micropython, rp2, uctypes
from machine import Pin, SPI, mem32

_SPI0 = 0x4003C000          # RP2040 PL022: SSPCR0 @+0x00, SSPCPSR @+0x10

@micropython.viper
def _spi_cfg(cr0: int, cpsr: int):
    p = ptr32(0x4003C000)       # SSPCR0 = p[0], SSPCPSR = p[4]
    p[4] = cpsr
    p[0] = cr0

@micropython.viper
def _cs_lo():
    ptr32(0xD0000000)[6] = 2    # SIO GPIO_OUT_CLR, GP1 (CS)

@micropython.viper
def _cs_hi():
    ptr32(0xD0000000)[5] = 2    # SIO GPIO_OUT_SET, GP1 (CS)

@rp2.asm_pio(sideset_init=rp2.PIO.OUT_HIGH, out_init=(rp2.PIO.OUT_LOW,) * 4,
             out_shiftdir=rp2.PIO.SHIFT_RIGHT, autopull=True, pull_thresh=32)
def _bulk_prog():
    # one nibble per 2 cycles: data (low nibble of each byte first) with bclk low, then bclk high
    out(pins, 4).side(0)
    nop().side(1)

@micropython.viper
def _mux(pio: int):
    # GP0..GP3 function select: PIO0 (6) for bulk, or SPI (1) / SIO (5, GP1 = software CS)
    p = ptr32(0x40014000)       # IO_BANK0, GPIOn_CTRL at +8n+4
    if pio:
        p[1] = 6; p[3] = 6; p[5] = 6; p[7] = 6
    else:
        p[1] = 1; p[3] = 5; p[5] = 1; p[7] = 1

_PIO0_TXF0 = 0x50200010
BULK = 0x10

ID, CTRL, DATA, CRC, LEN = 0x00, 0x01, 0x02, 0x04, 0x08

class FpgaCrc32:
    def __init__(self, bitstream="crc32.bin", wr_baud=10_000_000, rd_baud=2_000_000, flash=True,
                 bulk_div=3, bulk_min=64, bulk_sm_freq=None):
        if flash:
            import shrike
            shrike.flash(bitstream)
        self.wr_baud, self.rd_baud = wr_baud, rd_baud
        self.rst = Pin(15, Pin.OUT, value=1)   # FPGA rst_n (GP15)
        self.rst.value(0); time.sleep_ms(10); self.rst.value(1); time.sleep_ms(10)
        self.bulk_min = bulk_min
        # 4-bit bulk path: PIO0/SM0 drives GP0..GP3 (data) + GP14 (bclk). nibble clock = 125 MHz / bulk_div / 2.
        # The FPGA needs >= 1 FPGA clock (20 ns) per level, so bulk_div >= 3 (an integer divider: no jitter).
        self.sm = rp2.StateMachine(0, _bulk_prog, freq=bulk_sm_freq or 125_000_000 // bulk_div,
                                   out_base=Pin(0), sideset_base=Pin(14))
        self.sm.active(1)
        self.dma = rp2.DMA()
        self._dma_ctrl = self.dma.pack_ctrl(size=2, inc_read=True, inc_write=False, treq_sel=0)
        self._hdr = bytearray(5); self._hdr[0] = 0x80 | BULK
        self.cs = Pin(1, Pin.OUT, value=1)
        self._pins = dict(sck=Pin(2), mosi=Pin(3), miso=Pin(0))
        self.spi = SPI(0, baudrate=rd_baud, polarity=0, phase=0, bits=8, firstbit=SPI.MSB, **self._pins)
        # Capture prescaler settings once; switching later is two register writes (~1 us)
        # instead of spi.init() (~130 us).
        self._rd_regs = (mem32[_SPI0], mem32[_SPI0 + 0x10])
        self.spi.init(baudrate=wr_baud)
        self._wr_regs = (mem32[_SPI0], mem32[_SPI0 + 0x10])
        self._tail = None
        self._rd_tx = bytearray(5); self._rd_rx = bytearray(5)
        self._set(self._wr_regs)

    def set_write_baud(self, baud):
        self.wr_baud = baud
        self.spi.init(baudrate=baud)
        self._wr_regs = (mem32[_SPI0], mem32[_SPI0 + 0x10])
        self._set(self._wr_regs)

    @staticmethod
    def _set(regs):
        _spi_cfg(regs[0], regs[1])

    def _read(self, addr, n):
        tx = self._rd_tx; rx = self._rd_rx
        tx[0] = addr & 0x7F
        self._set(self._rd_regs)
        _cs_lo(); self.spi.write_readinto(tx, rx); _cs_hi()
        self._set(self._wr_regs)
        return rx

    def ident(self):
        return self._read(ID, 1)[1]

    def init(self):  # 2-byte write, valid at either clock
        _cs_lo(); self.spi.write(b"\x81\x01"); _cs_hi()

    def update_spi(self, buf):
        """Fold buf into the CRC over plain SPI (CS low, DATA burst)."""
        _cs_lo(); self.spi.write(b"\x82"); self.spi.write(buf); _cs_hi()

    def update_start(self, buf):
        """Start folding buf into the CRC. Large buffers go out over the 4-bit PIO+DMA bulk path and
        this returns immediately (the CPU is free); call update_finish() before reading the CRC.
        Unaligned head/tail bytes (<=3 each) use SPI, so the CRC order is preserved."""
        n = len(buf)
        self._tail = None
        if n < self.bulk_min:
            self.update_spi(buf); return
        head = (-uctypes.addressof(buf)) & 3
        words = (n - head) >> 2
        mv = memoryview(buf)
        if head:
            self.update_spi(mv[:head])
        nb = words << 2
        if n - head - nb:
            self._tail = mv[head + nb:]
        h = self._hdr
        h[1] = nb & 255; h[2] = (nb >> 8) & 255; h[3] = (nb >> 16) & 255; h[4] = (nb >> 24) & 255
        _cs_lo(); self.spi.write(h); _cs_hi()            # arm bulk mode (count)
        _mux(1)                                          # GP0..3 -> PIO
        self.dma.config(read=uctypes.addressof(buf) + head, write=_PIO0_TXF0, count=words,
                        ctrl=self._dma_ctrl, trigger=True)

    def update_finish(self):
        d = self.dma
        while d.active():
            pass
        sm = self.sm
        while sm.tx_fifo():
            pass
        time.sleep_us(3)                                 # let the OSR shift out the last nibbles
        _mux(0)                                          # GP0..3 back to SPI / CS
        if self._tail is not None:
            self.update_spi(self._tail); self._tail = None

    def update(self, buf):
        self.update_start(buf); self.update_finish()

    def recover(self):
        """If a bulk transfer was cut short the FPGA waits for more nibbles: reset it."""
        _mux(0); self.rst(0); time.sleep_ms(1); self.rst(1); time.sleep_ms(1)

    def value(self):
        r = self._read(CRC, 4)
        return r[1] | r[2] << 8 | r[3] << 16 | r[4] << 24

    def length(self):
        r = self._read(LEN, 4)
        return r[1] | r[2] << 8 | r[3] << 16 | r[4] << 24

    def crc32(self, buf):
        self.init(); self.update(buf); return self.value()
