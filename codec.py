"""The encoder under test: compress(data, level) returns a raw DEFLATE stream (RFC 1951).

Levels are 'fast', 'normal' and 'max', each with its own time budget (see RESEARCH.md).
build() compiles C_SOURCE once, before timing.
"""
import ctypes
import os
import subprocess
import tempfile

# Per level: (good, lazy, nice, chain, passes, second): zlib's settings, the optimal-parse passes, and
# second: bit 0 adds a re-priced last pass, bit 1 prices split blocks as fixed too.
LEVELS = {
    'fast': (8, 24, 56, 96, 1, 0),
    'normal': (32, 258, 64, 448, 4, 2),
    'max': (24, 258, 128, 250, 4, 3),
}

C_SOURCE = r"""
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>

enum { WSIZE = 32768, HBITS = 16, MINLEN = 3, MAXLEN = 258, BLOCK = 16383 };

static const uint16_t LBASE[29] = {3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59,
                                   67, 83, 99, 115, 131, 163, 195, 227, 258};
static const uint8_t LEXT[29] = {0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0};
static const uint16_t DBASE[30] = {1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769,
                                   1025, 1537, 2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577};
static const uint8_t DEXT[30] = {0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13};
static const uint8_t ORDER[19] = {16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15};

typedef struct { uint16_t len, dist; } Token;   /* a literal byte in len when dist is 0, else a match */
typedef struct { uint8_t *out; size_t cap, pos; uint64_t acc; int n; } Writer;
typedef struct { uint32_t lit[256], lc[MAXLEN + 1], dc[30]; } Price;   /* prices in 1/32 bit */
typedef struct {
    const uint8_t *in; size_t n, start, done;   /* the block runs from start to done in the input */
    int32_t *head, *prev; Token *tok; int nt; Writer w; uint8_t lcode[MAXLEN + 1];
} Enc;

static void put(Writer *w, uint32_t bits, int n) {   /* DEFLATE fills each byte from its lowest bit */
    w->acc |= (uint64_t)bits << w->n;
    for (w->n += n; w->n >= 8; w->n -= 8, w->acc >>= 8) {
        if (w->pos < w->cap) w->out[w->pos] = (uint8_t)w->acc;
        w->pos++;
    }
}

static void align(Writer *w) { if (w->n) put(w, 0, 8 - w->n); }

static int dcode(int d) {   /* the distance code: two codes per power of two */
    if (d <= 2) return d - 1;
    int k = 31 - __builtin_clz((unsigned)(d - 1));
    return 2 * k + ((d - 1) >> (k - 1) & 1);
}

/* Huffman code lengths of at most limit bits. Ties go by symbol, so the same counts always give the same code. */
static void lengths(const uint32_t *count, int n, int limit, uint8_t *len) {
    uint32_t c[288], w[576];
    int sym[288], parent[576], depth[576], used = 0;
    for (int s = 0; s < n; s++) {
        len[s] = 0;
        c[s] = count[s];
        if (c[s]) sym[used++] = s;
    }
    if (used < 2) {   /* a code needs two symbols, so add one that is never sent */
        len[used ? sym[0] : 0] = 1;
        len[used && sym[0] == 0 ? 1 : 0] = 1;
        return;
    }
    for (;;) {
        uint64_t key[288];   /* count, then symbol, in one number */
        for (int i = 0; i < used; i++) key[i] = (uint64_t)c[sym[i]] << 9 | (uint64_t)sym[i];
        for (int i = 1; i < used; i++) {
            uint64_t k = key[i];
            int j = i;
            for (; j > 0 && key[j - 1] > k; j--) key[j] = key[j - 1];
            key[j] = k;
        }
        for (int i = 0; i < used; i++) { sym[i] = (int)(key[i] & 511); w[i] = c[sym[i]]; }
        int a = 0, b = used, nodes = used;   /* the next leaf and the next merged node, both in rising order */
        while (nodes < 2 * used - 1) {
            int x[2];
            for (int k = 0; k < 2; k++) x[k] = a < used && (b >= nodes || w[a] <= w[b]) ? a++ : b++;
            w[nodes] = w[x[0]] + w[x[1]];
            parent[x[0]] = parent[x[1]] = nodes++;
        }
        int longest = 0;
        depth[nodes - 1] = 0;
        for (int i = nodes - 2; i >= 0; i--) depth[i] = depth[parent[i]] + 1;
        for (int i = 0; i < used; i++) {
            len[sym[i]] = (uint8_t)depth[i];
            if (depth[i] > longest) longest = depth[i];
        }
        if (longest <= limit) return;
        /* too deep: cap the lengths, lengthen the cheapest codes until it fits, shorten the commonest while it fits */
        uint32_t full = 1u << limit, kraft = 0;
        for (int i = 0; i < used; i++) {
            if (len[sym[i]] > limit) len[sym[i]] = (uint8_t)limit;
            kraft += full >> len[sym[i]];
        }
        while (kraft > full) {
            int best = -1;
            for (int i = 0; i < used; i++)
                if (len[sym[i]] < limit && (best < 0 || len[sym[i]] > len[sym[best]])) best = i;
            kraft -= full >> (len[sym[best]] + 1);
            len[sym[best]]++;
        }
        for (int i = used - 1; i >= 0; i--)
            while (len[sym[i]] > 1 && kraft + (full >> len[sym[i]]) <= full) kraft += full >> len[sym[i]], len[sym[i]]--;
        return;
    }
}

static void codes(const uint8_t *len, int n, uint16_t *code) {   /* canonical codes (RFC 1951 3.2.2), bit-reversed */
    int count[16] = {0}, next[16] = {0};
    for (int s = 0; s < n; s++) count[len[s]]++;
    count[0] = 0;
    for (int b = 1, c = 0; b < 16; b++) next[b] = c = (c + count[b - 1]) << 1;
    for (int s = 0; s < n; s++) {
        int v = len[s] ? next[len[s]]++ : 0, r = 0;
        for (int k = 0; k < len[s]; k++) r = r << 1 | (v >> k & 1);
        code[s] = (uint16_t)r;
    }
}

static void write_tokens(Enc *e, const uint8_t *ll, const uint8_t *dl) {
    uint16_t lc[288], dc[30];
    codes(ll, 288, lc);
    codes(dl, 30, dc);
    for (int i = 0; i < e->nt; i++) {
        Token t = e->tok[i];
        if (!t.dist) { put(&e->w, lc[t.len], ll[t.len]); continue; }
        int c = e->lcode[t.len], d = dcode(t.dist);
        put(&e->w, lc[257 + c], ll[257 + c]);
        put(&e->w, t.len - LBASE[c], LEXT[c]);
        put(&e->w, dc[d], dl[d]);
        put(&e->w, t.dist - DBASE[d], DEXT[d]);
    }
    put(&e->w, lc[256], ll[256]);
}

/* The dynamic header for these code lengths, repeat codes tried in every combination. Returns its size in bits. */
static uint64_t header(const uint8_t *ll, const uint8_t *dl, int *phlit, int *phdist, int *phclen, int *pnr,
                       uint8_t *brs, uint8_t *brx, uint8_t *bcl) {
    uint8_t cl[19], all[318], rs[318], rx[318];
    uint32_t cf[19];
    int hlit = 286, hdist = 30, hclen = 19, na, nr = 0;
    while (hlit > 257 && !ll[hlit - 1]) hlit--;
    while (hdist > 1 && !dl[hdist - 1]) hdist--;
    memcpy(all, ll, hlit);
    memcpy(all + hlit, dl, hdist);
    na = hlit + hdist;
    uint64_t hbits = ~0ull;
    int bnr = 0, bhclen = 19;
    for (int mode = 0; mode < 8; mode++) {
        nr = 0;
        for (int i = 0; i < na;) {   /* run-length code the code lengths: 16 repeats the last, 17 and 18 send zeros */
            int v = all[i], run = 1;
            while (i + run < na && all[i + run] == v) run++;
            i += run;
            if (v) { rs[nr] = v; rx[nr++] = 0; run--; }
            while (run >= 3 && (v ? mode & 1 : mode & 2)) {
                int r = v ? (run < 6 ? run : 6) : (run < 138 ? run : 138);
                if ((mode & 4) && run - r > 0 && run - r < 3 && run - 3 >= 3) r = run - 3;   /* split 7 as 4 plus 3: no lone length left */
                int s = v ? 16 : r >= 11 ? 18 : 17;
                rs[nr] = s;
                rx[nr++] = r - (s == 18 ? 11 : 3);
                run -= r;
            }
            while (run-- > 0) { rs[nr] = v; rx[nr++] = 0; }
        }
        memset(cf, 0, sizeof cf);
        for (int i = 0; i < nr; i++) cf[rs[i]]++;
        lengths(cf, 19, 7, cl);
        hclen = 19;
        while (hclen > 4 && !cl[ORDER[hclen - 1]]) hclen--;
        uint64_t h = 3 * hclen;
        for (int i = 0; i < nr; i++) h += cl[rs[i]] + (rs[i] == 16 ? 2 : rs[i] == 17 ? 3 : rs[i] == 18 ? 7 : 0);
        if (h < hbits) { hbits = h; bnr = nr; bhclen = hclen; memcpy(brs, rs, nr); memcpy(brx, rx, nr); memcpy(bcl, cl, 19); }
    }
    *phlit = hlit; *phdist = hdist; *phclen = bhclen; *pnr = bnr;
    return hbits;
}

/* Bits of a block's symbols under these code lengths, extra bits not counted. */
static uint64_t bits(const uint32_t *lf, const uint32_t *df, const uint8_t *ll, const uint8_t *dl) {
    uint64_t b = 0;
    for (int s = 0; s < 286; s++) b += (uint64_t)lf[s] * ll[s];
    for (int d = 0; d < 30; d++) b += (uint64_t)df[d] * dl[d];
    return b;
}

static int trim;   /* cleanup may also trim a match's last byte into a literal */
/* Write the tokens from start to done as one block, in whichever form is smallest. */
static void write_block(Enc *e, int final) {
    uint32_t lf[288] = {0}, df[30] = {0};
    uint8_t ll[288] = {0}, dl[30], fl[288], fd[30];
    size_t room = e->done - e->start + 1;   /* private copies: literals outgrow matches */
    Token *mine = malloc(sizeof(Token) * room), *old = malloc(sizeof(Token) * room);
    if (mine && old) { memcpy(mine, e->tok, sizeof(Token) * e->nt); e->tok = mine; } else { free(mine); free(old); mine = old = 0; }
    for (int round = 0; round < 9; round++) {
        memset(lf, 0, sizeof lf);
        memset(df, 0, sizeof df);
        for (int i = 0; i < e->nt; i++) {
            Token t = e->tok[i];
            if (!t.dist) lf[t.len]++;
            else { lf[257 + e->lcode[t.len]]++; df[dcode(t.dist)]++; }
        }
        lf[256] = 1;
        lengths(lf, 286, 15, ll);
        lengths(df, 30, 15, dl);
        if (round == 8 || !mine) break;
        /* a short match can cost more than literals under this block's code */
        int changed = 0, m = 0;
        size_t at = e->start;
        memcpy(old, mine, sizeof(Token) * e->nt);
        for (int i = 0, n = e->nt; i < n; i++) {
            Token t = old[i];
            int c = t.dist ? e->lcode[t.len] : 0, d = t.dist ? dcode(t.dist) : 0, lits = 0, ok = t.dist && t.len <= (trim ? 12 : 7);
            for (int k = 0; ok && k < t.len; k++) {
                lits += ll[e->in[at + k]];
                ok = ll[e->in[at + k]] > 0;
            }
            if (ok && ll[257 + c] && dl[d] && lits <= ll[257 + c] + LEXT[c] + dl[d] + DEXT[d]) {
                for (int k = 0; k < t.len; k++) mine[m++] = (Token){e->in[at + k], 0};
                changed = 1;
            } else if (trim && t.dist && t.len > MINLEN && ll[257 + c] && ll[e->in[at + t.len - 1]] &&
                       ll[257 + e->lcode[t.len - 1]] && dl[d] &&
                       ll[257 + e->lcode[t.len - 1]] + LEXT[e->lcode[t.len - 1]] + ll[e->in[at + t.len - 1]] < ll[257 + c] + LEXT[c]) {
                mine[m++] = (Token){(uint16_t)(t.len - 1), t.dist};   /* the last byte is cheaper as a literal */
                mine[m++] = (Token){e->in[at + t.len - 1], 0};
                changed = 1;
            } else if (trim && t.dist && t.len > MINLEN && ll[257 + c] && ll[e->in[at]] &&
                       ll[257 + e->lcode[t.len - 1]] && dl[d] &&
                       ll[257 + e->lcode[t.len - 1]] + LEXT[e->lcode[t.len - 1]] + ll[e->in[at]] < ll[257 + c] + LEXT[c]) {
                mine[m++] = (Token){e->in[at], 0};   /* the first byte is cheaper as a literal */
                mine[m++] = (Token){(uint16_t)(t.len - 1), t.dist};
                changed = 1;
            } else if (trim && t.dist && t.len > MINLEN + 1 && ll[257 + c] && ll[e->in[at + t.len - 1]] && ll[e->in[at + t.len - 2]] &&
                       ll[257 + e->lcode[t.len - 2]] && dl[d] &&
                       ll[257 + e->lcode[t.len - 2]] + LEXT[e->lcode[t.len - 2]] + ll[e->in[at + t.len - 1]] + ll[e->in[at + t.len - 2]] < ll[257 + c] + LEXT[c]) {
                mine[m++] = (Token){(uint16_t)(t.len - 2), t.dist};   /* the last two bytes are cheaper as literals */
                mine[m++] = (Token){e->in[at + t.len - 2], 0};
                mine[m++] = (Token){e->in[at + t.len - 1], 0};
                changed = 1;
            } else if (trim && t.dist && t.len > MINLEN + 1 && ll[257 + c] && ll[e->in[at]] && ll[e->in[at + 1]] &&
                       ll[257 + e->lcode[t.len - 2]] && dl[d] &&
                       ll[257 + e->lcode[t.len - 2]] + LEXT[e->lcode[t.len - 2]] + ll[e->in[at]] + ll[e->in[at + 1]] < ll[257 + c] + LEXT[c]) {
                mine[m++] = (Token){e->in[at], 0};   /* the first two bytes are cheaper as literals */
                mine[m++] = (Token){e->in[at + 1], 0};
                mine[m++] = (Token){(uint16_t)(t.len - 2), t.dist};
                changed = 1;
            } else mine[m++] = t;
            at += t.dist ? t.len : 1;
        }
        e->nt = m;
        if (!changed) break;
    }
    int hlit, hdist, hclen, nr;
    uint8_t cl[19], rs[318], rx[318];
    uint64_t hbits = header(ll, dl, &hlit, &hdist, &hclen, &nr, rs, rx, cl);
    /* also try codes from counts rounded to a power of two or flattened (smaller header): both codes, then each alone */
    uint64_t body = bits(lf, df, ll, dl);
    uint32_t tot = 0;
    for (int s = 0; s < 286; s++) tot += lf[s];
    for (int part = 0; part < 3; part++) for (int v = 0; v < 15; v++) {   /* log2 rounded 5 ways, or flattened */
        uint32_t sl[288] = {0}, sd[30] = {0};
        uint8_t ll2[288] = {0}, dl2[30], rs2[318], rx2[318], cl2[19];
        int hl2, hd2, hc2, nr2;
        double bias = v == 0 ? 0.5 : v == 1 ? 0.0 : v == 2 ? 1.0 : v == 3 ? 0.25 : 0.75;
        uint32_t flat = v == 5 ? 256 : v == 6 || v == 14 ? 64 : v == 7 ? 16 : 1u << 31; /* v 8 to 12: capped */
        int cap = v >= 13 ? 15 : v > 7 ? v > 11 ? 12 : v > 10 ? 10 : 29 - 2 * v : 15;
        for (int s = 0; s < 286; s++) sl[s] = !lf[s] ? (v >= 13 && s > 0 && s < 255 && lf[s - 1] && lf[s + 1]) : v == 13 ? lf[s] : v > 4 ? lf[s] + tot / flat : 1u << (int)(log2(lf[s]) + bias);
        for (int d = 0; d < 30; d++) sd[d] = !df[d] ? (v >= 13 && d > 0 && d < 29 && df[d - 1] && df[d + 1]) : v > 4 ? df[d] + tot / flat : 1u << (int)(log2(df[d]) + bias);
        if (part == 1) memcpy(ll2, ll, 286); else lengths(sl, 286, cap, ll2);
        if (part == 2) memcpy(dl2, dl, 30); else lengths(sd, 30, cap, dl2);
        if (!memcmp(ll2, ll, 286) && !memcmp(dl2, dl, 30)) continue;
        uint64_t h2 = header(ll2, dl2, &hl2, &hd2, &hc2, &nr2, rs2, rx2, cl2), b2 = bits(lf, df, ll2, dl2);
        if (h2 + b2 < hbits + body) {
            hbits = h2; body = b2; hlit = hl2; hdist = hd2; hclen = hc2; nr = nr2;
            memcpy(ll, ll2, sizeof ll); memcpy(dl, dl2, sizeof dl);
            memcpy(rs, rs2, sizeof rs); memcpy(rx, rx2, sizeof rx); memcpy(cl, cl2, sizeof cl);
        }
    }
    uint64_t extra = 0, dyn = 3 + 14 + hbits, fix = 3;
    for (int c = 0; c < 29; c++) extra += (uint64_t)lf[257 + c] * LEXT[c];
    for (int d = 0; d < 30; d++) { extra += (uint64_t)df[d] * DEXT[d]; fd[d] = 5; }
    for (int s = 0; s < 288; s++) fl[s] = s < 144 ? 8 : s < 256 ? 9 : s < 280 ? 7 : 8;
    for (int s = 0; s < 286; s++) { dyn += (uint64_t)lf[s] * ll[s]; fix += (uint64_t)lf[s] * fl[s]; }
    for (int d = 0; d < 30; d++) { dyn += (uint64_t)df[d] * dl[d]; fix += (uint64_t)df[d] * 5; }
    dyn += extra;
    fix += extra;
    size_t bytes = e->done - e->start, chunks = bytes ? (bytes + 65534) / 65535 : 1;
    uint64_t sto = chunks * 42 + 8 * (uint64_t)bytes;   /* header, padding and lengths, then the bytes */

    if (sto < dyn && sto < fix) {
        for (size_t k = 0, at = e->start; k < chunks; k++) {
            size_t len = bytes - (at - e->start) < 65535 ? bytes - (at - e->start) : 65535;
            put(&e->w, final && k == chunks - 1, 1);
            put(&e->w, 0, 2);
            align(&e->w);
            put(&e->w, (uint32_t)len, 16);
            put(&e->w, (uint32_t)~len & 0xffff, 16);
            if (e->w.pos + len <= e->w.cap) memcpy(e->w.out + e->w.pos, e->in + at, len);
            e->w.pos += len;
            at += len;
        }
    } else if (fix <= dyn) {
        put(&e->w, final, 1);
        put(&e->w, 1, 2);
        write_tokens(e, fl, fd);
    } else {
        uint16_t cc[19];
        codes(cl, 19, cc);
        put(&e->w, final, 1);
        put(&e->w, 2, 2);
        put(&e->w, hlit - 257, 5);
        put(&e->w, hdist - 1, 5);
        put(&e->w, hclen - 4, 4);
        for (int i = 0; i < hclen; i++) put(&e->w, cl[ORDER[i]], 3);
        for (int i = 0; i < nr; i++) {
            put(&e->w, cc[rs[i]], cl[rs[i]]);
            if (rs[i] >= 16) put(&e->w, rx[i], rs[i] == 16 ? 2 : rs[i] == 17 ? 3 : 7);
        }
        write_tokens(e, ll, dl);
    }
    free(mine); free(old);
    e->start = e->done;
    e->nt = 0;
}

static void emit(Enc *e, int len, int dist) {
    e->tok[e->nt].len = (uint16_t)len;
    e->tok[e->nt].dist = (uint16_t)dist;
    e->nt++;
    e->done += dist ? len : 1;
}

static int fixed;   /* price a block as fixed too */
/* Estimated bits of one block: codes, extra bits, about 4 bits per used symbol (or the fixed code, if fixed). */
static uint64_t cost(const uint32_t *lf, const uint32_t *df) {
    uint8_t ll[288], dl[30];
    uint64_t bits = 10, fx = 3;
    lengths(lf, 286, 15, ll);
    lengths(df, 30, 15, dl);
    for (int s = 0; s < 286; s++) {
        int x = s > 256 ? LEXT[s - 257] : 0;
        bits += (uint64_t)lf[s] * (ll[s] + x) + 4 * (lf[s] > 0);
        fx += (uint64_t)lf[s] * ((s < 144 ? 8 : s < 256 ? 9 : s < 280 ? 7 : 8) + x);
    }
    for (int d = 0; d < 30; d++) {
        bits += (uint64_t)df[d] * (dl[d] + DEXT[d]) + 4 * (df[d] > 0);
        fx += (uint64_t)df[d] * (5 + DEXT[d]);
    }
    return fixed && fx < bits ? fx : bits;
}

static void count_tokens(Enc *e, const Token *t, int n, uint32_t *lf, uint32_t *df) {
    for (int i = 0; i < n; i++) {
        if (!t[i].dist) lf[t[i].len]++;
        else { lf[257 + e->lcode[t[i].len]]++; df[dcode(t[i].dist)]++; }
    }
}

#define CHUNK 256
static int mix = 16, dmix = 8, again;   /* entropy share of a price (literals, distances), 1/32 bit; second last pass */
/* Grow a block by a chunk while that is cheaper than a block of its own, merge neighbours while one block is
   cheaper than two, then slide the boundaries. Gives the block count, each block's start token (and the end) and counts. */
static int split(Enc *e, Token *all, int total, int *cut, uint32_t (*lc)[288], uint32_t (*dc)[30]) {
    int nb = 0, a = 0;
    do {
        uint32_t lf[288] = {0}, df[30] = {0};
        int b = a + CHUNK < total ? a + CHUNK : total;
        count_tokens(e, all + a, b - a, lf, df);
        lf[256] = 1;
        uint64_t have = cost(lf, df);   /* the block so far, priced once per change */
        while (b < total) {
            uint32_t nf[288] = {0}, nd[30] = {0}, mf[288], md[30];
            int c = b + CHUNK < total ? b + CHUNK : total;
            count_tokens(e, all + b, c - b, nf, nd);
            nf[256] = 1;
            for (int s = 0; s < 288; s++) mf[s] = lf[s] + nf[s] - (s == 256);
            for (int d = 0; d < 30; d++) md[d] = df[d] + nd[d];
            uint64_t joined = cost(mf, md);
            if (joined > have + cost(nf, nd)) break;
            have = joined;
            memcpy(lf, mf, sizeof lf);
            memcpy(df, md, sizeof df);
            b = c;
        }
        cut[nb] = a;
        memcpy(lc[nb], lf, sizeof lf);
        memcpy(dc[nb], df, sizeof df);
        nb++;
        a = b;
    } while (a < total);
    cut[nb] = total;
    for (int k = 0; k + 1 < nb;) {
        uint32_t mf[288], md[30];
        for (int s = 0; s < 288; s++) mf[s] = lc[k][s] + lc[k + 1][s] - (s == 256);
        for (int d = 0; d < 30; d++) md[d] = dc[k][d] + dc[k + 1][d];
        if (cost(mf, md) <= cost(lc[k], dc[k]) + cost(lc[k + 1], dc[k + 1])) {
            memcpy(lc[k], mf, sizeof mf);
            memcpy(dc[k], md, sizeof md);
            memmove(lc + k + 1, lc + k + 2, sizeof(uint32_t[288]) * (nb - k - 2));
            memmove(dc + k + 1, dc + k + 2, sizeof(uint32_t[30]) * (nb - k - 2));
            memmove(cut + k + 1, cut + k + 2, sizeof(int) * (nb - k - 1));
            nb--;
            if (k) k--;
        } else k++;
    }
    for (int k = 0; k < nb && nb < total / CHUNK + 1; k++) {   /* try splitting a block at its quarter points */
        int a = cut[k], n = cut[k + 1] - a, best_at = 0;
        uint64_t best_cost = cost(lc[k], dc[k]);
        uint32_t bf[288], bd[30], af[288], ad[30], pf[288], pd[30];
        for (int q = 1; q < 4 && n >= 8; q++) {
            int at = a + n * q / 4;
            memset(af, 0, sizeof af); memset(ad, 0, sizeof ad);
            count_tokens(e, all + a, at - a, af, ad);
            af[256] = 1;
            for (int s = 0; s < 288; s++) pf[s] = lc[k][s] + (s == 256) - af[s];
            for (int d = 0; d < 30; d++) pd[d] = dc[k][d] - ad[d];
            uint64_t c = cost(af, ad) + cost(pf, pd);
            if (c < best_cost) { best_cost = c; best_at = at; memcpy(bf, af, sizeof bf); memcpy(bd, ad, sizeof bd); }
        }
        if (!best_at) continue;
        for (int s = 0; s < 288; s++) pf[s] = lc[k][s] + (s == 256) - bf[s];
        for (int d = 0; d < 30; d++) pd[d] = dc[k][d] - bd[d];
        memmove(lc + k + 2, lc + k + 1, sizeof(uint32_t[288]) * (nb - k - 1));
        memmove(dc + k + 2, dc + k + 1, sizeof(uint32_t[30]) * (nb - k - 1));
        memmove(cut + k + 2, cut + k + 1, sizeof(int) * (nb - k));
        memcpy(lc[k], bf, sizeof bf); memcpy(dc[k], bd, sizeof bd);
        memcpy(lc[k + 1], pf, sizeof pf); memcpy(dc[k + 1], pd, sizeof pd);
        cut[k + 1] = best_at;
        nb++;
    }
    for (int k = 0; k + 1 < nb; k++)   /* slide each boundary by shrinking steps while the two blocks get cheaper */
        for (int step = 128; step >= 1; step /= 2)
            for (int dir = -1, moved = 1; moved || dir < 0;) {
                if (!moved) { dir = 1; moved = 1; }
                int at = cut[k + 1] + dir * step;
                moved = 0;
                if (at <= cut[k] || at >= cut[k + 2]) { if (dir > 0) break; dir = 1; moved = 1; continue; }
                uint32_t mf[288] = {0}, md[30] = {0}, af[288], ad[30], bf[288], bd[30];
                if (dir < 0) count_tokens(e, all + at, cut[k + 1] - at, mf, md);
                else count_tokens(e, all + cut[k + 1], at - cut[k + 1], mf, md);
                for (int s = 0; s < 288; s++) { af[s] = lc[k][s] + dir * (int)mf[s]; bf[s] = lc[k + 1][s] - dir * (int)mf[s]; }
                for (int d = 0; d < 30; d++) { ad[d] = dc[k][d] + dir * (int)md[d]; bd[d] = dc[k + 1][d] - dir * (int)md[d]; }
                if (cost(af, ad) + cost(bf, bd) < cost(lc[k], dc[k]) + cost(lc[k + 1], dc[k + 1])) {
                    memcpy(lc[k], af, sizeof af); memcpy(dc[k], ad, sizeof ad);
                    memcpy(lc[k + 1], bf, sizeof bf); memcpy(dc[k + 1], bd, sizeof bd);
                    cut[k + 1] = at;
                    moved = 1;
                } else if (dir < 0) { dir = 1; moved = 1; } else break;
            }
    return nb;
}

/* Write all tokens, each block in its own best form. */
static void write_all(Enc *e, Token *all, int total) {
    int maxb = total / CHUNK + 1, *cut = malloc(sizeof(int) * (maxb + 1));
    uint32_t (*lc)[288] = malloc(sizeof(uint32_t[288]) * maxb), (*dc)[30] = malloc(sizeof(uint32_t[30]) * maxb);
    if (!cut || !lc || !dc) { free(cut); free(lc); free(dc); return; }
    int nb = split(e, all, total, cut, lc, dc);
    size_t at = 0;
    for (int k = 0; k < nb; k++) {
        size_t bytes = 0;
        for (int i = cut[k]; i < cut[k + 1]; i++) bytes += all[i].dist ? all[i].len : 1;
        e->tok = all + cut[k]; e->nt = cut[k + 1] - cut[k]; e->start = at; e->done = at + bytes;
        write_block(e, k == nb - 1);
        at += bytes;
    }
    free(cut); free(lc); free(dc);
}

static uint64_t total_cost(Enc *e, Token *all, int total) {   /* estimated bits of the whole file, split into blocks */
    int maxb = total / CHUNK + 1, *cut = malloc(sizeof(int) * (maxb + 1));
    uint32_t (*lc)[288] = malloc(sizeof(uint32_t[288]) * maxb), (*dc)[30] = malloc(sizeof(uint32_t[30]) * maxb);
    uint64_t sum = 0;
    int nb = cut && lc && dc ? split(e, all, total, cut, lc, dc) : 0;
    for (int k = 0; k < nb; k++) sum += cost(lc[k], dc[k]);
    free(cut); free(lc); free(dc);
    return nb ? sum : ~0ull;
}

static uint32_t hash(const uint8_t *p) { return ((uint32_t)p[0] << 16 | p[1] << 8 | p[2]) * 2654435761u >> (32 - HBITS); }

static void insert(Enc *e, size_t i) {
    if (i + MINLEN > e->n) return;
    uint32_t h = hash(e->in + i);
    e->prev[i & (WSIZE - 1)] = e->head[h];
    e->head[h] = (int32_t)i;
}

/* Length of the common prefix of a and b, at most most, comparing 8 bytes at a time. */
static int common(const uint8_t *a, const uint8_t *b, int most) {
    int len = 0;
    while (len + 8 <= most) {
        uint64_t x, y;
        memcpy(&x, a + len, 8); memcpy(&y, b + len, 8);
        if (x != y) return len + (__builtin_ctzll(x ^ y) >> 3);
        len += 8;
    }
    while (len < most && a[len] == b[len]) len++;
    return len;
}

/* The longest earlier copy of the bytes at i, trying at most chain positions, then add i to its chain. */
static int find(Enc *e, size_t i, int chain, int nice, int *dist) {
    if (i + MINLEN > e->n) return 0;
    const uint8_t *a = e->in + i;
    int best = 0, most = e->n - i < MAXLEN ? (int)(e->n - i) : MAXLEN;
    for (int32_t c = e->head[hash(a)]; c >= 0 && (int64_t)i - c <= WSIZE && chain-- > 0; c = e->prev[c & (WSIZE - 1)]) {
        const uint8_t *b = e->in + c;
        if (b[best] != a[best]) continue;   /* cannot be longer than the best so far */
        int len = common(a, b, most);
        if (len > best) {
            best = len;
            *dist = (int)(i - c);
            if (len >= nice || len == most) break;
        }
    }
    insert(e, i);
    return best >= MINLEN ? best : 0;
}

/* Optimal parse: price symbols from the previous parse, find the cheapest path (nearest distance per length), repeat. */
#define BAIL { free(best); free(pl); free(pd); free(res); free(off); free(hit); return total; }
static int optimal(Enc *e, Token *all, int total, int chain, int nice, int passes) {
    size_t n = e->n;
    uint32_t *best = malloc(sizeof(uint32_t) * (n + 1));
    uint16_t *pl = malloc(2 * (n + 1)), *pd = malloc(2 * (n + 1));
    Token *res = malloc(sizeof(Token) * (n + 1));
    size_t *off = malloc(sizeof(size_t) * (n + 2)), used = 0, room = 1 << 20;
    Token *hit = malloc(sizeof(Token) * room);
    if (!best || !pl || !pd || !res || !off || !hit) BAIL
    for (int pass = 0; pass < passes; pass++) {
        int maxb = total / CHUNK + 1, nb = 1, *cut = malloc(sizeof(int) * (maxb + 1));
        uint32_t (*bl)[288] = malloc(sizeof(uint32_t[288]) * maxb), (*bd)[30] = malloc(sizeof(uint32_t[30]) * maxb);
        size_t *edge = malloc(sizeof(size_t) * (maxb + 1));
        Price *pr = malloc(sizeof(Price) * maxb);
        if (!cut || !bl || !bd || !edge || !pr) { free(cut); free(bl); free(bd); free(edge); free(pr); BAIL }
        if (pass == passes - 1 && (passes > 3 || again)) {
            nb = split(e, all, total, cut, bl, bd);
            size_t at = 0;
            for (int k = 0; k < nb; k++) {
                edge[k] = at;
                for (int j = cut[k]; j < cut[k + 1]; j++) at += all[j].dist ? all[j].len : 1;
            }
            edge[nb] = n;
        } else {
            memset(bl[0], 0, sizeof bl[0]);
            memset(bd[0], 0, sizeof bd[0]);
            count_tokens(e, all, total, bl[0], bd[0]);
            bl[0][256] = 1;
        }
        for (int k = 0; k < nb; k++) {
            /* prices in 1/32 bit: entropy of a symbol's share blended with its real code length */
            double lsum = 0, dsum = 0;
            for (int s = 0; s < 286; s++) lsum += bl[k][s];
            for (int d = 0; d < 30; d++) dsum += bd[k][d];
            uint32_t lp[286], dp[30];
            uint8_t hl[288], hd[30];
            lengths(bl[k], 286, 15, hl);
            lengths(bd[k], 30, 15, hd);
            for (int s = 0; s < 286; s++) lp[s] = bl[k][s] ? (uint32_t)(mix * log2(lsum / bl[k][s]) + (32 - mix) * hl[s] + 0.5) : 9 * 32;
            for (int d = 0; d < 30; d++) dp[d] = bd[k][d] ? (uint32_t)(dmix * log2(dsum / bd[k][d]) + (32 - dmix) * hd[d] + 0.5) : 7 * 32;
            for (int s = 0; s < 256; s++) pr[k].lit[s] = lp[s];
            for (int l = MINLEN; l <= MAXLEN; l++) { int c = e->lcode[l]; pr[k].lc[l] = lp[257 + c] + 32 * LEXT[c]; }
            for (int d = 0; d < 30; d++) pr[k].dc[d] = dp[d] + 32 * DEXT[d];
        }
        free(cut); free(bl); free(bd);
        int blk = 0;
        const uint32_t *lit = pr[0].lit, *lc = pr[0].lc, *dc = pr[0].dc;
        memset(e->head, 0xff, sizeof(int32_t) << HBITS);
        memset(e->prev, 0xff, sizeof(int32_t) * WSIZE);
        for (size_t i = 0; i <= n; i++) best[i] = 0xffffffffu;
        best[0] = 0;
        for (size_t i = 0; i < n; i++) {
            uint32_t base = best[i];
            while (blk + 1 < nb && i >= edge[blk + 1]) {
                blk++;
                lit = pr[blk].lit; lc = pr[blk].lc; dc = pr[blk].dc;
            }
            if (base == 0xffffffffu) { off[i] = used; off[i + 1] = used; continue; }   /* jumped over in pass 0 */
            if (base + lit[e->in[i]] < best[i + 1]) { best[i + 1] = base + lit[e->in[i]]; pl[i + 1] = 1; pd[i + 1] = 0; }
            if (pass) {
                int l = MINLEN;
                for (size_t k = off[i]; k < off[i + 1]; k++)
                    for (; l <= hit[k].len; l++) {
                        uint32_t c = base + lc[l] + dc[dcode(hit[k].dist)];
                        if (c <= best[i + l]) { best[i + l] = c; pl[i + l] = (uint16_t)l; pd[i + l] = hit[k].dist; }
                    }
                continue;
            }
            off[i] = used;
            if (i + MINLEN > n) { off[i + 1] = used; continue; }
            const uint8_t *a = e->in + i;
            int most = n - i < MAXLEN ? (int)(n - i) : MAXLEN, top = MINLEN - 1, left = chain;
            uint16_t md[MAXLEN + 2];
            for (int32_t c = e->head[hash(a)]; c >= 0 && (int64_t)i - c <= WSIZE && left-- > 0; c = e->prev[c & (WSIZE - 1)]) {
                const uint8_t *b = e->in + c;
                if (top >= MINLEN && b[top] != a[top]) continue;   /* cannot give a longer length */
                int len = common(a, b, most);
                for (; top < len; top++) md[top + 1] = (uint16_t)(i - c);
                if (len == most) break;
            }
            for (int l = MINLEN; l <= top; l++) {
                uint32_t c = base + lc[l] + dc[dcode(md[l])];
                if (c < best[i + l]) { best[i + l] = c; pl[i + l] = (uint16_t)l; pd[i + l] = md[l]; }
                if (l == top || md[l + 1] != md[l]) {
                    if (used == room) {
                        Token *bigger = realloc(hit, sizeof(Token) * (room *= 2));
                        if (!bigger) BAIL
                        hit = bigger;
                    }
                    hit[used++] = (Token){(uint16_t)l, md[l]};
                }
            }
            off[i + 1] = used;
            insert(e, i);
            if (top >= nice && nice < MAXLEN) {   /* a long match: take it whole, do not search inside */
                for (int j = 1; j < top; j++) { off[i + j] = off[i + j + 1] = used; insert(e, i + j); }
                i += top - 1;
            }
        }
        int k = 0;
        for (size_t i = n; i > 0; i -= pl[i]) res[k++] = (Token){pl[i], pd[i]};
        total = k;
        free(edge); free(pr);
        size_t at = 0;
        for (int j = 0; j < k; j++) {
            all[j] = res[k - 1 - j];
            if (!all[j].dist) all[j].len = e->in[at];
            at += all[j].dist ? all[j].len : 1;
        }
    }
    BAIL
}

size_t encode(const uint8_t *in, size_t n, uint8_t *out, size_t cap, int good, int lazy, int nice, int chain, int passes, int second) {
    Enc e = {in, n, 0, 0, malloc(sizeof(int32_t) << HBITS), malloc(sizeof(int32_t) * WSIZE),
             malloc(sizeof(Token) * (n + 1)), 0, {out, cap, 0, 0, 0}, {0}};
    if (!e.head || !e.prev || !e.tok) { free(e.head); free(e.prev); free(e.tok); return 0; }
    memset(e.head, 0xff, sizeof(int32_t) << HBITS);
    memset(e.prev, 0xff, sizeof(int32_t) * WSIZE);
    for (int c = 0; c < 29; c++)
        for (int l = LBASE[c]; l < LBASE[c] + (1 << LEXT[c]) && l <= MAXLEN; l++) e.lcode[l] = (uint8_t)c;

    fixed = second > 1;
    trim = second > 1;
    if (second > 2) mix = 18;
    if (second == 2) dmix = 16;
    Token *all = e.tok;
    int have = 0, prev_len = 0, prev_dist = 0;   /* a match found at i - 1 and not yet sent */
    for (size_t i = 0; i < n;) {
        int dist = 0, len = 0;
        if (!have || prev_len < lazy) len = find(&e, i, have && prev_len >= good ? chain / 4 : chain, nice, &dist);
        else insert(&e, i);
        if (len == MINLEN && dist > (passes > 1 ? 6144 : 8192)) len = 0;   /* a short, far match costs more bits than it saves */
        if (have && prev_len >= MINLEN && len <= prev_len) {   /* the match at i - 1 is at least as long: send it */
            emit(&e, prev_len, prev_dist);
            for (size_t j = i + 1; j < i - 1 + prev_len; j++) insert(&e, j);
            i += prev_len - 1;
            have = 0;
        } else {
            if (have) emit(&e, in[i - 1], 0);
            have = 1, prev_len = len, prev_dist = dist;
            i++;
        }
    }
    if (have) emit(&e, in[n - 1], 0);
    if (passes) e.nt = optimal(&e, all, e.nt, chain < 512 ? chain : 512, nice, passes);
    if (second & 1) {   /* a re-priced last pass, kept if the estimate shrinks */
        Token *keep = malloc(sizeof(Token) * (e.nt + 1));
        int kept = e.nt;
        if (keep) memcpy(keep, all, sizeof(Token) * kept);
        uint64_t before = keep ? total_cost(&e, all, kept) : 0;
        mix = 6; again = 1;
        if (keep) e.nt = optimal(&e, all, kept, chain * 4, nice, 1);
        if (keep && total_cost(&e, all, e.nt) >= before) { memcpy(all, keep, sizeof(Token) * kept); e.nt = kept; }
        free(keep);
    }
    write_all(&e, all, e.nt);
    align(&e.w);
    free(e.head); free(e.prev); free(all);
    return e.w.pos <= cap ? e.w.pos : 0;
}
"""
BUILD = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'build')
_lib = None


def build(folder):
    """Compile C_SOURCE into folder. The judge calls this once, off the clock, and puts the result in BUILD."""
    source, shared = os.path.join(folder, 'codec.c'), os.path.join(folder, 'codec.so')
    with open(source, 'w') as f:
        f.write(C_SOURCE)
    subprocess.run(['cc', '-O2', '-shared', '-fPIC', '-o', shared, source, '-lm'], check=True)


def library():
    """The compiled C, loaded once per process. Used outside the judge, it builds into a temporary folder first."""
    global _lib
    if _lib is None:
        if os.path.exists(os.path.join(BUILD, 'codec.so')):
            _lib = ctypes.CDLL(os.path.join(BUILD, 'codec.so'))
        else:
            with tempfile.TemporaryDirectory() as folder:
                build(folder)
                _lib = ctypes.CDLL(os.path.join(folder, 'codec.so'))
        _lib.encode.restype = ctypes.c_size_t
        _lib.encode.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t] + [ctypes.c_int] * 6
    return _lib


def compress(data: bytes, level: str) -> bytes:
    good, lazy, nice, chain, passes, second = LEVELS[level]
    cap = len(data) + len(data) // 8 + 1024  # more than a stored stream needs, which is the worst case
    out = ctypes.create_string_buffer(cap)
    size = library().encode(data, len(data), out, cap, good, lazy, nice, chain, passes, second)
    if not size:
        raise MemoryError('the encoder ran out of memory or output space')
    return out.raw[:size]
