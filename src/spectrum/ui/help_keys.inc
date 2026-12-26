/* Body of the Help key step: the index, its seven topics and the way out.
   Included with KEY in scope by MENU_LOGIC (status_ovl.c, Next and SpectraNext)
   and by gui.c (host, and the C reference of Classic's Z80). HELP_KEYS_STATE is
   0x80 | topic under the cursor << 4 | open page, or 0 when Help is closed. */
    uint8_t page;
    uint8_t prev_page;
    uint8_t sel;
    uint8_t prev;
    uint8_t mode;
    uint8_t nav;

    if (!key) {
        return 1u;
    }
    if (key == 0x8au || key == 27u || key == 12u) {
        HELP_KEYS_STATE = 0u;
        return 0u;
    }
    prev_page = HELP_KEYS_STATE & 0x0fu;
    page = prev_page;
    sel = (uint8_t)((HELP_KEYS_STATE >> 4) & 0x07u);
    prev = sel;
    if (key >= '1' && key <= '7') {
        page = (uint8_t)(key - '0');
        if (page == prev_page) {
            return 1u;
        }
        sel = (uint8_t)(page - 1u);
        mode = prev_page ? 2u : 3u;
        HELP_KEYS_STATE = (uint8_t)(0x80u | (sel << 4) | page);
        HELP_KEYS_DRAW(page, sel, mode, prev);
        return 1u;
    }
    nav = (uint8_t)(key | 0x20u);
    if (page == 0u) {
        if (key == 0x81u || nav == 'q') {
            sel = sel ? (uint8_t)(sel - 1u) : 6u;
        } else if (key == 0x82u || nav == 'a') {
            sel = sel < 6u ? (uint8_t)(sel + 1u) : 0u;
        } else if (key == 13u || key == 32u || key == 0x84u || nav == 'p') {
            page = (uint8_t)(sel + 1u);
            HELP_KEYS_STATE = (uint8_t)(0x80u | (sel << 4) | page);
            HELP_KEYS_DRAW(page, sel, 3u, prev);
            return 1u;
        } else {
            return 1u;
        }
        HELP_KEYS_STATE = (uint8_t)(0x80u | (sel << 4));
        HELP_KEYS_DRAW(0u, sel, 1u, prev);
        return 1u;
    }
    if (nav == 'i') {
        sel = (uint8_t)(page - 1u);
        page = 0u;
        mode = 3u;
    } else {
        if (key == 0x83u || nav == 'o' || key == 0x81u || nav == 'q') {
            page = page > 1u ? (uint8_t)(page - 1u) : 7u;
        } else if (key == 0x84u || nav == 'p' || key == 0x82u || nav == 'a') {
            page = page < 7u ? (uint8_t)(page + 1u) : 1u;
        } else {
            return 1u;
        }
        sel = (uint8_t)(page - 1u);
        mode = 2u;
    }
    HELP_KEYS_STATE = (uint8_t)(0x80u | (sel << 4) | page);
    HELP_KEYS_DRAW(page, sel, mode, prev);
    return 1u;
