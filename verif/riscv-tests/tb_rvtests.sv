// riscv-tests testbench. Preloads data memory from +DATA=<file>, then runs until
// the test stores its result to TOHOST (see env/riscv_test.h). Stores in MEM are
// never squashed by a branch flush, so the first one seen is the real result.
`timescale 1ns/1ps
module tb_rvtests;
    logic clk = 0, rst = 1;
    logic [31:0] dbg_pc, dbg_instr, dbg_wb_data; logic [4:0] dbg_rd; logic dbg_reg_we, halt;
    top_wire dut(.clk(clk),.rst(rst),.dbg_pc(dbg_pc),.dbg_instr(dbg_instr),.dbg_rd(dbg_rd),
                 .dbg_reg_we(dbg_reg_we),.dbg_wb_data(dbg_wb_data),.halt(halt));
    always #5 clk = ~clk;

    localparam [31:0] TOHOST = 32'hFFFFFFF0;
    reg [8*512-1:0] dataf;
    integer cyc, maxcyc, k;

    initial begin
        if (!$value$plusargs("MAXCYC=%d", maxcyc)) maxcyc = 100000;
        for (k = 0; k < 256; k = k + 1) dut.meme.memistan[k] = 32'h0;
        if ($value$plusargs("DATA=%s", dataf)) $readmemh(dataf, dut.meme.memistan);
        cyc = 0;
        #20 rst = 0;
    end

    always @(posedge clk) if (!rst) begin
        cyc <= cyc + 1;
        if (dut.mem_MemWrite && dut.mem_alu_res == TOHOST) begin
            if (dut.mem_rd2 == 32'd1) $display("RESULT PASS cyc=%0d", cyc);
            else                      $display("RESULT FAIL test=%0d cyc=%0d", dut.mem_rd2 >> 4, cyc);
            $finish;
        end
        if (cyc >= maxcyc) begin
            $display("RESULT TIMEOUT cyc=%0d if_pc=%08x", cyc, dut.if_pc);
            $finish;
        end
    end
endmodule
