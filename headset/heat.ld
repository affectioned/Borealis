SECTIONS {
  . = 0x004425A0;
  .text : { KEEP(*(.limits)) *(.text*) *(.rodata*) }
  /DISCARD/ : { *(.ARM*) *(.comment) *(.note*) }
  .data : { *(.data*) *(.bss*) }
  ASSERT(SIZEOF(.data) == 0, "no memory of its own")
}
