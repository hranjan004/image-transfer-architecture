ENTRY(_start)
MEMORY { ram (rwx) : ORIGIN = 0x00000000, LENGTH = 0x3000 }
SECTIONS {
  .text : { KEEP(*(.text.start)) *(.text*) *(.rodata*) *(.srodata*) } > ram
  .data : { . = ALIGN(4); *(.data*) *(.sdata*) } > ram
  .bss : { . = ALIGN(4); _bss_start = .; *(.bss*) *(.sbss*) *(COMMON) . = ALIGN(4); _bss_end = .; } > ram
  _stack_top = ORIGIN(ram) + LENGTH(ram);
  ASSERT(_bss_end + 0x400 <= _stack_top, "less than 1 KiB left for the stack")
  /DISCARD/ : { *(.comment) *(.riscv.attributes) *(.note*) *(.eh_frame*) }
}
