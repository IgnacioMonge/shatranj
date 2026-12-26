; Classic 128K overlay cache (decision 0010): the one map shared by the boot
; capsule that fills it (asm/spectrum/classic_boot.asm), the loader that copies
; from it (ovl_bank_load/ovl_bank_copy) and REVIEW_IO's bank-7 study store.
; Constants only, no atlas input. No include guard: include once per module.
classic_cache_home       EQU 0x10   ; 0x7FFD at rest: ROM 1, bank 0
classic_cache_base       EQU 0xc000 ; slot 0 of each cache bank
classic_cache_slot_size  EQU 2048
classic_cache_bank_slots EQU 7      ; 0xC000..0xF7FF; the IM2 block sits above
classic_cache_end        EQU classic_cache_base + classic_cache_bank_slots * classic_cache_slot_size
; 0x7FFD latches in overlay-id order: ids 0-6 bank 1, 7-13 bank 3,
; 14-20 bank 4, 21-27 bank 6, 28-34 bank 7.
classic_cache_bank1      EQU 0x11
classic_cache_bank3      EQU 0x13
classic_cache_bank4      EQU 0x14
classic_cache_bank6      EQU 0x16
classic_cache_bank7      EQU 0x17
classic_cache_slots      EQU 5 * classic_cache_bank_slots              ; 35
; Tail slots the atlas leaves empty double as caches: all of bank 7
; (ids 28-34) is REVIEW's study store while ovl_atlas_count <= 28.
classic_review_id        EQU classic_cache_slots - classic_cache_bank_slots
classic_review_capacity  EQU classic_cache_bank_slots * classic_cache_slot_size
; Each bank's tail between the slots and the IM2 JUMP (0xF800..0xFDFC)
; holds no overlay: banks 3, 4 and 6 keep one 384-byte piece set each at any
; atlas count. The set's DAT offset high byte is its bank (3, 4, 6).
classic_piece_tail_addr  EQU classic_cache_end
; MENU_CONFIG's cold block (option rows, value lists, BOARD line, marker
; glyphs) runs from the MOVE_LOG/CHAT_LOG arena, dead while Setup runs. It
; follows the third piece set in the DAT. The last read fills bank 7's
; tail, leaving 1061 bytes up to the initial SP while that bank is mapped.
; tools/gen_assets.py and tools/gen_ula_3d_kernel.py read these literals.
classic_menu_cold_dat    EQU 2041
classic_menu_cold_slot   EQU 471
classic_menu_cold_arena  EQU 0x5cb6 ; NETCHESSZX_LOWRAM_MOVE_LOG_ADDR
classic_menu_cold_bank   EQU classic_cache_bank7
classic_menu_cold_addr   EQU classic_piece_tail_addr
