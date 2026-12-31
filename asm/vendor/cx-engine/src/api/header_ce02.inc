cpu_entry:
    jp cpu_start
    defb 'C','E',2
cpu_frames: defw P_FRAMES
cpu_mode:   defb 0                 ; 0 search, 1 perft (P_PERFT), 2 undo one engine move, 3 new game
cpu_max:    defb 7
cpu_done:   defb 0                 ; last fully completed depth
cpu_result: defb 0                 ; 1 mate, 2 stalemate, 3 move
cpu_nodes:  defw 0,0
cpu_input:  defs 67                ; cells[64], side, KQkq bits, ep (-1 absent)
cpu_move:   defs 6                 ; zero-terminated coordinate move
cpu_score:  defw 0
cpu_extension: defw EXT
cpu_save:   defw 0
cpu_until:  defw 0
cpu_depth:  defb 0
cpu_pick:   defs 3
cpu_text:   defb ".PNBRQK"
cpu_promo:  defb "  nbrq"
cpu_pieces: defb 0,0
cpu_noise:  defb 0                 ; LEVEL: 0 exact, n = noise of +-2^(n-1) at the root
cpu_phase:  defb 0,1,1,2,4,0
cpu_mass:   defb 0
ck_type:    defb 0,2,4,8,16,32,0
cpu_pv:     defb 0
cpu_side:   defb 0
cpu_slot:   defb 0
            defb 0
cpu_kind:   defb 0
cpu_only:   defb 0
cpu_bonus:  defb 0
ASSERT cpu_input-cpu_entry == 16
ASSERT cpu_move-cpu_entry == 83
ASSERT cpu_noise-cpu_entry == 0x74
