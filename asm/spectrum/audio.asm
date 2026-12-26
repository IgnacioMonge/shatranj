; Audio cues: short AY motifs for the network events a player waiting on the
; opponent may miss (Classic, Next and SpectraNext).
;
; Each note is one AY channel A strike with a one-shot decay envelope
; (shape \___), so the chip silences every note by itself: a cue never
; sustains, however long the CPU stays away (SD I/O, overlay loads, DI
; renders). The note after it plays when FRAMES (0x5C78) reaches its due
; frame: _spectrum_audio_step runs from spectrum_app_tick and from
; spectrum_frame_wait, so the game loop and the waits in overlays (MQTT
; connect, DIRECT listen) both keep time, and calling it twice in one frame
; changes nothing. A loop that blocks 32 frames or more past a note drops
; the rest of the cue rather than play it out of place.
;
; A Classic build on a 48K (_spectrum_classic_128k = 0, which a 128K
; locked in 48 BASIC also reads) writes no AY register and beeps each note
; instead: about 25 ms of square wave on the speaker at the note's pitch
; (half period near 16 * period T states), interrupts on, the border black
; and the speaker low after. The next note is timed before the beep, so
; the rhythm holds. The CPU spends those 25 ms in the beep; the divMMC UART
; holds its byte and raises RTS until it is read, as it does through an
; esxDOS call. SpectraNext keeps its host in 48K mode and pages nothing at
; 0x7FFD, so each cue asks the AY itself: R11 written 0x55, then 0xAA, must
; read back through 0xFFFD, which a 48K's floating bus does not do. Without
; an AY it beeps as the Classic 48K does. The Next always has an AY. No UART
; backend here drives the AY's
; I/O port A (uartzx's ay_core expects R14 latched and owns the mixer):
; adding one means dropping these cues. tools/audio_sampler.py renders this
; table to WAV and tests/tools/test_audio_cues.py checks its shape.

; Hosts that may lack the AY beep instead (audio_beep).
IFDEF NETCHESSZX_CLASSIC_BOOT
DEFINE AUDIO_BEEPER
ENDIF
IFDEF NETCHESSZX_SPECTRANEXT
DEFINE AUDIO_BEEPER
ENDIF

SECTION code_user

PUBLIC _spectrum_audio_cue
PUBLIC _spectrum_audio_step
EXTERN _netchesszx_audio_mute
IFDEF NETCHESSZX_CLASSIC_BOOT
EXTERN _spectrum_classic_128k
ENDIF

; Tone A only; noise and tones B/C off; I/O ports A and B left as outputs,
; as the 128K ROM sets them for its RS232/keypad lines.
audio_ay_mixer EQU 0xfe
audio_ay_volume_envelope EQU 0x10

; L = cue (AUDIO_CUE_* in src/spectrum/platform/audio.h). Plays its first
; note now; _spectrum_audio_step plays the rest. AUDIO OFF: nothing.
; Destroys AF, BC, DE and HL.
_spectrum_audio_cue:
    ld a, (_netchesszx_audio_mute)
    or a
    ret nz
    ld h, a
    ld de, audio_cue_offsets
    add hl, de
    ld e, (hl)
    ld d, a
    ld hl, audio_cues
    add hl, de
IFDEF AUDIO_BEEPER
IFDEF NETCHESSZX_SPECTRANEXT
    call audio_probe_ay
ELSE
    ld a, (_spectrum_classic_128k)
    or a
ENDIF
    jr nz, audio_cue_ay
    inc hl                              ; 48K: no AY, skip the envelope
    jr audio_note
audio_cue_ay:
ENDIF
    ld a, 7
    ld e, audio_ay_mixer
    call audio_reg
    inc a                               ; 8: volume A follows the envelope
    ld e, audio_ay_volume_envelope
    call audio_reg
    ld a, 11
    call audio_reg_zero                 ; envelope period, fine
    inc a                               ; 12: coarse, decay = E * 37 ms
    ld e, (hl)
    inc hl
    call audio_reg
    jr audio_note

; Plays the next note once FRAMES reaches its due frame.
; Destroys AF, BC, DE and HL.
_spectrum_audio_step:
    ld hl, (audio_next)
    ld a, h
    or a
    ret z                               ; no cue playing
    ld a, (_netchesszx_audio_mute)
    or a
    jr nz, audio_idle                   ; muted mid-cue: drop the rest
    ld a, (audio_due)
    ld b, a
    ld a, (0x5c78)
    sub b                               ; frames past due, mod 256
    add a, 16                           ; due at most 15 frames ahead: 1..15
    cp 16
    ret c
    cp 16 + 32
    jr nc, audio_idle                   ; 32+ frames late: drop the rest
; HL = note word: tone period in bits 0-11, frames to the next note in
; bits 12-15 (0: the cue's last note).
audio_note:
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
IFDEF AUDIO_BEEPER
IFDEF NETCHESSZX_SPECTRANEXT
    ld a, (audio_ay)
ELSE
    ld a, (_spectrum_classic_128k)
ENDIF
    or a
    jr nz, audio_note_ay                ; 128K, +2, +2A/+3: the AY
    call audio_note_gap                 ; 48K: time the next note, then
    jr audio_beep                       ; beep this one on the speaker
audio_note_ay:
ENDIF
    xor a
    call audio_reg                      ; tone A, fine
    ld a, d
    and 0x0f
    ld e, a
    ld a, 1
    call audio_reg                      ; tone A, coarse
    ld a, 13                            ; shape \___ (0) restarts the decay
    call audio_reg_zero
audio_note_gap:
    ld a, d
    rrca
    rrca
    rrca
    rrca
    and 0x0f
    jr z, audio_idle                    ; the cue's last note
    ld b, a
    ld a, (0x5c78)
    add a, b
    ld (audio_due), a                   ; keeps DE for the 48K beep
    jr audio_store
audio_idle:
    ld h, 0                             ; no code below 0x100: H = 0 is idle
audio_store:
    ld (audio_next), hl
    ret

audio_reg_zero:
    ld e, 0
; A = register, E = value; keeps A. Destroys BC.
audio_reg:
    ld bc, 0xfffd
    out (c), a
    ld b, 0xbf
    out (c), e
    ret

IFDEF AUDIO_BEEPER
AUDIO_BEEP_UNITS EQU 87500 / 32         ; 25 ms at 3.5 MHz, in 32 T steps

; DE = note word. Beeps it on a 48K: each half period waits period / 2 - 1
; steps of 32 T plus 48 T of loop, about 16 * period T states. Destroys
; AF, BC, DE and HL.
audio_beep:
    ld a, d
    rra                                 ; period bit 8 into carry
    ld a, e
    rra                                 ; period / 2 (periods < 512)
    ld e, a                             ; 32 T steps a half period takes
    dec a                               ; less the loop's own 48 T
    ld c, a
    ld d, 0
    ld hl, AUDIO_BEEP_UNITS
    xor a                               ; border black, speaker low
audio_beep_flip:
    xor 0x10                            ; speaker
    out (0xfe), a
    ld b, c
audio_beep_wait:
    inc hl
    dec hl
    cp (hl)
    djnz audio_beep_wait                ; 32 T a step
    and a
    sbc hl, de
    jr nc, audio_beep_flip
    xor a
    out (0xfe), a                       ; speaker low
    ret
ENDIF

IFDEF NETCHESSZX_SPECTRANEXT
; Writes 0x55, then 0xAA, to R11 (envelope period, fine: all eight bits read
; back) and reads each back through 0xFFFD; the cue zeroes R11 after. Returns
; A = 0xFF and NZ with an AY, else A = 0 and Z, and keeps A in audio_ay for
; the cue's later notes. Keeps HL; destroys BC and DE.
audio_probe_ay:
    ld a, 11
    ld e, 0x55
    call audio_reg
    ld b, 0xff
    in d, (c)
    ld e, 0xaa
    call audio_reg
    ld b, 0xff
    in a, (c)
    xor e
    ld e, a
    ld a, d
    xor 0x55
    or e                                ; 0: both values read back
    sub 1
    sbc a, a                            ; 0xFF: an AY
    ld (audio_ay), a
    ret
ENDIF

; Tone periods for a 1.7734 MHz AY (128K; the Next's 1.75 MHz is 1% flat):
; period = clock / (16 * Hz).
AUDIO_E4 EQU 336
AUDIO_A4 EQU 252
AUDIO_C5 EQU 212
AUDIO_E5 EQU 168
AUDIO_G5 EQU 141
AUDIO_A5 EQU 126
AUDIO_C6 EQU 106

; Cue offsets from audio_cues, in AUDIO_CUE_* order: MOVE and CHECK match
; the board's check states 0 and 1.
audio_cue_offsets:
    DEFB audio_cue_move - audio_cues
    DEFB audio_cue_check - audio_cues
    DEFB audio_cue_mate - audio_cues
    DEFB audio_cue_end - audio_cues
    DEFB audio_cue_offer - audio_cues
    DEFB audio_cue_chat - audio_cues
    DEFB audio_cue_connect - audio_cues
    DEFB audio_cue_lost - audio_cues
    DEFB audio_cue_error - audio_cues
audio_cue_offsets_end:

; Each cue: envelope coarse period, then its note words.
audio_cues:
audio_cue_move:                         ; opponent moved: rising fifth
    DEFB 5
    DEFW AUDIO_C5 | (3 << 12), AUDIO_G5
audio_cue_check:                        ; in check: two short taps
    DEFB 3
    DEFW AUDIO_A5 | (4 << 12), AUDIO_A5
audio_cue_mate:                         ; checkmate: arpeggio up
    DEFB 10
    DEFW AUDIO_C5 | (4 << 12), AUDIO_E5 | (4 << 12), AUDIO_G5 | (4 << 12), AUDIO_C6
audio_cue_end:                          ; draw, resignation, stalemate: down
    DEFB 10
    DEFW AUDIO_G5 | (6 << 12), AUDIO_E5 | (6 << 12), AUDIO_C5
audio_cue_offer:                        ; Y/N request: rising fourth
    DEFB 6
    DEFW AUDIO_E5 | (5 << 12), AUDIO_A5
audio_cue_chat:                         ; chat line: one short blip
    DEFB 3
    DEFW AUDIO_C6
audio_cue_connect:                      ; opponent in, link back: triad up
    DEFB 6
    DEFW AUDIO_C5 | (3 << 12), AUDIO_E5 | (3 << 12), AUDIO_G5
audio_cue_lost:                         ; link lost: falling minor
    DEFB 8
    DEFW AUDIO_E5 | (5 << 12), AUDIO_C5 | (5 << 12), AUDIO_A4
audio_cue_error:                        ; move refused (NACK): octave drop
    DEFB 4
    DEFW AUDIO_E5 | (3 << 12), AUDIO_E4
audio_cues_end:
ASSERT audio_cues_end - audio_cues < 256
ASSERT audio_cue_offsets_end - audio_cue_offsets = 9

IFDEF NETCHESSZX_SPECTRANEXT
; SpectraNext's bss_user is capped below the XFS state at 0x5B50
; (asm/spectrum/screen.asm): this state stays in resident data there.
SECTION data_user
audio_next: DEFW 0                      ; next note word; high byte 0 = idle
audio_due: DEFB 0                       ; FRAMES low byte when it plays
audio_ay: DEFB 0                        ; 0xFF: the cue's probe found an AY
ELSE
SECTION bss_user
audio_next: DEFS 2                      ; next note word; high byte 0 = idle
audio_due: DEFS 1                       ; FRAMES low byte when it plays
ENDIF
SECTION code_user
