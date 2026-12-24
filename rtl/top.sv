module top_wire(
    input clk,
    input rst,
    //debug assist
    output logic [31:0] dbg_pc,
    output logic [31:0] dbg_instr,
    output logic dbg_reg_we,
    output logic [4:0] dbg_rd,
    output logic [31:0] dbg_wb_data,
    output logic halt
    );


    logic flush, stall;
    logic [1:0]  fwd_a, fwd_b;
    logic [31:0] fwd_rd1, fwd_rd2;

    // Fetch
    logic [31:0] if_pc,if_pc_plus4,if_instr,next_pc;

    // IF/ID
    logic [31:0]id_pc,id_pc_plus4,id_instr;

    // ID
    logic[6:0] id_opcode, id_funct7;
    logic[2:0] id_funct3;
    logic[4:0] id_rs1,id_rs2,id_rd;
    logic[31:0]id_imm,id_rd1,id_rd2;
    logic id_RegWrite,id_AluSrc,id_AluSrcA,id_MemRead,id_MemWrite,id_MemToReg,id_Branch,id_Jump;
    logic [3:0] id_AluCtrl;

    // ID/EX
    logic [31:0] ex_pc, ex_pc_plus4, ex_rd1, ex_rd2, ex_imm;
    logic [4:0] ex_rs1, ex_rs2, ex_rd;
    logic [2:0] ex_funct3;
    logic [3:0] ex_AluCtrl;
    logic ex_RegWrite, ex_AluSrc, ex_AluSrcA, ex_MemRead, ex_MemWrite, ex_MemToReg, ex_Branch, ex_Jump;
    logic [31:0] ex_opA,ex_opB,ex_alu_res;
    logic ex_cmp;

    // EX/MEM
    logic [31:0] mem_alu_res, mem_rd2, mem_pc_plus4, mem_dat, mem_load_data;
    logic [4:0] mem_rd;
    logic [2:0] mem_funct3;
    logic mem_RegWrite, mem_MemRead, mem_MemWrite, mem_MemToReg, mem_Jump;

    // MEM/WB

    logic [31:0] wb_alu_res, wb_load_data, wb_pc_plus4, wb_data;
    logic [4:0] wb_rd;
    logic wb_RegWrite, wb_MemToReg, wb_Jump;

    // branch prediction                                        // ***
    logic if_pred_taken, id_pred_taken, ex_pred_taken;          // ***
    logic [31:0] if_pred_target, id_pred_target, ex_pred_target;// ***
    logic ex_taken, mispredict;                                 // ***
    logic [31:0] ex_target;                                     // ***
    logic id_target_ok, ex_target_ok;                           // *** target checked in ID, not EX








    PrgCo ad(.clk(clk),.rst(rst),.pc_en(~stall|flush),.next_pc(next_pc),.pc(if_pc));   // *** was .pc_en(~stall): a redirect must win over a stall
    bp bpu(.clk(clk),.rst(rst),.if_pc(if_pc),.pred_taken(if_pred_taken),.pred_target(if_pred_target),      // ***
           .ex_pc(ex_pc),.ex_is_bj(ex_Branch^ex_Jump),.ex_taken(ex_taken),.ex_target(ex_target),.ex_pred_taken(ex_pred_taken)); // *** ^ not |: branch (10) and JAL (01) train, JALR (11) never does
    ROME dc(.PC(if_pc),.IR(if_instr));
    decoder tnt(.instruction(id_instr),.opcode(id_opcode),.imm(id_imm),.rd(id_rd),.rs1(id_rs1),.rs2(id_rs2),.funct7(id_funct7),.funct3(id_funct3));
    control pnp(.Opcode(id_opcode),.funct3(id_funct3),.funct7(id_funct7),.RegWrite(id_RegWrite),.AluSrc(id_AluSrc),.MemRead(id_MemRead),.MemWrite(id_MemWrite),.AluCtrl(id_AluCtrl),.Branch(id_Branch),.Jump(id_Jump),.AluSrcA(id_AluSrcA),.MemToReg(id_MemToReg));
    registers npn(.clk(clk),.rst(rst),.we(wb_RegWrite),.rs1(id_rs1),.rs2(id_rs2),.rd(wb_rd),.wd(wb_data),.rd1(id_rd1),.rd2(id_rd2));
    comparator mph(.OpA(fwd_rd1),.OpB(fwd_rd2),.funct3(ex_funct3),.cmp(ex_cmp));
    ALU tsmc(.OpA(ex_opA),.OpB(ex_opB),.ALUCtrl(ex_AluCtrl),.Res(ex_alu_res));
    memory meme(.clk(clk),.addr(mem_alu_res),.dat(mem_rd2),.funct3(mem_funct3),.write_ena(mem_MemWrite),.mem_dat(mem_dat));
    load_extend ext(.mem_dat(mem_dat),.addr_lo(mem_alu_res[1:0]),.funct3(mem_funct3),.load_data(mem_load_data));
    hazard hz(.ex_MemRead(ex_MemRead),.ex_rd(ex_rd),.id_rs1(id_rs1),.id_rs2(id_rs2),.stall(stall));
    forward fwd(.ex_rs1(ex_rs1),.ex_rs2(ex_rs2),.mem_rd(mem_rd),.wb_rd(wb_rd),.mem_RegWrite(mem_RegWrite),.wb_RegWrite(wb_RegWrite),.fwd_a(fwd_a),.fwd_b(fwd_b));





    //transitions
    assign if_pc_plus4 = if_pc + 32'd4;
    // branch/JAL target is pc+imm, known here in ID. JALR's comes from a register, so never "ok". // ***
    assign id_target_ok=!(id_Branch&id_Jump)&&((id_pc+id_imm)==id_pred_target);                // ***
    // IF/ID
    always_ff @(posedge clk) begin
        if(rst||flush) begin
            id_pc<=0;
            id_pc_plus4<=0;
            id_instr<=0;
            id_pred_taken<=0;           // ***
            id_pred_target<=0;          // ***
        end else if(!stall) begin
            id_pc<=if_pc;
            id_pc_plus4<=if_pc_plus4;
            id_instr<=if_instr;
            id_pred_taken<=if_pred_taken;   // ***
            id_pred_target<=if_pred_target; // ***
    end
    end

    // ID/EX
    always_ff @(posedge clk) begin
        if(rst||flush||stall) begin
            ex_pc<=0;ex_pc_plus4<=0;ex_rd1<=0;ex_rd2<=0;ex_imm<=0;ex_rs1<=0;
            ex_rs2<=0;ex_rd<=0;ex_funct3<=0;ex_AluCtrl<=0;ex_RegWrite<=0;
            ex_AluSrc<=0;ex_AluSrcA<=0;ex_MemRead<=0;ex_MemWrite<=0; ex_MemToReg<=0;
            ex_Branch<=0;ex_Jump<=0;
            ex_pred_taken<=0; ex_pred_target<=0;    // ***
            ex_target_ok<=0;                        // ***
        end
        else begin
            ex_pc<=id_pc;    ex_pc_plus4<=id_pc_plus4;
            ex_rd1<=id_rd1;  ex_rd2<=id_rd2;    ex_imm<=id_imm;
            ex_rs1<=id_rs1;  ex_rs2<=id_rs2;    ex_rd<=id_rd;
            ex_funct3<=id_funct3;  ex_AluCtrl<=id_AluCtrl;
            ex_RegWrite<=id_RegWrite;   ex_AluSrc<=id_AluSrc;
            ex_AluSrcA<=id_AluSrcA; ex_MemRead<=id_MemRead;
            ex_MemWrite<=id_MemWrite;   ex_MemToReg<=id_MemToReg;
            ex_Branch<=id_Branch;   ex_Jump<=id_Jump;
            ex_pred_taken<=id_pred_taken;   ex_pred_target<=id_pred_target;    // ***
            ex_target_ok<=id_target_ok;                                         // ***
        end
        end

        always_comb begin
            case(fwd_a)
                2'b01:   fwd_rd1 = mem_alu_res;   // from EX/MEM
                2'b10:   fwd_rd1 = wb_data;       // from MEM/WB (mux output, not wb_alu_res)
                default: fwd_rd1 = ex_rd1;
            endcase
            case(fwd_b)
                2'b01:   fwd_rd2 = mem_alu_res;
                2'b10:   fwd_rd2 = wb_data;
                default: fwd_rd2 = ex_rd2;
            endcase
        end

        assign ex_opA=ex_AluSrcA?ex_pc:fwd_rd1;
        assign ex_opB=ex_AluSrc?ex_imm:fwd_rd2;
        

        // *** OLD next-PC and flush, replaced by the predictor version below. Delete once you're happy.
        // always_comb begin
        //     unique case({ex_Branch,ex_Jump})
        //         2'b01:
        //             next_pc=ex_alu_res;
        //         2'b10:
        //             next_pc=ex_cmp?ex_alu_res:if_pc_plus4;
        //         2'b11:
        //             next_pc=ex_alu_res&~32'd1;
        //         default:
        //             next_pc=if_pc_plus4;
        //     endcase
        // end
        //
        // always_comb begin
        //     unique case({ex_Branch,ex_Jump})
        //         2'b01:
        //             flush=1'b1;
        //         2'b10:
        //             flush=ex_cmp;
        //         2'b11:
        //             flush=1'b1;
        //         default:
        //             flush=1'b0;
        //     endcase
        // end

        // what actually happened in EX                                                 // ***
        assign ex_taken=ex_Jump|(ex_Branch&ex_cmp);                                     // ***
        assign ex_target=(ex_Branch&ex_Jump)?(ex_alu_res&~32'd1):ex_alu_res;            // *** JALR clears bit 0
        // wrong direction, or right direction to the wrong place (JALR, stale entry)   // ***
        // *** was (ex_taken!=ex_pred_taken)||(ex_taken&&ex_target!=ex_pred_target): that 32-bit compare after the ALU cost 32% Fmax
        assign mispredict=(ex_taken!=ex_pred_taken)||(ex_taken&&!ex_target_ok);             // ***
        assign flush=mispredict;                                                        // *** flush now means "guessed wrong", not "taken"

        always_comb begin                                                               // ***
            if(mispredict)                                                              // ***
                next_pc=ex_taken?ex_target:ex_pc_plus4;                                 // *** not if_pc_plus4: fetch already moved past the branch
            else                                                                        // ***
                next_pc=if_pred_taken?if_pred_target:if_pc_plus4;                       // ***
        end                                                                             // ***


        // -----EX/MEM-----
        always_ff @(posedge clk)begin
            if(rst)begin
                mem_alu_res<=0;  mem_rd2<=0;   mem_pc_plus4<=0;
                mem_rd<=0;       mem_funct3<=0; mem_RegWrite<=0;
                mem_MemRead<=0;  mem_MemToReg<=0; mem_Jump<=0; mem_MemWrite<=0;

            end 
            else begin
                mem_alu_res<=ex_alu_res;   mem_rd2 <=fwd_rd2;
                mem_pc_plus4<=ex_pc_plus4;  mem_rd<=ex_rd;  mem_MemRead<=ex_MemRead;
                mem_funct3<=ex_funct3;  mem_RegWrite<=ex_RegWrite; mem_MemWrite<=ex_MemWrite;
                mem_MemToReg<=ex_MemToReg; mem_Jump<=ex_Jump;
            end
        end
        // -----MEM/WB-----
        always_ff @(posedge clk)begin
            if(rst)begin
                wb_alu_res<=0; wb_load_data<=0;  wb_pc_plus4<=0;
                wb_rd<=0; wb_RegWrite<=0;  wb_MemToReg<=0; wb_Jump<=0;
            end
            else begin
                wb_alu_res<=mem_alu_res;    wb_load_data<=mem_load_data;
                wb_pc_plus4<=mem_pc_plus4;  wb_rd<=mem_rd;
                wb_RegWrite<=mem_RegWrite; wb_MemToReg<=mem_MemToReg;
                wb_Jump<=mem_Jump;
            end
        end

        // -----WB-----
        assign wb_data=(wb_MemToReg)?wb_load_data:wb_Jump?wb_pc_plus4:wb_alu_res;
    


    //debug assignments
    assign dbg_pc      = 0;
    assign dbg_instr   = 0;
    assign dbg_reg_we  = 0;
    assign dbg_rd      = 0;
    assign dbg_wb_data = 0;
    assign halt        = 0;



endmodule