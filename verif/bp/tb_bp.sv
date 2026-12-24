// Branch-prediction acceptance testbench. Read-only except for one optional ROM patch.
//
// Black box: it never looks inside the predictor, so any predictor design can be tested.
// A shadow valid bit mirrors ID/EX the same way verif/metrics/tb_perf.sv does.
//
// The optional patch rewrites one ROM word once the instruction at +TRIG reaches EX.
// That leaves a stale predictor entry behind, which is what happens for real when a
// bootloader overwrites code the predictor has already seen.
`timescale 1ns/1ps
module tb_bp;
    logic clk = 0, rst = 1;
    logic [31:0] dbg_pc, dbg_instr, dbg_wb_data; logic [4:0] dbg_rd; logic dbg_reg_we, halt;
    top_wire dut(.clk(clk),.rst(rst),.dbg_pc(dbg_pc),.dbg_instr(dbg_instr),.dbg_rd(dbg_rd),
                 .dbg_reg_we(dbg_reg_we),.dbg_wb_data(dbg_wb_data),.halt(halt));
    always #5 clk = ~clk;

    integer HALTPC, TRIG, PIDX, PVAL, MAXCYC;
    integer cyc, flushes, stalls, both, drain, i;
    reg v_ex, done, patched;

    task dump;
        begin
            $display("RESULT cyc=%0d flushes=%0d stalls=%0d both=%0d", cyc, flushes, stalls, both);
            for (i = 0; i < 32; i = i + 1) $display("REG %0d %08x", i, dut.npn.registers[i]);
            for (i = 0; i < 16; i = i + 1) $display("MEM %0d %08x", i, dut.meme.memistan[i]);
        end
    endtask

    initial begin
        if (!$value$plusargs("HALT=%d",   HALTPC)) HALTPC = 0;
        if (!$value$plusargs("TRIG=%d",   TRIG))   TRIG   = -1;
        if (!$value$plusargs("PIDX=%d",   PIDX))   PIDX   = -1;
        if (!$value$plusargs("PVAL=%d",   PVAL))   PVAL   = 0;
        if (!$value$plusargs("MAXCYC=%d", MAXCYC)) MAXCYC = 5000;
        cyc = 0; flushes = 0; stalls = 0; both = 0; drain = 0;
        v_ex = 0; done = 0; patched = 0;
        #20 rst = 0;
    end

    always @(posedge clk) begin
        if (rst) v_ex <= 1'b0;
        else     v_ex <= (!dut.stall && !dut.flush && dut.id_instr != 32'd0);
    end

    always @(posedge clk) if (!rst) begin
        if (v_ex && dut.ex_pc == HALTPC) done = 1;  // first, so the halt loop is not counted
        if (!done) begin
            cyc = cyc + 1;
            if (dut.flush) flushes = flushes + 1;
            if (dut.stall) stalls  = stalls + 1;
            if (dut.flush && dut.stall) both = both + 1;
        end
        if (!patched && PIDX >= 0 && v_ex && dut.ex_pc == TRIG) begin
            dut.dc.m[PIDX] = PVAL;
            patched = 1;
        end
        if (done) begin
            drain = drain + 1;              // let the last writebacks retire
            if (drain == 6) begin dump; $finish; end
        end
        if (cyc > MAXCYC) begin $display("TIMEOUT"); dump; $finish; end
    end
endmodule
