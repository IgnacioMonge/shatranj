SECTION code_user

PUBLIC _config_load_ovl_entry
PUBLIC _config_save_ovl_entry
PUBLIC _config_defaults_ovl_entry

EXTERN _config_load_ovl
EXTERN _config_save_ovl
EXTERN _config_defaults_ovl

    DEFB 3
    DW _config_load_ovl_entry
    DW _config_save_ovl_entry
    DW _config_defaults_ovl_entry

DEFC _config_load_ovl_entry = _config_load_ovl
DEFC _config_save_ovl_entry = _config_save_ovl
DEFC _config_defaults_ovl_entry = _config_defaults_ovl

; Keep READ and CLOSE errors distinct from a successful short or empty file.
; L = zero on success. _esx_result retains the byte count across CLOSE.
PUBLIC _config_read_close
EXTERN _esx_fread, _esx_fclose
IFDEF NETCHESSZX_SPECTRANEXT
EXTERN _spxn_rom_error
ENDIF
_config_read_close:
    call _esx_fread
IFDEF NETCHESSZX_SPECTRANEXT
    call _spxn_rom_error
    ld a, l
    or a
    jp z, _esx_fclose
    cp 0x21                 ; XFS EOF
    jp z, _esx_fclose
ELSE
    jp nc, _esx_fclose
ENDIF
    call _esx_fclose
    ld l, 1
    ret

; Private fastcall helper, outside the overlay entry table. Stack scratch
; keeps CONFIG safe when its executable page is immutable.
PUBLIC _netchesszx_app_config_ipv4_valid
EXTERN _netchess_mqtt_session_parse_u16_token
_netchesszx_app_config_ipv4_valid:
    DEFINE CONFIG_IP_STACK
    INCLUDE "asm/overlay/setup/ipv4_valid.inc"
