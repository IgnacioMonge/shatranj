; Rows 0-1: title, version and info lines, and the badge. Classic paints
; them once from its boot capsule; Next and Spectranext repaint them with
; every board render.
draw_banner:
    xor a
    ld c, ATTR_BANNER_TOP
    call fill_attr_line
    ld a, 1
    ld c, ATTR_BANNER_BOT
    call fill_attr_line

IFNDEF NETCHESSZX_NEXT_EXTENSION
    ld hl, title_msg
    call draw_scaled_text
ENDIF

    call draw_banner_info
IFDEF NETCHESSZX_NEXT_EXTENSION
    ret
ELSE
    jp draw_badge
ENDIF

draw_banner_info:
    ld a, ATTR_TEXT
    ld (current_attr), a
    ld hl, version_banner_msg
    ld b, 4
    ld c, NETCHESSZX_BANNER_INFO_COL
    call draw_ikkle_text_abs_y
    ld hl, banner_info_top_msg
    ld b, 10
    ld c, NETCHESSZX_BANNER_INFO_COL
    jp draw_ikkle_text_abs_y
