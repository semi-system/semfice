/* Cổng quyết định sasm: kiểm tra ba bản cho cùng kết quả rồi đo thời gian. */
#include "../harness/harness.h"
#include "gate.h"
#if defined(__x86_64__)
#include <cpuid.h>
#endif

typedef uint64_t *(*map_fn)(const gate_map *, uint64_t);
typedef int64_t (*find_fn)(const uint16_t *, uint64_t, const uint16_t *, uint64_t);
typedef gate_token *(*lex_fn)(const uint16_t *, uint64_t, gate_token *);
static const map_fn maps[] = { c_map_slot, h_map_slot, s_map_slot };
static const find_fn finds[] = { c_find, h_find, s_find };
static const lex_fn lexes[] = { c_lex, h_lex, s_lex };

static volatile uint64_t sink;
enum { KEYS = 1 << 12, BIG = 1 << 21, TEXT = 1 << 13 };
static uint64_t g_keys[BIG];
static uint16_t g_text[TEXT], g_formula[TEXT * 4];
static size_t g_flen;
static gate_token g_tok[3][TEXT * 4];

static int cmp(const void *a, const void *b) {
    double x = *(const double *)a, y = *(const double *)b;
    return (x > y) - (x < y);
}

static gate_map fill(uint64_t n, uint64_t cap) {
    gate_map m = { calloc(cap, sizeof(gate_slot)), cap - 1 };
    if (!m.slots) exit(2);
    for (uint64_t i = 0; i < n; i++) *c_map_slot(&m, g_keys[i]) = g_keys[i];
    return m;
}

/* Công thức giống thật: tham chiếu, hàm, số, chuỗi, toán tử. */
static void make_formula(void) {
    static const char *part[] = { "SUM(", "A1:B20", "$C$7", "Sheet2!D4", "3.14159", "1.5e-10", "42", "\"giá \"\"trị\"\"\"",
                                  "+", "-", "*", "/", "<=", "<>", "=", ")", ";", " ", "IF(", "VLOOKUP(", "0", ",", "^", "%" };
    while (g_flen < TEXT) {
        const char *p = part[rng_next() % (sizeof part / sizeof part[0])];
        for (; *p; p++) g_formula[g_flen++] = (uint8_t)*p;     /* byte ≥ 128 coi như chữ có dấu */
    }
}

static void test(void) {
    for (int round = 0; round < 200; round++) {
        uint64_t cap = 1ull << (4 + round % 8);
        gate_map m = fill(cap * 7 / 8, cap);
        for (int i = 0; i < 200; i++) {
            uint64_t key = i & 1 ? g_keys[rng_next() % cap] : rng_next() | 1;
            uint64_t *want = c_map_slot(&m, key);
            CHECK(checked(FN(h_map_slot), PTR(&m), key, 0).ret == PTR(want), "h_map_slot");
            CHECK(checked(FN(s_map_slot), PTR(&m), key, 0).ret == PTR(want), "s_map_slot");
        }
        free(m.slots);
    }
    uint16_t hay[64], needle[8];
    for (int i = 0; i < 200000; i++) {
        uint64_t n = rng_next() % 64, k = rng_next() % 8;
        for (int j = 0; j < 64; j++) hay[j] = 'a' + (rng_next() >> 40) % 2;
        for (int j = 0; j < 8; j++) needle[j] = 'a' + (rng_next() >> 40) % 2;
        int64_t want = c_find(hay, n, needle, k);
        CHECK(h_find(hay, n, needle, k) == want, "h_find n=%d k=%d", (int)n, (int)k);
        CHECK(s_find(hay, n, needle, k) == want, "s_find n=%d k=%d", (int)n, (int)k);
    }
    static const char alphabet[] = "0123456789eE+-.\"\"<>= aZ_$:!(\x80";
    guard_buf g = guard_alloc(4096);
    for (int i = 0; i < 100000; i++) {
        uint64_t n = rng_next() % 40;
        uint16_t *src = (uint16_t *)(g.base + g.size) - n;      /* sát guard page */
        for (uint64_t j = 0; j < n; j++) src[j] = (uint8_t)alphabet[rng_next() % (sizeof alphabet - 1)];
        size_t want = (size_t)(c_lex(src, n, g_tok[0]) - g_tok[0]);
        for (int v = 1; v < 3; v++) {
            sc_call c = checked(FN(lexes[v]), PTR(src), n, PTR(g_tok[v]));
            CHECK(c.ret == PTR(g_tok[v] + want) && !memcmp(g_tok[0], g_tok[v], want * sizeof(gate_token)), "lex ban %d", v);
        }
    }
}

/* Đo xen kẽ ba bản trong cùng một vòng để nhiễu và đổi xung nhịp chia đều. */
#define MEASURE(name, per, call) do { \
    double t[3][41]; uint64_t reps = 1; \
    for (;;) { int v = 0; uint64_t t0 = now_ns(); for (uint64_t r = 0; r < reps; r++) { call; } \
               if (now_ns() - t0 > 500000) break; \
               reps *= 2; } \
    for (int k = 0; k < 41; k++) for (int v = 0; v < 3; v++) { \
        uint64_t t0 = now_ns(); for (uint64_t r = 0; r < reps; r++) { call; } \
        t[v][k] = (double)(now_ns() - t0) / (double)reps / (double)(per); } \
    for (int v = 0; v < 3; v++) qsort(t[v], 41, sizeof(double), cmp); \
    double best = t[0][20] < t[1][20] ? t[0][20] : t[1][20]; \
    printf(NOTICE "%-26s ns: C %7.3f  tay %7.3f  sasm %7.3f | sasm/tay %.2f  sasm/nhanh nhat %.2f\n", name, \
           t[0][20], t[1][20], t[2][20], t[2][20] / t[1][20], t[2][20] / best); } while (0)

int main(void) {
    harness_init();
    /* Trên CI in dạng annotation để đọc được số đo mà không cần log. */
    const char *NOTICE_ = getenv("GITHUB_ACTIONS") ? "::notice::" : "";
#define NOTICE "%s"
#undef printf
#define printf(f, ...) (printf)(f, NOTICE_, __VA_ARGS__)
#if defined(__x86_64__)
    _Alignas(4) char cpu[49] = "";
    for (uint32_t i = 0; i < 3; i++) __cpuid(0x80000002 + i, ((uint32_t *)cpu)[4 * i], ((uint32_t *)cpu)[4 * i + 1],
                                             ((uint32_t *)cpu)[4 * i + 2], ((uint32_t *)cpu)[4 * i + 3]);
    printf(NOTICE "CPU: %s\n", cpu);
#endif
    for (int i = 0; i < BIG; i++) g_keys[i] = rng_next() | 1;
    make_formula();
    test();

    gate_map small = fill(KEYS / 2, KEYS), big = fill(BIG / 2, BIG);
    MEASURE("bang bam 64 KB, co key", KEYS / 2, for (int i = 0; i < KEYS / 2; i++) sink += *maps[v](&small, g_keys[i]));
    MEASURE("bang bam 64 KB, khong co", KEYS / 2, for (int i = 0; i < KEYS / 2; i++) sink += *maps[v](&small, g_keys[i + BIG / 2]));
    MEASURE("bang bam 32 MB, co key", 4096, for (int i = 0; i < 4096; i++) sink += *maps[v](&big, g_keys[(i * 251 + r * 977) % (BIG / 2)]));

    for (int i = 0; i < TEXT; i++) g_text[i] = "etaoin shrdlu"[rng_next() % 13];
    static const uint16_t rare[] = { 'z', 'e', 'b' }, common[] = { 'e', 't', 'a', 'o', 'z' };
    MEASURE("tim, ky tu dau hiem", TEXT, sink += (uint64_t)finds[v](g_text, TEXT, rare, 3));
    MEASURE("tim, ky tu dau hay gap", TEXT, sink += (uint64_t)finds[v](g_text, TEXT, common, 5));
    MEASURE("tim trong chuoi 16 ky tu", 16, sink += (uint64_t)finds[v](g_text, 16, rare, 3));

    MEASURE("lexer 8K ky tu", g_flen, sink += (uint64_t)(lexes[v](g_formula, g_flen, g_tok[v]) - g_tok[v]));
    MEASURE("lexer cong thuc 24 ky tu", 24, sink += (uint64_t)(lexes[v](g_formula + r % 4096, 24, g_tok[v]) - g_tok[v]));
    return 0;
}
