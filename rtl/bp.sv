// *** NEW FILE (branch predictor) -- every line in this file is new ***
//
// Branch target buffer with 2-bit counters, direct mapped, 2^IDX entries.
// Lookup is combinational on if_pc (the ROM reads async, so the guess has to be ready
// in the same cycle). Training comes from EX on the clock.
// Only valid[] is reset, so tag/target/ctr can map to LUT RAM. Same lesson as the
// register-file reset in docs/METRICS.md 4.3.
module bp #(parameter IDX=6)(
    input clk,
    input rst,
    // IF: lookup
    input [31:0] if_pc,
    output logic pred_taken,
    output logic [31:0] pred_target,
    // EX: training
    input [31:0] ex_pc,
    input ex_is_bj,              // EX holds a branch or jump
    input ex_taken,              // it actually went
    input [31:0] ex_target,      // where it actually went
    input ex_pred_taken          // what we guessed for it back in IF
);
localparam N=1<<IDX;
localparam TW=30-IDX;

logic [N-1:0] valid;
logic [TW-1:0] tag[N-1:0];
logic [29:0] target[N-1:0];
logic [1:0] ctr[N-1:0];

logic [IDX-1:0] ri,wi;
logic [TW-1:0] rt,wt;
logic ex_hit;
assign ri=if_pc[IDX+1:2];
assign rt=if_pc[31:IDX+2];
assign wi=ex_pc[IDX+1:2];
assign wt=ex_pc[31:IDX+2];

always_comb begin
    pred_taken=valid[ri]&&tag[ri]==rt&&ctr[ri][1];
    pred_target={target[ri],2'b00};
end

assign ex_hit=valid[wi]&&tag[wi]==wt;

always_ff @(posedge clk) begin
    if(rst)
        valid<='0;
    else if(ex_is_bj&&ex_taken)
        valid[wi]<=1'b1;             // allocate on the first taken pass
    else if(!ex_is_bj&&ex_pred_taken)
        valid[wi]<=1'b0;             // entry hit on a non-branch (stale code): drop it
end

// Bubbles have Branch=Jump=0 and pred_taken=0, so they never get here.
always_ff @(posedge clk) begin
    if(ex_is_bj) begin
        if(!ex_hit) begin
            if(ex_taken) begin
                tag[wi]<=wt;
                target[wi]<=ex_target[31:2];
                ctr[wi]<=2'b10;      // weakly taken
            end
        end else begin
            if(ex_taken) begin
                target[wi]<=ex_target[31:2];
                if(ctr[wi]!=2'b11) ctr[wi]<=ctr[wi]+2'b01;
            end else begin
                if(ctr[wi]!=2'b00) ctr[wi]<=ctr[wi]-2'b01;
            end
        end
    end
end

endmodule
