/* Bản C của ba routine trong cổng quyết định sasm: vừa là chuẩn đúng sai, vừa là mốc tốc độ. */
#include "gate.h"

uint64_t *c_map_slot(const gate_map *m, uint64_t key) {
    uint64_t i = key * 0x9E3779B97F4A7C15u >> 32 & m->mask;
    for (;; i = (i + 1) & m->mask) {
        gate_slot *s = m->slots + i;
        if (s->key == key || !s->key) return &s->key;
    }
}

int64_t c_find(const uint16_t *hay, uint64_t n, const uint16_t *needle, uint64_t k) {
    if (!k) return 0;
    if (k > n) return -1;
    const uint16_t *last = hay + (n - k);
    for (const uint16_t *p = hay; p <= last; p++) {
        if (*p != *needle) continue;
        uint64_t j = 1;
        while (j < k && p[j] == needle[j]) j++;
        if (j == k) return p - hay;
    }
    return -1;
}

const uint8_t gate_class[128] = {
    ['\t'] = SP, ['\n'] = SP, ['\r'] = SP, [' '] = SP,
    ['0'] = DG | CT, ['1'] = DG | CT, ['2'] = DG | CT, ['3'] = DG | CT, ['4'] = DG | CT,
    ['5'] = DG | CT, ['6'] = DG | CT, ['7'] = DG | CT, ['8'] = DG | CT, ['9'] = DG | CT,
#define A(c) [c] = ID | CT, [c + 32] = ID | CT
    A('A'), A('B'), A('C'), A('D'), A('E'), A('F'), A('G'), A('H'), A('I'), A('J'), A('K'), A('L'), A('M'),
    A('N'), A('O'), A('P'), A('Q'), A('R'), A('S'), A('T'), A('U'), A('V'), A('W'), A('X'), A('Y'), A('Z'),
    ['_'] = ID | CT, ['$'] = ID | CT, ['.'] = DT | CT, [':'] = CT, ['!'] = CT, ['"'] = QT, ['<'] = RL, ['>'] = RL,
};

gate_token *c_lex(const uint16_t *src, uint64_t len, gate_token *out) {
    const uint16_t *p = src, *end = src + len;
#define DIGIT(c) ((uint32_t)(c) - '0' < 10)
    while (p < end) {
        const uint16_t *start = p;
        uint32_t c = *p++, kind;
        uint8_t f = c < 128 ? gate_class[c] : ID;
        if (f & SP) continue;
        if (f & ID) {
            while (p < end && (*p >= 128 || gate_class[*p] & CT)) p++;
            kind = TK_NAME;
        } else if (f & (DG | DT)) {
            while (p < end && *p < 128 && gate_class[*p] & (DG | DT)) p++;
            if (p < end && (*p | 32) == 'e') {
                const uint16_t *q = p + 1;
                if (q < end && (*q == '+' || *q == '-')) q++;
                if (q < end && DIGIT(*q)) {
                    do q++; while (q < end && DIGIT(*q));
                    p = q;
                }
            }
            kind = TK_NUMBER;
        } else if (f & QT) {
            kind = TK_BAD;
            while (p < end) {
                if (*p++ != '"') continue;
                if (p < end && *p == '"') { p++; continue; }
                kind = TK_STRING;
                break;
            }
        } else {
            if (f & RL && p < end && (*p == '=' || (c == '<' && *p == '>'))) p++;
            kind = TK_OP;
        }
        *out++ = (gate_token){ kind, (uint32_t)(start - src), (uint32_t)(p - start) };
    }
    return out;
}
