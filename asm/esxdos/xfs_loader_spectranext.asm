; Resident Spectranext XFS seam: the opens, read, close and seek the overlay/DAT
; loader needs. The overlays link against it and bring only the other driver
; entries they call (tools/gen_xfs_overlay_adapters.py), so the labels without
; underscore keep the names and contracts of the driver's lib/xfs_compat.
;
; The loader keeps SHATRANJ.DAT open for the whole session (_spxn_dat_id =
; fd+1) so a direct HTTP(S) launch downloads it once. A read-only borrow of
; that descriptor is an ordinary active FILE whose fd matches the id: the
; close detaches it instead of issuing VCLOSE. Borrows live only between
; _spxn_dat_bind and the caller's close; release (startup failure, fatal) is
; the only VCLOSE.

SECTION code_user

PUBLIC _esx_fopen
PUBLIC _esx_fread
PUBLIC _esx_fclose
PUBLIC _spxn_xfs_fseek
PUBLIC _spxn_xfs_fseek24
PUBLIC _spxn_xfs_open_here
PUBLIC _spxn_xfs_select_slot0
PUBLIC _spxn_dat_bind
PUBLIC _spxn_dat_release
PUBLIC _spxn_xfs_firmware_probe
PUBLIC _spxn_xfs_init
PUBLIC _spxn_xfs_dir_scratch
PUBLIC _spxn_xfs_state_end
PUBLIC _esx_handle
PUBLIC _esx_buf
PUBLIC _esx_count
PUBLIC _esx_result
PUBLIC xfs_open
PUBLIC xfs_select_slot0
PUBLIC xfs_clear_state
PUBLIC xfs_publish_handle

EXTERN _spxn_regs
EXTERN _spxn_rom_hlcall
EXTERN _spxn_rom_ixcall
EXTERN _spxn_rom_error_clear
EXTERN _spxn_dat_id
EXTERN ovl_spxn_wait_space_up
EXTERN ovl_spxn_retry_if_space

defc ROM_OPEN     = $3EB1
defc ROM_READ     = $3EC9
defc ROM_LSEEK    = $3ECF
defc ROM_VCLOSE   = $3ED2
defc ROM_CLOSEDIR = $3EDB
defc ROM_SETMOUNTPOINT = $3EE7
defc ROM_SPECTRANEXT = $3EF0
defc XFS_RDONLY_DE = $0001
defc KIND_FILE = 1
defc KIND_DIR = 2

IFNDEF SPXN_XFS_STATE_BASE
    ERROR "define SPXN_XFS_STATE_BASE from the consumer memory map"
ENDIF
IFNDEF SPXN_XFS_DIR_SCRATCH
    ERROR "define SPXN_XFS_DIR_SCRATCH from the consumer memory map"
ENDIF
IF SPXN_XFS_STATE_BASE < $4000
    ERROR "SPXN_XFS_STATE_BASE must be writable Spectrum RAM"
ENDIF
IF SPXN_XFS_STATE_BASE + 20 > $10000
    ERROR "SPXN_XFS_STATE_BASE range wraps past RAM"
ENDIF
IF SPXN_XFS_DIR_SCRATCH < $4000
    ERROR "SPXN_XFS_DIR_SCRATCH must be writable Spectrum RAM"
ENDIF
IF SPXN_XFS_DIR_SCRATCH + 256 > $10000
    ERROR "SPXN_XFS_DIR_SCRATCH range wraps past RAM"
ENDIF
IF SPXN_XFS_STATE_BASE < SPXN_XFS_DIR_SCRATCH + 256
IF SPXN_XFS_DIR_SCRATCH < SPXN_XFS_STATE_BASE + 20
    ERROR "XFS state and directory scratch overlap"
ENDIF
ENDIF

; HL=path. Open on the current mount: the launch mount of a direct HTTP(S)
; start, or slot 0 once the caller selected it.
_spxn_xfs_open_here:
    scf
    jr xfs_open_args

; void esx_fopen(const char *path) __z88dk_fastcall
_esx_fopen:
    or a                        ; NC: pin slot 0 before the open
xfs_open_args:
    ld a, 1
    ld de, XFS_RDONLY_DE
    ld bc, 0
    jr xfs_open_mount

; HL=path, A=mode (1 read, 2 write), DE and BC=OPEN flags: open on slot 0.
xfs_open:
    or a
xfs_open_mount:
    push hl
    push de
    push bc
    push af
    ld a, (active_kind)
    or a
    jr z, xfs_open_restore_args
    call _esx_fclose
    ld a, l
    or a
    jp nz, xfs_open_restore_fail
xfs_open_restore_args:
    pop af
    ld (active_mode), a
    pop bc
    pop de
    pop hl
    call nc, xfs_select_slot0   ; flags still hold the entry carry
    ld (_spxn_regs + 5), hl
    ld (_spxn_regs + 3), de
    ld (_spxn_regs + 1), bc
    call _spxn_rom_error_clear
    ld hl, ROM_OPEN
    call _spxn_rom_ixcall
    bit 0, l
    jp nz, xfs_clear_state
    ld a, (_spxn_regs)
    ld (active_fd), a
    ld a, KIND_FILE
    ld (active_kind), a
    jp xfs_publish_handle

; void esx_fread(void)
_esx_fread:
    ld a, (active_kind)
    cp KIND_FILE
    jr nz, xfs_io_fail
    ld a, (active_mode)
    cp 1
    jr nz, xfs_io_fail
    ld a, (active_fd)
    ld (_spxn_regs), a
    ld hl, (_esx_buf)
    ld (_spxn_regs + 3), hl
    ld hl, (_esx_count)
    ld (_spxn_regs + 1), hl
    call _spxn_rom_error_clear
    ld hl, ROM_READ
    call _spxn_rom_hlcall
    bit 0, l
    jr nz, xfs_io_fail
    ld hl, (_spxn_regs + 1)
    ld (_esx_result), hl
    ret
xfs_io_fail:
    ld hl, 0
    ld (_esx_result), hl
    ret

; uint8_t esx_fclose(void)
_esx_fclose:
    ld a, (active_kind)
    or a
    jr z, xfs_close_fail
    cp KIND_DIR
    ld a, (active_fd)
    ld hl, ROM_CLOSEDIR
    jr z, xfs_close_phys
    ld hl, _spxn_dat_id
    inc a
    jr z, xfs_close_file        ; ROM fd $FF can never be the retained id
    cp (hl)
    jr z, xfs_clear_state       ; borrowed DAT: detach only
xfs_close_file:
    dec a
    call xfs_vclose             ; VCLOSE consumes the descriptor even on carry
    push hl
    call xfs_clear_state
    pop hl
    ret
xfs_close_phys:
    call xfs_close_rom          ; CLOSEDIR retains ownership on carry for retry
    ret nz
; Returns HL=0, the close's success.
_spxn_xfs_init:
xfs_clear_state:
    xor a
    ld (_esx_handle), a
    ld h, a
    ld l, a
    ld (active_fd), hl          ; and active_kind
    ld (active_mode), a
    ret

xfs_open_restore_fail:
    pop af
    pop bc
    pop de
    pop hl
    xor a
    ld (_esx_handle), a
    ret
xfs_close_fail:
    ld hl, $00FF
    ret

; A=fd. Z with HL=0 when closed, NZ with HL=$00FF when the ROM refused.
xfs_vclose:
    ld hl, ROM_VCLOSE
xfs_close_rom:
    ld (_spxn_regs), a
    call _spxn_rom_error_clear
    call _spxn_rom_hlcall
    bit 0, l
    ld hl, 0
    ret z
    ld l, $FF
    ret

; Physically close the retained DAT. Z when none or closed (id cleared), NZ
; when the ROM refused (ownership kept for a retry).
_spxn_dat_release:
    ld a, (_spxn_dat_id)
    or a
    ret z
    dec a
    call xfs_vclose
    ret nz
    xor a
    ld (_spxn_dat_id), a
    ret

; HL=absolute offset. Borrow the retained DAT as the active read handle and
; seek; HL=1 on success, 0 on failure (a failed seek leaves the borrow active
; for the caller's close). Returns the handle in _esx_handle.
_spxn_dat_bind:
    ld a, (active_kind)
    or a
    jr z, dat_bind_free
    push hl
    call _esx_fclose            ; detach or close the predecessor
    ld a, l
    pop hl
    or a
    jr nz, dat_bind_fail
dat_bind_free:
    ld a, (_spxn_dat_id)
    or a
    jr z, dat_bind_fail
    ld (_esx_handle), a
    dec a
    ld (active_fd), a
    ld a, KIND_FILE
    ld (active_kind), a
    ld (active_mode), a         ; mode 1 = read-only
dat_bind_seek:
    ld e, 0
    call _spxn_xfs_fseek24
xfs_bool_cf:
    ld hl, 0
    ret c
    inc l
    ret
dat_bind_fail:
    ld hl, 0
    ret

; uint8_t spxn_xfs_fseek(uint16_t offset) __z88dk_fastcall
_spxn_xfs_fseek:
    ld de, 0
    ld c, e                     ; SEEK_SET
    call xfs_lseek_raw
    jr xfs_bool_cf

; E:HL = 24-bit unsigned SEEK_SET offset (D=0, C=0). Waits for SPACE up and
; retries while SPACE aborts LSEEK. Out: CF=0 ok (DE:HL pos), CF=1 error.
_spxn_xfs_fseek24:
    ld c, 0                     ; SEEK_SET
    ld d, 0
xfs_lseek_retry:
    call ovl_spxn_wait_space_up ; preserves BC, DE, HL
    push hl
    push de
    push bc
    call xfs_lseek_raw
    jr nc, xfs_lseek_space_ok
    pop bc
    pop de
    pop hl
    call ovl_spxn_retry_if_space
    jr nc, xfs_lseek_retry
    ret                         ; CF=1 from ovl_spxn_retry_if_space
xfs_lseek_space_ok:
    pop bc
    pop bc
    pop bc
    ret                         ; CF=0 from xfs_lseek_raw

xfs_lseek_raw:
    ld a, (active_kind)
    cp KIND_FILE
    scf
    ret nz
    ld (_spxn_regs + 5), hl
    ld (_spxn_regs + 3), de
    ld b, 0
    ld (_spxn_regs + 1), bc
    ld a, (active_fd)
    ld (_spxn_regs), a
    call _spxn_rom_error_clear
    ld hl, ROM_LSEEK
    call _spxn_rom_ixcall
    bit 0, l
    scf
    ret nz
    ld de, (_spxn_regs + 3)
    ld hl, (_spxn_regs + 5)
    or a
    ret

; HL = reply buffer (128 free bytes above 0x3FFF). Firmware 1.0 added
; SPECTRANEXT operation 15 (build version) and fixed seeking in files read
; over HTTPS; older firmware returns carry. L bit 0 set: older than 1.0.
_spxn_xfs_firmware_probe:
    ld (_spxn_regs + 5), hl
    ld a, 15
    ld (_spxn_regs), a
    ld hl, ROM_SPECTRANEXT
    jp _spxn_rom_ixcall

_spxn_xfs_select_slot0:
xfs_select_slot0:
    push hl
    push bc
    push de
    xor a
    ld (_spxn_regs), a
    ld hl, ROM_SETMOUNTPOINT
    call _spxn_rom_hlcall
    pop de
    pop bc
    pop hl
    ret

defc _esx_handle = SPXN_XFS_STATE_BASE
defc _esx_buf = SPXN_XFS_STATE_BASE + 1
defc _esx_count = SPXN_XFS_STATE_BASE + 3
defc _esx_result = SPXN_XFS_STATE_BASE + 5
defc active_fd = SPXN_XFS_STATE_BASE + 11
defc active_kind = SPXN_XFS_STATE_BASE + 12
defc active_mode = SPXN_XFS_STATE_BASE + 13
defc _spxn_xfs_state_end = SPXN_XFS_STATE_BASE + 20
defc _spxn_xfs_dir_scratch = SPXN_XFS_DIR_SCRATCH

xfs_publish_handle:
    ld a, (active_fd)
    inc a
    jr nz, xfs_publish_store
    call _esx_fclose
    xor a
xfs_publish_store:
    ld (_esx_handle), a
    ret
