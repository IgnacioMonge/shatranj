; Classic 48K divMMC overlay cache (C1): the map shared by the boot capsule
; that fills it (asm/spectrum/classic_boot.asm) and the loader that copies from
; it (ovl_div_load). tools/gen_overlay_atlas.py assigns ovl_div_slots and
; ovl_div_sig_addr; this file holds the port side. Banks 11-14 through the
; CONMEM window at 0x2000; 15 takes the ULA 3D kernel; 5-10 take CX1.0's net and
; its scores, checked before use because the esxDOS 0.8.9 NMI menu can copy the
; RAM over them. Each bank keeps its signature at ovl_div_sig_addr (its own
; port value, then ovl_div_sig_tag) and the NMI bank shadow at 0x3DF9; nothing
; else lives in 0x3DF0-0x3DFF. No include guard: include once per module.
ovl_div_port      EQU 0xe3
ovl_div_port0     EQU 0x80 | 11         ; CONMEM | first cache bank
ovl_div_banks     EQU 4
ovl_div_sig_tag   EQU 'Z'
ovl_div_nmi_bank  EQU 0x3df9
