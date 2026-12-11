#include "spectrum/ui/space_navigation.h"
#include "spectrum/ui/board_view.h"

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
space_cell_t spectrum_space_neighbor(space_cell_t position, uint8_t key) __naked
{
    (void)position;
    (void)key;
#asm
    ld hl,2
    add hl,sp
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld b,(hl)
    ld a,d
    or e
    and 0xf8
    ld hl,0xffff
    ret nz
    ex de,hl
    ld a,b
    sub 0x81
    cp 4
    jr c,nav_direction
    ld a,b
    cp 'q'
    ld a,0
    jr z,nav_direction
    ld a,b
    cp 'a'
    ld a,1
    jr z,nav_direction
    ld a,b
    cp 'o'
    ld a,2
    jr z,nav_direction
    ld a,b
    cp 'p'
    ld a,3
    ret nz
nav_direction:
    push hl
    push af
    call _spectrum_gui_is_board_flipped
    ld a,l
    or a
    pop bc
    pop hl
    ld a,b
    jr z,nav_oriented
    xor 1
nav_oriented:
    ld b,a
    bit 1,b
    ld a,l
    jr z,nav_coord
    ld a,h
nav_coord:
    bit 0,b
    jr z,nav_decrement
    cp 7
    ret z
    inc a
    jr nav_store
nav_decrement:
    or a
    ret z
    dec a
nav_store:
    bit 1,b
    jr nz,nav_column
    ld l,a
    ret
nav_column:
    ld h,a
    ret
#endasm
}
#else
space_cell_t spectrum_space_neighbor(space_cell_t position, uint8_t key)
{
    uint8_t row = (uint8_t)position;
    uint8_t col = (uint8_t)(position >> 8);
    uint8_t direction;
    uint8_t coord;

    if (row > 7u || col > 7u) {
        return SPACE_CELL_NONE;
    }
    if (key >= 0x81u && key <= 0x84u) {
        direction = (uint8_t)(key - 0x81u);
    } else if (key == 'q') {
        direction = 0u;
    } else if (key == 'a') {
        direction = 1u;
    } else if (key == 'o') {
        direction = 2u;
    } else if (key == 'p') {
        direction = 3u;
    } else {
        return position;
    }
    direction ^= (uint8_t)(spectrum_gui_is_board_flipped() != 0u);
    coord = (direction & 2u) ? col : row;
    if (direction & 1u) {
        if (coord < 7u) {
            ++coord;
        }
    } else if (coord > 0u) {
        --coord;
    }
    return (direction & 2u) ? (space_cell_t)(row | ((uint16_t)coord << 8)) :
                             (space_cell_t)(coord | ((uint16_t)col << 8));
}
#endif
