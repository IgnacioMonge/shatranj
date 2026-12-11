SECTION code_user

EXTERN _pgn_feed_ovl
PUBLIC _pgn_feed_ovl_entry
PUBLIC _storage_prepare_ovl_entry, _storage_publish_ovl_entry, _storage_repair_ovl_entry
EXTERN _overwrite_prepare_ovl, _overwrite_publish_ovl, _overwrite_repair_ovl

    DEFB 4
    DW _pgn_feed_ovl_entry
    DW _storage_prepare_ovl_entry
    DW _storage_publish_ovl_entry
    DW _storage_repair_ovl_entry

DEFC _pgn_feed_ovl_entry = _pgn_feed_ovl
DEFC _storage_prepare_ovl_entry = _overwrite_prepare_ovl
DEFC _storage_publish_ovl_entry = _overwrite_publish_ovl
DEFC _storage_repair_ovl_entry = _overwrite_repair_ovl
