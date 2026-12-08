// crc32.v - top level for Shrike-Lite (SLG47910V). Pins in ../../io_map.pcf.
(* top *) module crc32 (
    (* iopad_external_pin, clkbuf_inhibit *) input  clk,
    (* iopad_external_pin *) output clk_en,
    (* iopad_external_pin *) input  rst_n,        // active low, driven by RP2040 GP15
    (* iopad_external_pin *) input  spi_ss_n,
    (* iopad_external_pin *) input  spi_sck,
    (* iopad_external_pin *) input  spi_mosi,
    (* iopad_external_pin *) input  spi_miso_in,  // d0 in bulk mode
    (* iopad_external_pin *) input  bclk,          // bulk nibble clock (RP2040 GP14)
    (* iopad_external_pin *) output spi_miso,
    (* iopad_external_pin *) output spi_miso_en
);
    assign clk_en = 1'b1;
    crc32_spi_regs u_regs (.clk(clk), .rst_n(rst_n), .spi_ss_n(spi_ss_n), .spi_sck(spi_sck),
                           .spi_mosi(spi_mosi), .spi_miso_in(spi_miso_in), .bclk(bclk), .spi_miso(spi_miso), .spi_miso_en(spi_miso_en));
endmodule
