// Instruction ROM for riscv-tests: same shape as rtl/ROM.sv (16K words, PC[15:2]),
// but loaded from the hex file given by +ROM=<file>. Empty slots are NOPs.
module ROME(input [31:0] PC, output [31:0] IR);
    reg [31:0] m [16383:0];
    reg [8*512-1:0] romf;
    integer k;
    initial begin
        for (k = 0; k < 16384; k = k + 1) m[k] = 32'h00000013;
        if ($value$plusargs("ROM=%s", romf)) $readmemh(romf, m);
    end
    assign IR = m[PC[15:2]];
endmodule
