#ifndef NETCHESSZX_SPECTRUM_BOARD3D_CAPS_H
#define NETCHESSZX_SPECTRUM_BOARD3D_CAPS_H

/* Board VIEW 2D/3D capability; mirrors asm/app/board3d_caps.inc.
   NETCHESSZX_BOARD_3D: SETUP and THEME offer VIEW 2D/3D. The Next draws the
   3D board on Layer 2; Classic and Spectranext draw it on the ULA
   (NETCHESSZX_ULA_3D, asm/ula3d) from a divMMC bank or two cartridge pages,
   so their 2D board paint is suppressed while the 3D board is shown. */
#if defined(NETCHESSZX_NEXT_BANKING) || defined(NETCHESSZX_CLASSIC_BOOT) || \
    defined(NETCHESSZX_SPECTRANEXT)
#define NETCHESSZX_BOARD_3D 1
#endif
#if defined(NETCHESSZX_CLASSIC_BOOT) || defined(NETCHESSZX_SPECTRANEXT)
#define NETCHESSZX_ULA_3D 1
#endif

#endif
