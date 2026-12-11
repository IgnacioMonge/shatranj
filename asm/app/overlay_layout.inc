; Overlay context and scratch for every non-loader ASM file, mirrored from
; src/spectrum/lowram_map.h. tools/check_layering.py checks both target
; branches against the header and rejects other copies of these addresses;
; tools/check_lowmem_layout.py ties OVL_SCRATCH to the linked
; _overlay_scratch_base of each target. No include guard: include it once
; per module, as asm/app/player_name_layout.inc.
OVL_CONTEXT EQU 0x5fe0
IFDEF NETCHESSZX_NEXT_BANKING
OVL_SCRATCH EQU 0x3c78
ELSE
OVL_SCRATCH EQU 0x672b
ENDIF
