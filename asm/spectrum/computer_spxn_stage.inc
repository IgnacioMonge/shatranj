; Where the SpectraNext CX5 bridge runs: over ovl_spxn_preload_all, which only
; the boot needs. computer_stage.asm checks the entries against its code.
computer_stage         EQU 0x6e00
computer_stage_end     EQU 0x6f48         ; ovl_spxn_map
computer_unload_at     EQU 3
computer_isr_plain_at  EQU 6
computer_think_isr_at  EQU 9              ; tools/build_cx5.py patches 0x2121 -> 0x6E09

computer_table         EQU 0x6820         ; the overlay loading stage
computer_snapshot      EQU 0x6cf0
computer_result        EQU 0x6cf2
computer_block         EQU 0x6cf4         ; last page copied, 0 = none borrowed (main clears it)
computer_ram_swapped   EQU 0x6cf5         ; 1 = [0x9000..0xAFFF] holds CX5, pages 2..3 hold backup
computer_think_vars    EQU 0xfb00         ; SPXN_THINK_VARS (tools/build_cx5.py)
