; SpectraNext CX1.2 unpaged XFS I/O helpers, staged into the 198-byte zero tail
; of CX5 ROWS (0x6B56..0x6C1B) in SHATRANJ.DAT (+0x7A00 + 0x336) at 0 B resident
; and 0 B DAT cost. Loaded into main RAM by computer_load_body before any search
; or P5..P10 borrow, and retained until after ovl_spxn_restore_all_borrowed clears
; every borrowed bit on _computer_unload.
INCLUDE "asm/spectrum/computer_spxn_stage.inc"
INCLUDE "cx5_spxn.inc"
INCLUDE "spxn_cpu_io_defs.asm"

ovl_atlas_cx12_first         EQU 5
ovl_atlas_cx12_count         EQU 6
ovl_atlas_fingerprint_offset EQU 124
ovl_atlas_fingerprint_size   EQU 4
ASSERT spxn_rows_end <= spxn_cpu_io_base
ASSERT ((spxn_net_pages ^ (spxn_net_pages + 8)) & 0xff00) == 0

ORG spxn_cpu_io_base

spxn_cpu_io_entry:
    jp spxn_net_load                    ; +0 (0x6B56)

; +3 (0x6B59): Restore borrowed OVL page B (0..5 -> P5..P10), bitmask C (1<<B).
; Verifies 0:SHATRANJ.OVL fingerprint at +124 before copying into SRAM.
; Out: CF=0 ok (bit cleared), CF=1 error (bit kept). Preserves IX, IY, ovl_id.
spxn_ovl_restore_page:
    push bc
osrp_try:
    ld hl, ovl_filename
    call spxn_open_slot0
    jr c, osrp_read_err
    ld hl, ovl_atlas_fingerprint_offset
    ld bc, ovl_atlas_fingerprint_size
    call spxn_seek0_read
    jr c, osrp_read_err
    ld hl, 0xe500
    call ovl_verify_fingerprint
    jr c, osrp_read_err
    pop bc
    push bc
    ld a, b
    add a, a
    ld e, a
    ld d, 0
    ld hl, ovl_atlas_cx12_offsets
    add hl, de
    ld e, (hl)
    inc hl
    ld d, (hl)                          ; DE = file offset in SHATRANJ.OVL
    ld bc, ovl_atlas_cx12_count * 2 - 1
    add hl, bc                          ; HL = &ovl_atlas_cx12_lengths[idx]
    ld c, (hl)
    inc hl
    ld b, (hl)                          ; BC = page length (1..4096)
    ex de, hl
    call spxn_seek0_read                ; seeks E=0:HL, reads BC into 0xE500, preserves BC
    jr c, osrp_read_err
    pop de                              ; D = idx, E = bitmask
    push de
    ld a, d
    add a, ovl_atlas_cx12_first
    ld l, a
    ld h, _spxn_overlay_page_table / 256
    ld a, (hl)
    call spxn_copy_tt_to_page
    call _esx_fclose
    pop bc
    ld a, c
    cpl
    ld hl, computer_ovl_borrowed
    and (hl)                            ; clears CF
    ld (hl), a
    ret
osrp_read_err:
    call spxn_io_retry
    jr nc, osrp_try
    pop bc
    scf
    ret

; Seek to 16-bit offset HL (E=0) and read BC bytes into 0xE500 (preserves BC).
spxn_seek0_read:
    push bc
    ld e, 0
    call _spxn_xfs_fseek24
    pop bc
    ret c
    jp spxn_read_tt

; Stream 8 x 4 KiB chunks of net A (0..5) from 0:SHATRANJ.NET into spxn_net_pages[0..7].
; Marks borrowed OVL pages P5..P8, P10 (0x2F) in computer_ovl_borrowed BEFORE writing
; chunk 3 (first OVL page P5). Out: CF=0 ok, CF=1 error. Preserves IX, IY.
spxn_net_load:
    push af
cnl_try:
    ld hl, spxn_net_filename
    call spxn_open_slot0
    jr c, cnl_retry_err
    pop af
    push af
    srl a                               ; E = slot >> 1, CF = slot & 1
    ld e, a
    ld hl, 0
    rr h                                ; H = (slot & 1) << 7
    call _spxn_xfs_fseek24
    jr c, cnl_retry_err
    ld hl, spxn_net_pages
cnl_chunk:
    push hl
    ld bc, 0x1000
    call spxn_read_tt                   ; returns BC = 0x1000 preserved
    pop hl
    jr c, cnl_retry_err
    ld a, l
    cp (spxn_net_pages + 3) & 0xff      ; chunk 3 (P5): mark P5..P8,P10 before first OVL write
    jr nz, cnl_copy
    ld a, (computer_ovl_borrowed)
    or 0x2f
    ld (computer_ovl_borrowed), a
cnl_copy:
    ld a, (hl)
    inc hl
    push hl
    call spxn_copy_tt_to_page
    pop hl
    ld a, l
    cp (spxn_net_pages + 8) & 0xff
    jr nz, cnl_chunk
    call _esx_fclose
    or a
    jr cnl_exit
cnl_retry_err:
    call spxn_io_retry
    jr nc, cnl_try
    scf
cnl_exit:
    pop bc                              ; discard saved slot AF without altering CF
    ret

spxn_io_retry:
    call _esx_fclose
    jp ovl_spxn_retry_if_space

spxn_net_filename:
    DEFM "SHATRANJ.NET"
    DEFB 0

spxn_cpu_io_end:
ASSERT (spxn_cpu_io_end - spxn_cpu_io_entry) <= spxn_cpu_io_max
ASSERT (spxn_ovl_restore_page - spxn_cpu_io_entry) = spxn_ovl_restore_at
