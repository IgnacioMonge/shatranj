; The 3D slot holds length, checksum, alignment padding and a ZX0 stream.
; HELP and the CPU loader seek in multiples of 256 bytes.
C3D_CLASSIC_DAT_OFFSET EQU 5376
C3D_CLASSIC_STORED     EQU 3840
classic_help_dat       EQU C3D_CLASSIC_DAT_OFFSET + C3D_CLASSIC_STORED
classic_cpu_dat        EQU classic_help_dat + 3072
classic_book_code_size EQU 786
classic_net_match_size EQU 40
classic_dat_fp_offset  EQU 677
classic_upd_dat        EQU 0x8300
classic_upd_slot       EQU 9472
classic_net_cfg_dat    EQU classic_upd_dat + classic_upd_slot
classic_net_cfg        EQU 0x3e00
classic_net_cfg_size   EQU 512
