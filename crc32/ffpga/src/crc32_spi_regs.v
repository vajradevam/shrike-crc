// crc32_spi_regs.v - SPI mode-0 target with a small register file in front of crc32_core.
//
// Transaction (CS low ... CS high): a command byte {W, addr[6:0]} (W=1 write, W=0 read), then data bytes.
// The address auto-increments after every byte except DATA (0x02), so a burst streams into the CRC.
// Read data comes back in the bytes after the command byte (full duplex).
//
//   0x00 R  ID        0xC3
//   0x01 W  CTRL      bit0 = INIT (crc <= 0xFFFFFFFF, len <= 0)
//   0x02 W  DATA      each byte written is folded into the CRC
//   0x04-07 R CRC     little-endian, final (inverted) value
//   0x08-0B R LEN     bytes folded since INIT
//   0x0C-0F R CYC     free-running FPGA clock counter, frozen while CS is low
//   0x10-13 W BULK    byte count, LSB first. Writing 0x13 arms bulk mode (count != 0)
//
// Bulk mode: once armed, SPI is ignored. Each rising edge of `bclk` takes one nibble from
// d[3:0] = {spi_mosi, spi_sck, spi_ss_n, spi_miso_in} (the SPI pins reused as a 4-bit bus), low nibble
// first, two nibbles per byte. After BULK bytes the FPGA returns to SPI mode and ignores the SPI pins
// until it has seen CS high, so it never drives MISO while the MCU still drives d0.
module crc32_spi_regs (
    input        clk,
    input        rst_n,
    input        spi_ss_n,
    input        spi_sck,
    input        spi_mosi,
    input        spi_miso_in,   // d0 in bulk mode (same pad as spi_miso)
    input        bclk,          // bulk-mode nibble clock
    output       spi_miso,
    output       spi_miso_en
);
    localparam A_ID = 7'h00, A_CTRL = 7'h01, A_DATA = 7'h02,
               A_CRC = 7'h04, A_LEN = 7'h08, A_CYC = 7'h0C, A_BULK = 7'h10;

    // ---- input synchronisers (sck / ss / mosi share the same latency) ----
    reg [2:0] sck_s, ss_s, mosi_s, miso_s, bclk_s;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin sck_s <= 3'b000; ss_s <= 3'b111; mosi_s <= 3'b000; miso_s <= 3'b000; bclk_s <= 3'b111; end
        else begin
            sck_s  <= {sck_s[1:0],  spi_sck};
            ss_s   <= {ss_s[1:0],   spi_ss_n};
            mosi_s <= {mosi_s[1:0], spi_mosi};
            miso_s <= {miso_s[1:0], spi_miso_in};
            bclk_s <= {bclk_s[1:0], bclk};
        end
    end
    wire sck_rise = ~sck_s[2] &  sck_s[1];
    wire sck_fall =  sck_s[2] & ~sck_s[1];
    wire bclk_rise = ~bclk_s[2] & bclk_s[1];

    // bulk-mode state
    reg        bulk, spi_ok, phase;
    reg [3:0]  lo;
    reg [31:0] bulk_cnt;
    reg [23:0] bulk_sh;
    wire       selected = ~ss_s[1] & spi_ok & ~bulk;

    // ---- engine ----
    reg        crc_init, crc_en;
    reg  [7:0] crc_d;
    wire [31:0] crc;
    crc32_core u_core (.clk(clk), .rst_n(rst_n), .init(crc_init), .en(crc_en),
                       .data(crc_d), .crc(crc));
    reg [31:0] len;
    reg [31:0] cyc, cyc_snap;

    // ---- SPI byte engine ----
    reg [2:0] bitcnt;
    reg [7:0] rx_sr, miso_sr;
    reg       byte_done, first, wr;
    reg [6:0] addr;

    function [7:0] rd;
        input [6:0] a;
        begin
            case (a)
                A_ID:      rd = 8'hC3;
                A_CRC:     rd = crc[7:0];
                A_CRC+1:   rd = crc[15:8];
                A_CRC+2:   rd = crc[23:16];
                A_CRC+3:   rd = crc[31:24];
                A_LEN:     rd = len[7:0];
                A_LEN+1:   rd = len[15:8];
                A_LEN+2:   rd = len[23:16];
                A_LEN+3:   rd = len[31:24];
                A_CYC:     rd = cyc_snap[7:0];
                A_CYC+1:   rd = cyc_snap[15:8];
                A_CYC+2:   rd = cyc_snap[23:16];
                A_CYC+3:   rd = cyc_snap[31:24];
                default:   rd = 8'h00;
            endcase
        end
    endfunction

    wire [6:0] addr_inc = addr + 7'd1;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            bitcnt <= 0; rx_sr <= 0; miso_sr <= 0; byte_done <= 0;
            first <= 1; wr <= 0; addr <= 0; len <= 0; cyc <= 0; cyc_snap <= 0;
            bulk <= 0; spi_ok <= 0; phase <= 0; lo <= 0; bulk_cnt <= 0; bulk_sh <= 0;
            crc_init <= 0; crc_en <= 0; crc_d <= 0;
        end else begin
            cyc <= cyc + 32'd1;
            if (bulk)           spi_ok <= 1'b0;        // re-armed only after CS has been seen high
            else if (ss_s[1])   spi_ok <= 1'b1;
            if (!selected) cyc_snap <= cyc;   // frozen for the duration of a transaction
            byte_done <= 1'b0;
            crc_init  <= 1'b0;
            crc_en    <= 1'b0;

            if (!selected && !byte_done) begin
                bitcnt <= 0; first <= 1; miso_sr <= 0;
            end else if (selected) begin
                if (sck_rise) begin
                    rx_sr  <= {rx_sr[6:0], mosi_s[1]};
                    bitcnt <= bitcnt + 3'd1;
                    if (bitcnt == 3'd7) byte_done <= 1'b1;
                end
                // shift out on falling edges; the fall after bit 7 belongs to the old byte
                if (sck_fall && bitcnt != 3'd0) miso_sr <= {miso_sr[6:0], 1'b0};
            end

            if (byte_done) begin                 // rx_sr holds a complete byte
                if (first) begin
                    first <= 1'b0;
                    wr    <= rx_sr[7];
                    addr  <= rx_sr[6:0];
                    if (!rx_sr[7]) miso_sr <= rd(rx_sr[6:0]);
                end else if (wr) begin
                    if (addr == A_DATA) begin
                        crc_en <= 1'b1; crc_d <= rx_sr; len <= len + 32'd1;
                    end else begin
                        if (addr == A_CTRL && rx_sr[0]) begin crc_init <= 1'b1; len <= 0; end
                        if (addr == A_BULK)   bulk_sh[7:0]   <= rx_sr;
                        if (addr == A_BULK+1) bulk_sh[15:8]  <= rx_sr;
                        if (addr == A_BULK+2) bulk_sh[23:16] <= rx_sr;
                        if (addr == A_BULK+3) begin
                            bulk_cnt <= {rx_sr, bulk_sh};
                            bulk     <= (rx_sr != 8'h00) || (bulk_sh != 24'h0);
                            phase    <= 1'b0;
                        end
                        addr <= addr_inc;
                    end
                end else begin
                    addr    <= addr_inc;
                    miso_sr <= rd(addr_inc);
                end
            end

            // ---- bulk mode: one nibble per bclk rising edge, low nibble first ----
            if (bulk && bclk_rise) begin
                phase <= ~phase;
                if (!phase) lo <= {mosi_s[1], sck_s[1], ss_s[1], miso_s[1]};
                else begin
                    crc_en   <= 1'b1;
                    crc_d    <= {mosi_s[1], sck_s[1], ss_s[1], miso_s[1], lo};
                    len      <= len + 32'd1;
                    bulk_cnt <= bulk_cnt - 32'd1;
                    if (bulk_cnt == 32'd1) bulk <= 1'b0;
                end
            end
        end
    end

    assign spi_miso    = miso_sr[7];
    assign spi_miso_en = selected;
endmodule
