; Classic divMMC bank 13 7-slot phase selector trampoline at 0x3412..0x3439
; (before cx5_classic_relac.bin). Kept at classic_net_match_size (40 B) so
; classic_relac_at (0x343A) and all SHATRANJ.DAT offsets stay invariant; the
; 7-slot CX1.2 selector (net_match7) lives in the same Bank 13 at classic_net_cfg + 3.
INCLUDE "cx5_classic.inc"
INCLUDE "asm/esxdos/classic_dat.inc"

ORG classic_relac_at - classic_net_match_size

; In: HL = 64 ASCII board cells (snapshot or NETCHESSZX_CHESS_BOARD).
; Out: B = want_slot (0..5 = nets 0..5 for >=8 pieces, 6 = <8 pieces without net).
; Preserves DE, IX, IY.
net_match6:
    jp classic_net_cfg + 3

DEFS classic_net_match_size - ($ - net_match6)
net_match6_end:
ASSERT net_match6_end - net_match6 = classic_net_match_size
