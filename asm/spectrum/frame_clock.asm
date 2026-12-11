; Classic owns its frame interrupt in resident RAM. DivMMC can replace the
; ROM at 0x0038 during esxDOS calls, so ROM IM1 cannot keep FRAMES moving.
; In IM 2 the Z80 reads the ISR pointer at I*256 + the byte on the data bus.
; The bus byte is not guaranteed to be 0xff, so the 257-byte table at
; 0xfe00..0xff00 is filled with 0xfd: any bus byte yields pointer 0xfdfd, where
; a JP to the resident ISR lives. All of it sits outside the ULA snow range.
; The CRT stack starts right below that JP (REGISTER_SP=0xfdfc).
; tools/check_lowmem_layout.py verifies the linked reservation addresses.

SECTION code_user

frame_clock_vector_page EQU 0xfe
frame_clock_vector_offset EQU 0xff
frame_clock_vector_pointer EQU 0xfeff
frame_clock_vector_table EQU 0xfe00
frame_clock_vector_fill EQU 0xfd
frame_clock_vector_jump EQU 0xfdfd
frame_clock_frames EQU 0x5c78

IFNDEF NETCHESSZX_NEXT_BANKING
IFNDEF NETCHESSZX_SPECTRANEXT

IFNDEF NETCHESSZX_CLASSIC_BOOT
    PUBLIC _spectrum_frame_clock_init

; Destroys AF, BC, DE and HL.
_spectrum_frame_clock_init:
    di
    ld hl, frame_clock_vector_table
    ld de, frame_clock_vector_table + 1
    ld bc, 256
    ld (hl), frame_clock_vector_fill
    ldir
    ld a, 0xc3                          ; JP nn
    ld (frame_clock_vector_jump), a
    ld hl, frame_clock_isr
    ld (frame_clock_vector_jump + 1), hl
    ld a, frame_clock_vector_page
    ld i, a
    im 2
    ei
    ret
ASSERT frame_clock_vector_jump = frame_clock_vector_fill * 0x0101
ASSERT frame_clock_vector_fill = frame_clock_vector_page - 1
ASSERT frame_clock_vector_pointer = frame_clock_vector_table + frame_clock_vector_offset
ELSE
    PUBLIC frame_clock_isr
ENDIF

frame_clock_isr:
    push hl
    ld hl, (frame_clock_frames)
    inc hl
    ld (frame_clock_frames), hl
    pop hl
    ei
    reti

ENDIF
ENDIF
