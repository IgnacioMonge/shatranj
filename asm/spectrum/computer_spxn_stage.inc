; Where the SpectraNext CX5 bridge runs: over ovl_spxn_preload_all, which only
; the boot needs. computer_stage.asm checks the entries against its code.
computer_stage         EQU 0x6e00
computer_stage_end     EQU 0x6f48         ; ovl_spxn_map
computer_unload_at     EQU 3
computer_isr_plain_at  EQU 6
computer_think_isr_at   EQU 9              ; tools/build_cx5.py patches 0x2121 -> 0x6E09
computer_reserve_dyn_at EQU 12             ; reserve 3 unique dyn pages (DI+PAGEIN, E=ovl_total)
computer_im2_entry_at   EQU 0x6e           ; 0x6E6E: main-RAM IM2 target for spxn_vectors (0xAB00 = 0x6E*257)
computer_probe_stage    EQU 0xf400         ; cold-boot probe staged by STUDY into dead TT top

spxn_cpu_io_base        EQU 0x6b56         ; ROWS zero tail (0x6B56..0x6C1B, 198 B, loaded by computer_load)
spxn_cpu_io_max         EQU 198
spxn_net_load_at        EQU 0              ; 0x6B56: stream 8x4 KiB net A (0..5) into spxn_net_pages[0..7]
spxn_ovl_restore_at     EQU 3              ; 0x6B59: restore borrowed OVL page B (0..5), bitmask C

computer_table         EQU 0x6820         ; the overlay loading stage
computer_snapshot      EQU 0x6cf0
computer_result        EQU 0x6cf2
computer_block         EQU 0x6cf4         ; last page copied, 0 = none borrowed (main clears it)
computer_ram_swapped   EQU 0x6cf5         ; 1 = [0x9000..0xAFFF] holds CX5, pages 2..3 hold backup
computer_net_phase     EQU 0x6cf6         ; 0..5 loaded net, 6 <8 pieces, 0xfe fallback, 0xff unset
computer_ovl_borrowed  EQU 0x6cf7         ; bits 0..5 = OVL pages P5..P10 currently borrowed
computer_dyn_count     EQU 0x6cf8         ; 0..3 dynamic RESERVEPAGE slots (strictly < _spectrum_stj_info 0x6CF9)
computer_think_vars    EQU 0xfb00         ; SPXN_THINK_VARS (tools/build_cx5.py)

spxn_net_avail         EQU 0x5bfc         ; 1 = verified CX1.2 active (local or Direct HTTPS); 0 = CX1.0 fallback
spxn_direct_staged     EQU 0x5bfd         ; 1 = Direct HTTPS RAM-staged (/SNXOVL.TMP + /SNXNET.TMP); persists across fallback
computer_dyn_pages     EQU 0x650c         ; 3 B inside idle _mqtt_stream (< DIRECT_PENDING 0x652B)
