/* Bản tham chiếu bằng C: chuẩn đúng sai cho test và thước đo cho benchmark.
   Không có trong sản phẩm. REF(x) thêm hậu tố để build ở nhiều mức -march. */
#include <stdint.h>
#ifndef SUFFIX
#define SUFFIX base
#endif
#define CAT2(a, b) a##_##b
#define CAT(a, b) CAT2(a, b)
#define REF(x) CAT(x, SUFFIX)

int64_t REF(ref_u16_index)(const uint16_t *p, uint64_t n, uint16_t u) {
    for (uint64_t i = 0; i < n; i++)
        if (p[i] == u) return (int64_t)i;
    return -1;
}

void REF(ref_f64_sum2)(const double *p, uint64_t n, double out[2]) {
    double s[8] = { 0 }, c[8] = { 0 };
    uint64_t i = 0;
    for (; i + 8 <= n; i += 8)
        for (int k = 0; k < 8; k++) {
            double x = p[i + k], t = s[k] + x, b = t - s[k];
            c[k] += (s[k] - (t - b)) - (b - x);
            s[k] = t;
        }
    for (int k = 0; i < n; i++, k++) {
        double x = p[i], t = s[k] + x, b = t - s[k];
        c[k] += (s[k] - (t - b)) - (b - x);
        s[k] = t;
    }
    for (int w = 4; w; w /= 2)          /* gộp k với k+w */
        for (int k = 0; k < w; k++) {
            double x = s[k + w], t = s[k] + x, b = t - s[k];
            c[k] = (c[k] + c[k + w]) + ((s[k] - (t - b)) + (x - b));
            s[k] = t;
        }
    double S = s[0], C = c[0];
    if (!(S - S == 0)) {
        C = 0;
        if (S != S) {
            union { uint64_t u; double d; } nan = { 0x7FF8000000000000u };
            S = nan.d;
        }
    }
    out[0] = S;
    out[1] = C;
}
