/* Benchmark kernel so với C -O3 cùng mức ISA. Chỉ có ý nghĩa trên máy thật. */
#include "../harness/harness.h"
#include "semcore.h"

typedef int64_t (*idx_fn)(const uint16_t *, uint64_t, uint16_t);
typedef void (*sum_fn)(const double *, uint64_t, double[2]);
#define DECL(s) int64_t ref_u16_index_##s(const uint16_t *, uint64_t, uint16_t); \
                void ref_f64_sum2_##s(const double *, uint64_t, double[2]);
DECL(base)
#if defined(__x86_64__) || defined(_M_X64)
DECL(v3) DECL(v4)
static idx_fn ref_idx[] = { ref_u16_index_base, ref_u16_index_v3, ref_u16_index_v4 };
static sum_fn ref_sum[] = { ref_f64_sum2_base, ref_f64_sum2_v3, ref_f64_sum2_v4 };
static const char *isa_name[] = { "v2", "v3", "v4" };
#else
static idx_fn ref_idx[] = { ref_u16_index_base };
static sum_fn ref_sum[] = { ref_f64_sum2_base };
static const char *isa_name[] = { "neon" };
#endif

static volatile int64_t sink;
static int cmp(const void *a, const void *b) {
    double x = *(const double *)a, y = *(const double *)b;
    return (x > y) - (x < y);
}
/* ns cho một lần gọi, trung vị của 31 mẫu, mỗi mẫu ~0.4 ms trở lên */
#define MEASURE(call) ({ \
    uint64_t reps = 1, dt; double v[31]; \
    for (;;) { uint64_t t = now_ns(); for (uint64_t r = 0; r < reps; r++) { call; } \
               dt = now_ns() - t; if (dt > 400000) break; reps *= 2; } \
    for (int k = 0; k < 31; k++) { uint64_t t = now_ns(); \
        for (uint64_t r = 0; r < reps; r++) { call; } \
        v[k] = (double)(now_ns() - t) / (double)reps; } \
    qsort(v, 31, sizeof v[0], cmp); v[15]; })

/* Xung nhịp thật lúc đo: chuỗi cộng phụ thuộc chạy đúng 1 phép mỗi chu kỳ. */
static double ghz(void) {
    double best = 0;
    for (int k = 0; k < 20; k++) {
        uint64_t x = 1, t = now_ns();
        for (int i = 0; i < 200000; i++)
#if defined(__x86_64__)
            __asm__("addq %0,%0\n addq %0,%0\n addq %0,%0\n addq %0,%0\n addq %0,%0\n addq %0,%0\n addq %0,%0\n addq %0,%0" : "+r"(x) :: "cc");
#else
            __asm__("add %0,%0,%0\n add %0,%0,%0\n add %0,%0,%0\n add %0,%0,%0\n add %0,%0,%0\n add %0,%0,%0\n add %0,%0,%0\n add %0,%0,%0" : "+r"(x));
#endif
        double g = 1600000.0 / (double)(now_ns() - t);
        if (g > best) best = g;
        sink = (int64_t)x;
    }
    return best;
}
/* Trên CI, tóm tắt L1 và L2 thành một annotation để đọc được mà không cần log. */
static char g_note[1024];
static void note(const char *kernel) {
    if (getenv("GITHUB_ACTIONS")) printf("::notice::%s (byte/chu ky, so voi C)%s\n", kernel, g_note);
    g_note[0] = 0;
}
static void row(const char *name, size_t bytes, int isa, double a, double c) {
    size_t n = strlen(g_note);
    if (bytes == 16 << 10 || bytes == 256 << 10)
        snprintf(g_note + n, sizeof g_note - n, " | %s %s %.1f, %.2fx", name, isa_name[isa], (double)bytes / a / ghz(), c / a);
    printf("%-12s%-6s%10.2f%10.2f%9.2fx%10.1f\n", name, isa_name[isa], (double)bytes / a,
           (double)bytes / c, c / a, (double)bytes / a / ghz());
}
#define HEAD printf("%-12s%-6s%10s%10s%10s%10s\n", "kich thuoc", "ISA", "asm GB/s", "C GB/s", "ti le", "byte/ck")

int main(void) {
    static const struct { const char *name; size_t bytes; } sz[] = {
        { "16B", 16 }, { "64B", 64 }, { "200B", 200 },
        { "512B", 512 }, { "1K", 1024 }, { "16K (L1)", 16 << 10 }, { "256K (L2)", 256 << 10 },
        { "4M (L3)", 4 << 20 }, { "64M (RAM)", 64 << 20 } };
    guard_buf g = guard_alloc(64 << 20);
    int top = (int)sc_isa_select(99);
    double out[2];
    for (size_t i = 0; i < g.size / 8; i++) ((double *)g.base)[i] = (double)(i % 1000) + 0.1;
    printf("f64_sum2\n"); HEAD;
    for (size_t s = 0; s < sizeof sz / sizeof sz[0]; s++)
        for (int isa = 0; isa <= top; isa++) {
            sc_isa_select((uint32_t)isa);
            double a = MEASURE(sc_f64_sum2((double *)g.base, sz[s].bytes / 8, out); sink = (int64_t)out[0]);
            double c = MEASURE(ref_sum[isa]((double *)g.base, sz[s].bytes / 8, out); sink = (int64_t)out[0]);
            row(sz[s].name, sz[s].bytes, isa, a, c);
        }
    note("K02");
    memset(g.base, 'a', g.size);
    printf("u16_index, khong tim thay\n"); HEAD;
    for (size_t s = 0; s < sizeof sz / sizeof sz[0]; s++)
        for (int isa = 0; isa <= top; isa++) {
            sc_isa_select((uint32_t)isa);
            double a = MEASURE(sink = sc_u16_index((uint16_t *)g.base, sz[s].bytes / 2, 'x'));
            double c = MEASURE(sink = ref_idx[isa]((uint16_t *)g.base, sz[s].bytes / 2, 'x'));
            row(sz[s].name, sz[s].bytes, isa, a, c);
        }
    note("K01");
    return 0;
}
