; ULA 3D board (Classic divMMC bank, Spectranext pages): contract between the
; resident hooks and asm/ula3d/board3d_kernel.asm. The kernel image is
; C3D_SIZE bytes assembled at C3D_ORG; the resident writes the presentation
; cache at C3D_ORG + C3D_CACHE_OFFSET and calls the entry (C3D_ORG +
; C3D_ENTRY_OFFSET on Classic, C3D_SPXN_ENTRY on Spectranext) with A = request
; bits. The kernel never calls ROM or the resident.
C3D_MAGIC          EQU 0x4433       ; "3D" at C3D_ORG
C3D_ENTRY_OFFSET   EQU 2
C3D_KEY_OFFSET     EQU 5            ; word: resident addresses it was built for
C3D_SIZE           EQU 8192
C3D_CACHE_OFFSET   EQU 0x1f00       ; 64 piece chars (display order, row 0 far)
C3D_FLAGS_OFFSET   EQU 0x1f40       ; 64 mark flags: C3D_FLAG_MARK/SELECTED
C3D_COORD_OFFSET   EQU 0x1f80       ; display square + 1 of the lit labels, 0 none
C3D_REQ_CHANGE     EQU 1
C3D_REQ_FULL       EQU 2
C3D_FLAG_HINT      EQU 1            ; computed by the kernel from the hint rows
C3D_FLAG_MARK      EQU 2
C3D_FLAG_SELECTED  EQU 4
C3D_CLASSIC_ORG    EQU 0x2000       ; divMMC bank with CONMEM
C3D_CLASSIC_BANK   EQU 15           ; build constant until probe 1 on hardware
C3D_CLASSIC_MAP    EQU 0x80 | C3D_CLASSIC_BANK
C3D_DIVMMC_PORT    EQU 0xe3
C3D_CLASSIC_DAT_OFFSET EQU 8192   ; image offset in the Classic SHATRANJ.DAT
; Spectranext: the image is the last two pages of SHATRANJ.OVL, mapped as
; Page A (0x1000) and Page B (0x2000) for a call. The cartridge flash replaces
; the ROM ISR at 0x0038, so the call runs in IM 2: the image starts with a
; 257-byte vector table (I = C3D_SPXN_IM2_PAGE) whose bytes all read
; C3D_SPXN_IM2_FILL, and the ISR at C3D_SPXN_ISR only counts FRAMES. The magic,
; entry jump and key follow the table. The presentation cache lives in
; Spectrum RAM and is copied into the image before each call.
C3D_SPXN_ORG       EQU 0x1000
C3D_SPXN_IM2_PAGE  EQU C3D_SPXN_ORG / 256
C3D_SPXN_IM2_FILL  EQU C3D_SPXN_IM2_PAGE + 1
C3D_SPXN_ISR       EQU C3D_SPXN_IM2_FILL * 0x101
C3D_SPXN_HEADER    EQU C3D_SPXN_ORG + 257
C3D_SPXN_ENTRY     EQU C3D_SPXN_HEADER + C3D_ENTRY_OFFSET
C3D_CACHE_SIZE     EQU C3D_COORD_OFFSET + 1 - C3D_CACHE_OFFSET
