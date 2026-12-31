; CX Engine HAL Macro Contract
;
; Every target layout manifest includes its platform HAL BEFORE including src/
; modules. The core layers (src/api, src/board, src/eval, src/tt, src/search,
; src/book) never reference hardware ports, screen addresses, or fixed OS clock
; variables directly.
;
; Required macros (10 total):
;   CX_HAL_CLOCK_A                Load low 8 bits of monotonic tick into A.
;                                 Preserve BC, DE, HL, IX, IY.
;   CX_HAL_CLOCK_HL               Load 16-bit monotonic tick into HL.
;                                 Preserve BC, DE, IX, IY (and AF when vector).
;   CX_HAL_CLOCK_DE               Load 16-bit monotonic tick into DE.
;                                 Preserve BC, HL, IX, IY (and AF when vector).
;   CX_HAL_CLOCK_WRITE_HL         Store HL into monotonic tick counter (ISR).
;   CX_HAL_ARM_LOCK               Enter critical section around 16-bit clock read.
;   CX_HAL_ARM_UNLOCK             Exit critical section around 16-bit clock read.
;   CX_HAL_TICK_IDLE skip, same   Called right after CP (cn_frame+1) when tick
;                                 did not advance. Jump to same/skip label.
;   CX_HAL_SAMPLE_FRAME skip,same End of tick handler (e.g. ZX divMMC NMI poll);
;                                 empty on generic targets.
;   CX_HAL_CHECK_ABORT_TICK skip,trace
;                                 Called on tick change after deadline check.
;                                 Jump to cpu_return on abort (only when
;                                 cpu_result != 0); jump to skip when trace is
;                                 suppressed; otherwise fall through to trace.
;   CX_HAL_CHECK_ABORT_ROOT cont  Called after publishing a new root best move.
;                                 Jump to cpu_return on abort; else jump to cont.
;
; Conditional target hooks:
;   CX_HAL_TT_PAGE_A              With TT_PAGE, map the 8 KiB page in A at 0.
;                                 Preserve registers and leave the page mapped.
;   cx_sample_frame               With CX_POLL_ROOT, poll after root table setup.
;                                 Return with B = 0.
;   CX_HAL_NET_MAP                With P_NNC, map at NNC_BASE*256 the logical
;                                 8 KiB slot in A (NNC_SLOT_BASE + k for the
;                                 net, or a cache/engine token). Note it for a
;                                 host that pauses the search. May change flags.
;   CX_HAL_NET_NEXT               With P_NNC, A = logical token of the net bank
;                                 after the one noted. May change flags.
;   CX_HAL_NET_CACHE_MAP          With P_NNC + NNC_CACHE: when NNC_CACHE_4K == 0,
;                                 A = cache bank index (0..1), HL = slot address
;                                 in NNC_WIN..+8 KiB, map it and leave its token
;                                 in A. When NNC_CACHE_4K == 1, map the single
;                                 4 KiB cache page at NNC_WIN+0x1000..+0x1FFF
;                                 (Page B only on Spectranext; A/HL not needed).
;   CX_HAL_NET_CACHE_RAW          With P_NNC + NNC_CACHE: when NNC_CACHE_4K == 0,
;                                 B = NNC_CACHE_FIRST + index, map that cache
;                                 bank for root wipe. When NNC_CACHE_4K == 1,
;                                 map the single 4 KiB cache page (B ignored);
;                                 must preserve BC and DE.
;   CX_HAL_NET_RESTORE            With P_NNC, restore the engine's mapped bank(s)
;                                 at NNC_BASE*256. May change A, HL and flags.
;   CX_HAL_NET_THINK              With P_NNC, Z if interrupts may run while the
;                                 net is mapped: their routine is outside its
;                                 banks. May change A.
;
; Required target constants with P_NNC:
;   NNC_BASE                      High byte of the 8 KiB net/cache window
;                                 (0x20 on divMMC; 0x10 on Spectranext A+B;
;                                 asserted to be 0x20 or 0x10 in nnc.inc).
;   NNC_AVOID_TRAP                1 if 0x3D00..0x3DFF is a divMMC automap trap
;                                 (forbids code there and dodges NNC_STAMP in
;                                 cache probes); 0 otherwise.
;   NNC_SLOT_BASE                 Logical token of net bank 0 (CX_HAL_NET_MAP).
;   NNC_CACHE_FIRST               First cache bank shadow id (with NNC_CACHE).
;   NNC_CACHE_4K                  Optional (default 0): 1 for a single 4 KiB
;                                 cache page in the upper half of NNC_WIN
;                                 (NNC_WIN+0x1000..+0x1FFF, 1,016 slots).
;   NNC_MARK                      Optional 16-bit bank code/ABI stamp at
;                                 NNC_INFO+2 (default 0x3843 "C8"; 0x3853 "S8"
;                                 for Spectranext).
;   NNC_RAM / NNC_HIT_BASE / NNC_STACK / NNC_STAGE
;                                 Optional main-RAM overrides for net scratch,
;                                 hit table (set NNC_HIT_BASE=0xAF20 when
;                                 NNC_RAM=0xAF00 for 210 B stack headroom),
;                                 net stack and 256 B root WORK copy.
;
; Required target-provided routine:
;   cpu_trace                     Called at most every 8 ticks with A = tick & 0xF8
;                                 and IX = current node. Writes live PV and/or
;                                 calls host trace callback. Preserve IX, IY.
;
; Provided adapters:
;   targets/shatranj/hal_zx.inc      ZX Spectrum (0x5C78, port 0xFE, divMMC NMI)
;   targets/generic_flat/hal.inc     Zero-I/O RAM mailbox (+ optional vectors)
;   targets/templates/cpc_hal.inc    Amstrad CPC 464/6128 template (50 Hz IM1 ISR)
;   targets/templates/msx_hal.inc    MSX1 64K / MSX-DOS / MSX2 template (JIFFY)
