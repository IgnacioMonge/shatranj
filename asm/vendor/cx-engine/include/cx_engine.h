#ifndef CX_ENGINE_H
#define CX_ENGINE_H

/*
 * CX Engine Mailbox ABI v1 — C99 public contract (z88dk / SDCC / host tools).
 *
 * The engine binary MUST reside in writable RAM because it uses self-modifying
 * code. Invoke cx_call() with command code in register A (preserves IX, IY,
 * and caller SP; clobbers AF/BC/DE/HL and alternate register set).
 *
 * Example z88dk trampoline for an engine loaded at CX_ORG:
 *   static uint8_t cx_call_cmd(uint16_t base, uint8_t cmd) {
 *       __asm
 *       ... ld a, cmd; ld hl, base; call l_jphl ...
 *       __endasm;
 *   }
 */

#include <stddef.h>
#include <stdint.h>

#define CX_ABI_VERSION 1U

enum cx_cmd_t {
    CX_CMD_INFO       = 0,
    CX_CMD_NEW_GAME   = 1,
    CX_CMD_SEARCH     = 2,
    CX_CMD_UNDO_HIST  = 3,
    CX_CMD_BOOK_PROBE = 4,
    CX_CMD_PERFT      = 5
};

enum cx_status_t {
    CX_STATUS_OK        = 0,
    CX_STATUS_MATE      = 1,
    CX_STATUS_STALEMATE = 2,
    CX_STATUS_MOVE      = 3,
    CX_STATUS_BOOK_MOVE = 4,
    CX_STATUS_BAD_CMD   = 0xFF
};

enum cx_flag_t {
    CX_FLAG_NO_TRACE = 1,
    CX_FLAG_NO_BOOK  = 2,
    CX_FLAG_PONDER   = 4
};

enum cx_cap_t {
    CX_CAP_TT       = 0x0001U,
    CX_CAP_REP      = 0x0002U,
    CX_CAP_BOOK     = 0x0004U,
    CX_CAP_PERFT    = 0x0008U,
    CX_CAP_VECTORS  = 0x0010U,
    CX_CAP_KPK      = 0x0020U,
    CX_CAP_NNUE     = 0x0040U,
    CX_CAP_FAST_OPT = 0x0080U
};

typedef struct cx_pos_t {
    char    cells[64]; /* a8=0 .. h1=63, ASCII ".PNBRQKpnbrqk" */
    uint8_t side;      /* 0=white, 1=black */
    uint8_t castle;    /* bit0=K, bit1=Q, bit2=k, bit3=q */
    int8_t  ep;        /* 0..63 en-passant target square, or -1 (0xFF) */
} cx_pos_t;

typedef struct cx_move_bin_t {
    uint8_t from_sq;   /* 0..63 (a8=0) */
    uint8_t to_sq;     /* 0..63 (a8=0) */
    uint8_t promo;     /* 0=none, 2=N, 3=B, 4=R, 5=Q */
} cx_move_bin_t;

typedef struct cx_pv_pair_t {
    uint8_t from_sq;   /* 0..63 or 0xFF if empty */
    uint8_t to_sq;     /* 0..63 or 0xFF if empty */
} cx_pv_pair_t;

/* Packed 120-byte mailbox at offset +0x00 of any generic-flat engine image. */
#if defined(__GNUC__) || defined(_MSC_VER)
#pragma pack(push, 1)
#endif
typedef struct cx_ctrl_t {
    uint8_t       entry_jp[3];   /* +0x00: JP cx_dispatch */
    uint8_t       magic[2];      /* +0x03: 'C', 'X' */
    uint8_t       abi_ver;       /* +0x05: CX_ABI_VERSION (1) */
    uint8_t       ver_major;     /* +0x06: 1 */
    uint8_t       ver_minor;     /* +0x07: 0 */
    uint16_t      caps;          /* +0x08: CX_CAP_* bitmask */
    uint16_t      budget;        /* +0x0A: monotonic clock ticks */
    uint8_t       max_depth;     /* +0x0C: 1..6 fixed, 7 adaptive, 9 ponder */
    uint8_t       noise;         /* +0x0D: 0 exact, n = +-2^(n-1) */
    uint8_t       flags;         /* +0x0E: CX_FLAG_* */
    volatile uint8_t abort_flag; /* +0x0F: nonzero requests early stop */
    cx_pos_t      position;      /* +0x10: 67 B immutable input position */
    char          move_str[6];   /* +0x53: NUL-terminated UCI coord move */
    int16_t       score;         /* +0x59: pawn=41, 0x4000=unavailable */
    uint8_t       status;        /* +0x5B: CX_STATUS_* */
    uint8_t       depth_done;    /* +0x5C: last fully completed depth */
    uint32_t      nodes;         /* +0x5D: visited nodes (LE) */
    cx_move_bin_t move_bin;      /* +0x61: binary move */
    cx_pv_pair_t  pv[4];         /* +0x64: up to 4 root PV plies */
    volatile uint16_t clock_val; /* +0x6C: built-in monotonic tick counter */
    uint16_t      vec_clock;     /* +0x6E: optional callback (CX_HAL_VECTORS) */
    uint16_t      vec_abort;     /* +0x70: optional callback (CX_HAL_VECTORS) */
    uint16_t      vec_trace;     /* +0x72: optional callback (CX_HAL_VECTORS) */
    uint16_t      scratch_base;  /* +0x74: scratch RAM base address */
    uint16_t      scratch_size;  /* +0x76: scratch RAM size in bytes */
} cx_ctrl_t;
#if defined(__GNUC__) || defined(_MSC_VER)
#pragma pack(pop)
#endif

#if defined(__STDC_VERSION__) && __STDC_VERSION__ >= 201112L
_Static_assert(offsetof(cx_ctrl_t, score) == 0x59, "cx_score offset");
_Static_assert(offsetof(cx_ctrl_t, nodes) == 0x5D, "cx_nodes offset");
_Static_assert(sizeof(cx_ctrl_t) == 0x78, "cx_ctrl_t must match ABI v1 layout");
#endif

#endif /* CX_ENGINE_H */
