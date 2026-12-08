// crc32_core.v - byte-parallel CRC-32 (IEEE 802.3 / zlib / PKZIP)
// Reflected, poly 0x04C11DB7 (0xEDB88320 reversed), init 0xFFFFFFFF, xorout 0xFFFFFFFF.
// One byte is consumed per clock when `en` is high.
module crc32_core (
    input             clk,
    input             rst_n,
    input             init,       // load 0xFFFFFFFF (priority over en)
    input             en,         // consume `data` this cycle
    input       [7:0] data,
    output      [31:0] crc        // final value (already inverted)
);
    reg [31:0] state;

    function [31:0] step8;
        input [31:0] c;
        input [7:0]  d;
        integer i;
        reg [31:0] x;
        begin
            x = c ^ {24'b0, d};
            for (i = 0; i < 8; i = i + 1)
                x = x[0] ? ((x >> 1) ^ 32'hEDB88320) : (x >> 1);
            step8 = x;
        end
    endfunction

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n)       state <= 32'hFFFFFFFF;
        else if (init)    state <= 32'hFFFFFFFF;
        else if (en)      state <= step8(state, data);
    end

    assign crc = ~state;
endmodule
