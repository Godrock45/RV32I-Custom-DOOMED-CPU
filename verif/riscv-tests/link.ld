/* Code at 0 (instruction ROM). Data at 0x10000: the 1 KB data memory only decodes
   addr[9:2], so 0x10000 lands on word 0 and a test sees its data where la points. */
OUTPUT_ARCH(riscv)
ENTRY(_start)
SECTIONS {
  . = 0x0;
  .text : { *(.text.init) *(.text) *(.text.*) }
  . = 0x10000;
  .data : { *(.data) *(.data.*) *(.sdata) *(.sdata.*) *(.rodata) *(.rodata.*) *(.bss) *(.sbss) }
}
