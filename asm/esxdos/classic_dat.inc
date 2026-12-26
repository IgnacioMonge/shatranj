; The 3D slot holds length, checksum, alignment padding and a ZX0 stream.
; HELP and the CPU loader seek in multiples of 256 bytes.
C3D_CLASSIC_DAT_OFFSET EQU 5376
C3D_CLASSIC_STORED     EQU 3840
classic_help_dat       EQU C3D_CLASSIC_DAT_OFFSET + C3D_CLASSIC_STORED
classic_cpu_dat        EQU classic_help_dat + 3072
classic_book_code_size EQU 786
