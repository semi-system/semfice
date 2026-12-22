#include "../harness/harness.h"
#include "../../include/semcore.h"

int64_t ref_u16_index_base(const uint16_t *, uint64_t, uint16_t);
void ref_f64_sum2_base(const double *, uint64_t, double[2]);

static uint64_t bits(double d) { uint64_t u; memcpy(&u, &d, 8); return u; }
static double from_bits(uint64_t u) { double d; memcpy(&d, &u, 8); return d; }

/* ---- K01 ---- */
static void check_index(const uint16_t *p, uint64_t n, uint16_t u, int isa) {
    int64_t want = ref_u16_index_base(p, n, u);
    /* Rác ở nửa cao của tham số 16-bit: ABI không bảo đảm chúng bằng 0. */
    sc_call c = checked(FN(sc_u16_index), PTR(p), n, 0xDEADBEEFCAFE0000u | u);
    CHECK((int64_t)c.ret == want, "u16_index isa=%d len=%llu: %lld, dung ra %lld", isa,
          (unsigned long long)n, (long long)c.ret, (long long)want);
}

static void test_index(int isa) {
    guard_buf g = guard_alloc(4096);
    uint16_t *all = (uint16_t *)g.base;
    uint64_t cap = g.size / 2;
    for (uint64_t i = 0; i < cap; i++) all[i] = 'a';
    for (uint64_t n = 0; n <= 300; n++) {
        for (int end = 0; end < 2; end++) {     /* sát guard page trước và sau */
            uint16_t *p = end ? all + cap - n : all;
            check_index(p, n, 'x', isa);
            for (uint64_t i = 0; i < n; i++) {
                p[i] = 'x';
                check_index(p, n, 'x', isa);
                p[i] = 'a';
            }
            if (n >= 2) {                       /* nhiều chỗ trùng: lấy chỗ đầu */
                uint64_t i = rng_next() % n, j = rng_next() % n;
                p[i] = p[j] = p[n - 1] = 'x';
                check_index(p, n, 'x', isa);
                p[i] = p[j] = p[n - 1] = 'a';
            }
            /* unit nằm ngay ngoài phạm vi không được tính */
            if (end && n < cap) { p[-1] = 'x'; check_index(p, n, 'x', isa); p[-1] = 'a'; }
            if (!end && n < cap) { p[n] = 'x'; check_index(p, n, 'x', isa); p[n] = 'a'; }
        }
    }
    /* giá trị biên dễ sai khi so có dấu, bão hoà hoặc theo byte */
    static const uint16_t v[] = { 0, 1, 0xFF, 0x100, 0x7FFF, 0x8000, 0xFF00, 0xFFFF };
    for (int a = 0; a < 8; a++)
        for (int b = 0; b < 8; b++)
            for (uint64_t n = 1; n <= 140; n += 3) {
                uint16_t *p = all + 1;
                for (uint64_t i = 0; i < n; i++) p[i] = v[a];
                p[n - 1] = v[b];
                check_index(p, n, v[b], isa);
            }
    /* ngẫu nhiên, địa chỉ lẻ byte */
    for (int t = 0; t < 20000; t++) {
        uint64_t n = rng_next() % 400, off = rng_next() % 64;
        uint16_t *p = (uint16_t *)(void *)(g.base + off);
        for (uint64_t i = 0; i < n; i++) {
            uint16_t u = (uint16_t)(rng_next() % 200);
            memcpy(g.base + off + 2 * i, &u, 2);
        }
        uint16_t want = 7;
        int64_t w = -1;
        for (uint64_t i = 0; i < n && w < 0; i++) {
            uint16_t u;
            memcpy(&u, g.base + off + 2 * i, 2);
            if (u == want) w = (int64_t)i;
        }
        sc_call c = checked(FN(sc_u16_index), PTR(p), n, want);
        CHECK((int64_t)c.ret == w, "u16_index ngau nhien isa=%d", isa);
    }
}

/* ---- K02 ---- */
static uint64_t g_hash;     /* dấu vân tay mọi kết quả, để so giữa các target */
static void check_sum(const double *p, uint64_t n, int isa) {
    double want[2], got[2] = { -1, -1 };
    ref_f64_sum2_base(p, n, want);
    checked(FN(sc_f64_sum2), PTR(p), n, PTR(got));
    CHECK(bits(got[0]) == bits(want[0]) && bits(got[1]) == bits(want[1]),
          "f64_sum2 isa=%d len=%llu: %.17g + %.17g, dung ra %.17g + %.17g", isa,
          (unsigned long long)n, got[0], got[1], want[0], want[1]);
    sc_call c = checked(FN(sc_f64_sum), PTR(p), n, 0);
    CHECK(bits(c.fret) == bits(got[0] + got[1]) || c.fret != c.fret, "f64_sum isa=%d", isa);
    g_hash = (g_hash ^ bits(got[0])) * 0x100000001B3u;
    g_hash = (g_hash ^ bits(got[1])) * 0x100000001B3u;
}

static void test_sum(int isa) {
    guard_buf g = guard_alloc(8192);
    double *all = (double *)g.base;
    uint64_t cap = g.size / 8;
    for (uint64_t n = 0; n <= 256; n++)
        for (int end = 0; end < 2; end++) {
            double *p = end ? all + cap - n : all;
            for (uint64_t i = 0; i < n; i++)    /* số mũ trải rộng, dấu ngẫu nhiên */
                p[i] = from_bits((rng_next() & 0x800FFFFFFFFFFFFFu) |
                                 ((1023 - 40 + rng_next() % 80) << 52));
            check_sum(p, n, isa);
        }
    /* giá trị đặc biệt ở mọi làn */
    double inf = from_bits(0x7FF0000000000000u), nan = from_bits(0xFFF8000000000123u);
    double sp[] = { 0.0, -0.0, inf, -inf, nan, 1.7976931348623157e308, 5e-324, -5e-324 };
    for (uint64_t n = 1; n <= 24; n++)
        for (int a = 0; a < 8; a++)
            for (int b = 0; b < 8; b++)
                for (uint64_t at = 0; at < n; at++) {
                    for (uint64_t i = 0; i < n; i++) all[i] = 1.5;
                    all[0] = sp[b];
                    all[at] = sp[a];
                    check_sum(all, n, isa);
                }
    /* bù sai số phải cứu được phần nhỏ: 1e16, 1 x 800, -1e16 → 800 */
    all[0] = 1e16;
    for (int i = 1; i <= 800; i++) all[i] = 1.0;
    all[801] = -1e16;
    CHECK(sc_f64_sum(all, 802) == 800.0, "bu sai so isa=%d: %.17g", isa, sc_f64_sum(all, 802));
    all[0] = inf; all[1] = 1;
    CHECK(sc_f64_sum(all, 2) == inf, "tong vo cuc isa=%d", isa);
    CHECK(bits(sc_f64_sum(all, 0)) == 0, "tong rong phai la +0 isa=%d", isa);
}

int main(int argc, char **argv) {
    harness_init();
    if (argc == 3 && !strcmp(argv[1], "--inject")) {
        guard_buf g = guard_alloc(1);
        if (!strcmp(argv[2], "clobber")) checked(FN(inject_clobber), 0, 0, 0);
        if (!strcmp(argv[2], "stack")) checked(FN(inject_stack), 0, 0, 0);
        if (!strcmp(argv[2], "overread")) checked(FN(inject_overread), PTR(g.base), g.size, 0);
        return 0;                               /* tới đây nghĩa là bỏ lọt */
    }
    int top = (int)sc_isa_select(99);
    if (argc == 3 && !strcmp(argv[1], "--min-isa"))
        CHECK(top >= atoi(argv[2]), "can ISA >= %s, may chi co %d", argv[2], top);
    uint64_t first = 0;
    for (int isa = 0; isa <= top; isa++) {
        CHECK((int)sc_isa_select((uint32_t)isa) == isa, "khong ep duoc ISA %d", isa);
        g_hash = 0xCBF29CE484222325u;
        test_index(isa);
        /* cùng dữ liệu cho mọi ISA: hạt giống phụ thuộc số lần gọi nên băm
           kết quả trên bộ dữ liệu cố định riêng bên dưới */
        test_sum(isa);
        static double fixed[1000];
        uint64_t s = 1;
        for (int i = 0; i < 1000; i++) {
            s = s * 6364136223846793005u + 1442695040888963407u;
            fixed[i] = (double)(int64_t)s / (double)(1 + (s >> 40));
        }
        g_hash = 0xCBF29CE484222325u;
        for (uint64_t n = 0; n <= 1000; n++) check_sum(fixed, n, isa);
        if (isa == 0) first = g_hash;
        CHECK(g_hash == first, "ISA %d lech ISA 0", isa);
        printf("ISA %d: dat\n", isa);
    }
    printf("OK %llu phep kiem tra, sum-hash %016llx\n", (unsigned long long)g_checks,
           (unsigned long long)first);
    return 0;
}
