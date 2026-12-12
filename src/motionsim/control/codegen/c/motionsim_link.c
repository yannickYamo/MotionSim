/* motionsim_link.c: the target's side of the link (see motionsim_link.h for the frames). */
#include "motionsim_link.h"

#include <string.h>

#define HEAD 6 /* sync (2), len (2), cmd, seq */
#define FRAME (HEAD + MS_LINK_MOST + 2)

enum { HUNT = 0, SYNC, LEN0, LEN1, BODY, CRC0, CRC1 };

static struct {
    int state, answered;
    uint16_t len, got, crc;
    uint8_t rx[2 + MS_LINK_MOST];    /* cmd, seq, payload */
    uint8_t answer[FRAME];           /* the last answer, sent again for a request asked again */
    size_t answer_n;
    uint8_t last_cmd, last_seq;
    uint8_t data[HEAD + 4 + MS_LINK_MOST_STREAMED * 8 + 2];
    uint32_t ticks, most, steps;
    int running;
    uint16_t every, places[MS_LINK_MOST_STREAMED];
    uint8_t count;
    uint32_t sample, until;
} L; /* all nought: hunting, nothing answered yet */

static uint16_t crc_on(uint16_t crc, const uint8_t *p, size_t n) {
    size_t i;
    int b;
    for (i = 0; i < n; i++) {
        crc ^= (uint16_t)((uint16_t)p[i] << 8);
        for (b = 0; b < 8; b++) crc = (uint16_t)((crc & 0x8000u) ? ((unsigned)crc << 1) ^ 0x1021u : ((unsigned)crc << 1));
    }
    return crc;
}

static void put16(uint8_t *p, uint32_t v) {
    p[0] = (uint8_t)(v & 0xFFu);
    p[1] = (uint8_t)((v >> 8) & 0xFFu);
}

static void put32(uint8_t *p, uint32_t v) {
    put16(p, v & 0xFFFFu);
    put16(p + 2, v >> 16);
}

static uint32_t get16(const uint8_t *p) { return (uint32_t)p[0] | ((uint32_t)p[1] << 8); }

static size_t put_real(uint8_t *p, ms_real x) {
    if (sizeof(ms_real) == 8) {
        uint64_t u;
        memcpy(&u, &x, 8);
        put32(p, (uint32_t)(u & 0xFFFFFFFFu));
        put32(p + 4, (uint32_t)(u >> 32));
    } else {
        uint32_t u;
        memcpy(&u, &x, 4);
        put32(p, u);
    }
    return sizeof(ms_real);
}

static ms_real get_real(const uint8_t *p) {
    ms_real x;
    if (sizeof(ms_real) == 8) {
        uint64_t u = (uint64_t)(get16(p) | (get16(p + 2) << 16));
        u |= (uint64_t)(get16(p + 4) | (get16(p + 6) << 16)) << 32;
        memcpy(&x, &u, 8);
    } else {
        uint32_t u = get16(p) | (get16(p + 2) << 16);
        memcpy(&x, &u, 4);
    }
    return x;
}

/* A frame around `n` bytes of payload already at buf + HEAD: its head and CRC written. */
static size_t framed(uint8_t *buf, uint8_t cmd, uint8_t seq, size_t n) {
    uint16_t crc;
    buf[0] = 0xA5u;
    buf[1] = 0x5Au;
    put16(buf + 2, (uint32_t)(n + 2));
    buf[4] = cmd;
    buf[5] = seq;
    crc = crc_on(0xFFFFu, buf + 2, n + 4);
    put16(buf + HEAD + n, crc);
    return HEAD + n + 2;
}

static void answer(uint8_t cmd, uint8_t seq, size_t n) {
    L.answer_n = framed(L.answer, cmd, seq, n);
    L.last_cmd = cmd;
    L.last_seq = seq;
    L.answered = 1;
    ms_link_send(L.answer, L.answer_n);
}

static void refuse(uint8_t code, uint8_t cmd, uint8_t seq) {
    uint8_t buf[HEAD + 2 + 2];
    buf[HEAD] = code;
    buf[HEAD + 1] = cmd;
    ms_link_send(buf, framed(buf, '!', seq, 2));
}

static int named(const uint8_t *p, uint16_t n) {
    uint16_t k;
    if (n < 1 || (uint16_t)(1 + p[0]) > n) return -1;
    for (k = 0; k < ms_link_n_params; k++) {
        const char *name = ms_link_params[k].name;
        if (strlen(name) == p[0] && memcmp(name, p + 1, p[0]) == 0) return (int)k;
    }
    return -1;
}

static uint16_t names_crc(void) {
    uint16_t crc = 0xFFFFu, k;
    for (k = 0; k < ms_link_n_params; k++) {
        const char *name = ms_link_params[k].name;
        crc = crc_on(crc, (const uint8_t *)name, strlen(name) + 1);
    }
    return crc;
}

static size_t hello(uint8_t *out) {
    out[0] = MS_LINK_VERSION;
    out[1] = (uint8_t)sizeof(ms_real);
    put16(out + 2, ms_link_n_in);
    put16(out + 4, ms_link_n_back);
    put16(out + 6, ms_link_n_params);
    put32(out + 8, ms_link_tick_hz);
    put_real(out + 12, ms_link_ts);
    put16(out + 12 + sizeof(ms_real), names_crc());
    return 14 + sizeof(ms_real);
}

static void stepped(void) {
    uint32_t dt = ms_link_law_step();
    L.ticks = dt;
    if (dt > L.most) L.most = dt;
    L.steps++;
}

static size_t step(const uint8_t *p, uint16_t n, uint8_t *out) {
    uint16_t k;
    if (n != ms_link_n_in * sizeof(ms_real)) return (size_t)-1;
    for (k = 0; k < ms_link_n_in; k++) ms_link_in[k] = get_real(p + k * sizeof(ms_real));
    stepped();
    put32(out, L.ticks);
    for (k = 0; k < ms_link_n_back; k++) put_real(out + 4 + k * sizeof(ms_real), ms_link_back[k]);
    return 4 + (size_t)ms_link_n_back * sizeof(ms_real);
}

static size_t set_or_get(uint8_t cmd, const uint8_t *p, uint16_t n, uint8_t *out) {
    int k = named(p, n);
    size_t at = (size_t)(1 + (n > 0 ? p[0] : 0));
    if (k < 0) return (size_t)-1;
    if (cmd == 'P') {
        if (n != at + sizeof(ms_real)) return (size_t)-2;
        *ms_link_params[k].value = get_real(p + at);
    }
    put16(out, (uint32_t)k);
    put_real(out + 2, *ms_link_params[k].value);
    if (cmd == 'G') return 2 + sizeof(ms_real);
    put32(out + 2 + sizeof(ms_real), L.sample);
    return 6 + sizeof(ms_real);
}

static size_t run_free(const uint8_t *p, uint16_t n) {
    uint8_t k;
    if (n < 7 || n != 7 + 2 * p[6] || p[6] > MS_LINK_MOST_STREAMED) return (size_t)-2;
    for (k = 0; k < p[6]; k++) {
        L.places[k] = (uint16_t)get16(p + 7 + 2 * k);
        if (L.places[k] >= ms_link_n_back + ms_link_n_in) return (size_t)-1;
    }
    L.every = (uint16_t)(get16(p) ? get16(p) : 1);
    L.until = get16(p + 2) | (get16(p + 4) << 16);
    L.count = p[6];
    L.sample = 0;
    L.running = 1;
    return 0;
}

static size_t timed(uint8_t *out) {
    put32(out, L.ticks);
    put32(out + 4, L.most);
    put32(out + 8, ms_link_tick_hz);
    put32(out + 12, L.steps);
    return 16;
}

/* What a whole frame asks, done: the length of the answer's payload, or a refusal's code
 * as a negative. */
static long acted(uint8_t cmd, const uint8_t *p, uint16_t n, uint8_t *out) {
    size_t r = 0;
    if (L.running && (cmd == 'S' || cmd == 'I' || cmd == 'W' || cmd == 'R')) return -MS_LINK_RUNNING;
    switch (cmd) {
    case 'H': return (long)hello(out);
    case 'I': if (n != 0) return -MS_LINK_BAD_LENGTH; ms_link_law_init(); L.most = L.steps = 0; return 0;
    case 'W': {
        ms_real w[7];
        int k;
        if (n != 7 * sizeof(ms_real)) return -MS_LINK_BAD_LENGTH;
        for (k = 0; k < 7; k++) w[k] = get_real(p + (size_t)k * sizeof(ms_real));
        ms_link_law_init();
        ms_link_law_warm(w);
        L.most = L.steps = 0;
        return 0;
    }
    case 'S': r = step(p, n, out); break;
    case 'P': case 'G': r = set_or_get(cmd, p, n, out); break;
    case 'T': return (long)timed(out);
    case 'R': r = run_free(p, n); break;
    case 'X': put32(out, L.sample); L.running = 0; return 4;
    default: return -MS_LINK_UNKNOWN;
    }
    if (r == (size_t)-1) return cmd == 'S' ? -MS_LINK_BAD_LENGTH : -MS_LINK_NO_SUCH;
    if (r == (size_t)-2) return -MS_LINK_BAD_LENGTH;
    return (long)r;
}

static void whole(void) {
    uint8_t cmd = L.rx[0], seq = L.rx[1];
    long r;
    if (L.answered && cmd != 'H' && cmd == L.last_cmd && seq == L.last_seq) {
        ms_link_send(L.answer, L.answer_n); /* asked again: the answer was lost on the way */
        return;
    }
    r = acted(cmd, L.rx + 2, (uint16_t)(L.len - 2), L.answer + HEAD);
    if (r < 0) {
        refuse((uint8_t)-r, cmd, seq);
        return;
    }
    answer(cmd, seq, (size_t)r);
}

static void took(uint8_t b) {
    switch (L.state) {
    case HUNT: L.state = b == 0xA5u ? SYNC : HUNT; break;
    case SYNC: L.state = b == 0x5Au ? LEN0 : (b == 0xA5u ? SYNC : HUNT); break;
    case LEN0: L.len = b; L.crc = crc_on(0xFFFFu, &b, 1); L.state = LEN1; break;
    case LEN1:
        L.len = (uint16_t)(L.len | (b << 8));
        L.crc = crc_on(L.crc, &b, 1);
        L.got = 0;
        L.state = (L.len < 2 || L.len > 2 + MS_LINK_MOST) ? HUNT : BODY;
        break;
    case BODY:
        L.rx[L.got++] = b;
        L.crc = crc_on(L.crc, &b, 1);
        if (L.got == L.len) L.state = CRC0;
        break;
    case CRC0: L.got = b; L.state = CRC1; break;
    default:
        L.state = HUNT;
        if ((uint16_t)(L.got | (b << 8)) == L.crc) whole();
        else refuse(MS_LINK_BAD_CRC, L.rx[0], L.rx[1]);
    }
}

void ms_link_feed(const uint8_t *bytes, size_t n) {
    size_t i;
    for (i = 0; i < n; i++) took(bytes[i]);
}

static void streamed(void) {
    uint8_t k;
    size_t at = HEAD + 4;
    put32(L.data + HEAD, L.sample);
    for (k = 0; k < L.count; k++) {
        uint16_t place = L.places[k];
        at += put_real(L.data + at, place < ms_link_n_back ? ms_link_back[place] : ms_link_in[place - ms_link_n_back]);
    }
    ms_link_send(L.data, framed(L.data, 'D', 0, at - HEAD));
}

int ms_link_sample(void) {
    if (!L.running) return 0;
    ms_link_sense(ms_link_in);
    stepped();
    ms_link_drive(ms_link_back);
    if (L.sample % L.every == 0) streamed();
    L.sample++;
    if (L.until != 0 && L.sample >= L.until) {
        uint8_t buf[HEAD + 4 + 2];
        L.running = 0;
        put32(buf + HEAD, L.sample);
        ms_link_send(buf, framed(buf, 'E', 0, 4));
    }
    return 1;
}

int ms_link_running(void) { return L.running; }
