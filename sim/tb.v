`timescale 1ns/1ps
// Self-checking testbench. SPI master model is asynchronous to the 50 MHz FPGA clock.
// +HALF=<ns> sets SCK half period (default 50 -> 10 MHz); reads always use 4x slower clock.
module tb;
    reg clk = 0, rst_n = 0, ss_n = 1, sck = 0, mosi = 0, d0 = 0, bclk = 1;
    integer BH = 20, in_bulk = 0, contention = 0;
    wire miso, miso_en;
    integer HALF = 50, RDHALF;
    always #10 clk = ~clk;

    crc32 dut (.clk(clk), .clk_en(), .rst_n(rst_n), .spi_ss_n(ss_n), .spi_sck(sck),
               .spi_mosi(mosi), .spi_miso_in(d0), .bclk(bclk), .spi_miso(miso), .spi_miso_en(miso_en));

    integer h;
    task xfer(input [7:0] tx, output [7:0] rx);   // mode 0, MSB first
        integer i;
        begin
            for (i = 7; i >= 0; i = i - 1) begin
                mosi = tx[i]; #(h);
                sck = 1; rx[i] = miso; #(h);
                sck = 0;
            end
        end
    endtask

    reg [7:0] r;
    task write_reg(input [6:0] a, input [7:0] v);
        begin h = HALF; ss_n = 0; #(3*h); xfer({1'b1,a}, r); xfer(v, r); #(h); ss_n = 1; #(3*h); end
    endtask
    reg [31:0] got, gotlen;
    task read_crc;
        integer k;
        begin
            h = RDHALF; ss_n = 0; #(3*h); xfer(8'h04, r);
            got = 0;
            for (k = 0; k < 4; k = k + 1) begin xfer(8'h00, r); got = got | (r << (8*k)); end
            #(h); ss_n = 1; #(3*h);
            ss_n = 0; #(3*h); xfer(8'h08, r);
            gotlen = 0;
            for (k = 0; k < 4; k = k + 1) begin xfer(8'h00, r); gotlen = gotlen | (r << (8*k)); end
            #(h); ss_n = 1; #(3*h);
        end
    endtask

    always @(posedge clk) if (in_bulk && miso_en) contention = contention + 1;

    reg [7:0] buffer [0:4095];
    reg [7:0] bb;
    // 4-bit bulk transfer, emulating the RP2040 PIO program: set data with bclk low, then raise bclk.
    task bulk_send(input integer nbytes);
        integer k; reg [3:0] nb;
        begin
            h = HALF; ss_n = 0; #(3*h); xfer(8'h90, r);
            xfer(nbytes[7:0], r); xfer(nbytes[15:8], r); xfer(nbytes[23:16], r); xfer(nbytes[31:24], r);
            #(h); ss_n = 1; #(3*h); #200;
            in_bulk = 1;
            for (k = 0; k < 2*nbytes; k = k + 1) begin
                bb = buffer[k/2]; nb = (k % 2) ? bb[7:4] : bb[3:0];
                {mosi, sck, ss_n, d0} = nb; bclk = 0; #(BH); bclk = 1; #(BH);
            end
            #300;                         // FPGA has left bulk mode; pins still hold the last nibble
            in_bulk = 0;
            #200 {mosi, sck, ss_n, d0} = 4'b0010;   // MCU restores SPI pin functions: CS high, SCK low
            #300;
        end
    endtask

    integer fd, n, i, errs = 0, tests = 0, c;
    reg [31:0] exp;
    reg [31:0] tmp;
    integer bulk_tests = 0;
    initial begin
        if (!$value$plusargs("HALF=%d", HALF)) HALF = 50;
        RDHALF = HALF * 4;
        #100 rst_n = 1; #100;
        // ID register
        h = RDHALF; ss_n = 0; #(3*h); xfer(8'h00, r); xfer(8'h00, r); #(h); ss_n = 1; #(3*h);
        if (r !== 8'hC3) begin $display("FAIL ID = %h", r); errs = errs + 1; end
        fd = $fopen("vectors.txt", "r");
        while (!$feof(fd)) begin
            c = $fscanf(fd, "%d", n);
            if (c == 1) begin
                for (i = 0; i < n; i = i + 1) begin c = $fscanf(fd, "%h", tmp); buffer[i] = tmp[7:0]; end
                c = $fscanf(fd, "%h", exp);
                write_reg(7'h01, 8'h01);                       // INIT
                // one burst: cmd=W|DATA then all bytes
                if (n > 0) begin
                    h = HALF; ss_n = 0; #(3*h); xfer(8'h82, r);
                    for (i = 0; i < n; i = i + 1) xfer(buffer[i], r);
                    #(h); ss_n = 1; #(3*h);
                end
                read_crc;
                tests = tests + 1;
                if (got !== exp || gotlen !== n) begin
                    errs = errs + 1; $display("FAIL n=%0d got=%h exp=%h len=%0d", n, got, exp, gotlen);
                end else $display("ok   n=%-50d crc=%h", n, got);
            end
        end
        // chunked (one CS per byte) accumulate: "123456789" -> CBF43926
        write_reg(7'h01, 8'h01);
        for (i = 0; i < 9; i = i + 1) write_reg(7'h02, "1" + i);
        read_crc; tests = tests + 1;
        if (got !== 32'hCBF43926) begin errs = errs + 1; $display("FAIL chunked %h", got); end
        else $display("ok   chunked 123456789 = %h", got);
        // ---- bulk (4-bit) path over the same vectors ----
        if (!$value$plusargs("BH=%d", BH)) BH = 20;
        $fclose(fd); fd = $fopen("vectors.txt", "r");
        while (!$feof(fd)) begin
            c = $fscanf(fd, "%d", n);
            if (c == 1) begin
                for (i = 0; i < n; i = i + 1) begin c = $fscanf(fd, "%h", tmp); buffer[i] = tmp[7:0]; end
                c = $fscanf(fd, "%h", exp);
                if (n > 0) begin
                    write_reg(7'h01, 8'h01);
                    bulk_send(n);
                    read_crc; tests = tests + 1; bulk_tests = bulk_tests + 1;
                    if (got !== exp || gotlen !== n) begin errs = errs + 1; $display("FAIL bulk n=%0d got=%h exp=%h len=%0d", n, got, exp, gotlen); end
                end
            end
        end
        // bulk then SPI again, accumulating: "1234" via bulk + "56789" via SPI burst
        write_reg(7'h01, 8'h01);
        for (i = 0; i < 4; i = i + 1) buffer[i] = "1" + i;
        bulk_send(4);
        for (i = 4; i < 9; i = i + 1) write_reg(7'h02, "1" + i);
        read_crc; tests = tests + 1;
        if (got !== 32'hCBF43926) begin errs = errs + 1; $display("FAIL bulk+spi %h", got); end
        else $display("ok   bulk(4)+spi(5) 123456789 = %h", got);
        if (contention != 0) begin errs = errs + 1; $display("FAIL FPGA drove MISO during bulk (%0d clks)", contention); end
        $display("bulk vectors: %0d", bulk_tests);
        // INIT in the middle of a stream restarts
        write_reg(7'h02, 8'h55); write_reg(7'h01, 8'h01); read_crc; tests = tests + 1;
        if (got !== 32'h0 || gotlen !== 0) begin errs = errs + 1; $display("FAIL reinit %h", got); end
        $display("RESULT HALF=%0d ns: %0d tests, %0d errors", HALF, tests, errs);
        if (errs == 0) $display("PASS"); else $display("FAILED");
        $finish;
    end
    initial begin #400_000_000; $display("TIMEOUT"); $finish; end
endmodule
