SECTION code_user

EXTERN _direct_listen_ovl
EXTERN _direct_connect_ovl
EXTERN _direct_wait_pc_connect_ovl
EXTERN _direct_read_payload_ovl
EXTERN _direct_send_text_ovl
EXTERN _direct_handshake_ovl
EXTERN netchesszx_load_stack_args2
PUBLIC _netchesszx_asm_direct_parse_role_owner

    DEFB 6
    DW _direct_listen_ovl
    DW _direct_connect_ovl
    DW _direct_wait_pc_connect_ovl
    DW _direct_read_payload_ovl_entry
    DW _direct_send_text_ovl_entry
    DW _direct_handshake_ovl

DEFC _direct_read_payload_ovl_entry = _direct_read_payload_ovl

DEFC _direct_send_text_ovl_entry = _direct_send_text_ovl

INCLUDE "asm/spectrum/direct_role_owner.inc"
