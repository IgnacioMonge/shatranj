/* INPUT_EDIT's chess preview borrows its inactive text buffer; board state is
   unchanged until the normal MOVE/ACK path commits the chosen piece. */
static void promotion_square(uint8_t offset, char piece)
{
    char *spec = local_input + 6u;
    spec[0] = (char)('8' - local_input[offset + 1u]);
    spec[1] = (char)(local_input[offset] - 'a');
    if (spectrum_board_view_flipped) {
        spec[0] = (char)(7u - spec[0]);
        spec[1] = (char)(7u - spec[1]);
    }
    spec[2] = piece;
    spectrum_render_square(spec);
}

static void promotion_render(void)
{
    char piece = local_input[4];
    /* Free the source sprite before claiming the destination's slot on Next. */
    promotion_square(0u, '.');
    if (local_input[3] == '8') {
        piece -= 'a' - 'A';
    }
    promotion_square(2u, piece);
    local_input[9] = (char)0xffu;
}

static void promotion_restore(void)
{
    /* Release the preview sprite before restoring the pawn/captured piece. */
    promotion_square(2u, '.');
    spectrum_gui_redraw_square((uint8_t)('8' - local_input[1]),
                               (uint8_t)(local_input[0] - 'a'));
    spectrum_gui_redraw_square((uint8_t)('8' - local_input[3]),
                               (uint8_t)(local_input[2] - 'a'));
}
