// Stand-in for riscv-tests' env/p/riscv_test.h, sized for this core.
// The real one sets up CSRs, trap vectors and privilege modes, which this core doesn't have.
// Here a test just starts at address 0 and reports by storing to TOHOST:
//   pass  -> stores 1
//   fail  -> stores (failing test number << 4) | 0xF, which can never equal 1
// The testbench watches the MEM stage for a store to TOHOST and stops the sim.
#ifndef _ENV_DOOMED_H
#define _ENV_DOOMED_H

#define TOHOST 0xFFFFFFF0
#define TESTNUM gp

#define RVTEST_RV64U .macro init; .endm
#define RVTEST_RV32U .macro init; .endm

#define RVTEST_CODE_BEGIN .text; .globl _start; _start:
#define RVTEST_CODE_END   1: j 1b

#define RVTEST_PASS li a0, 1; li t5, TOHOST; sw a0, 0(t5); 1: j 1b
#define RVTEST_FAIL slli a0, TESTNUM, 4; ori a0, a0, 0xF; li t5, TOHOST; sw a0, 0(t5); 1: j 1b

#define RVTEST_DATA_BEGIN .data; .align 4
#define RVTEST_DATA_END

#endif
