/* Header C tạm viết tay cho test. Sẽ do tools/gen_api.py sinh ra ở W0.9. */
#ifndef SEMCORE_H
#define SEMCORE_H
#include <stdint.h>

/* Mức ISA của x86-64. ARM64 hiện chỉ có mức 0 (NEON). */
enum { SC_ISA_BASE = 0, SC_ISA_V3 = 1, SC_ISA_V4 = 2 };

/* Chọn mức ISA cao nhất mà CPU và OS hỗ trợ, không vượt max_level.
   Trả mức đã chọn. Gọi lúc khởi động, khi chưa có luồng khác dùng core. */
uint32_t sc_isa_select(uint32_t max_level);

/* Vị trí đầu tiên của unit trong data[0..len), hoặc -1. */
int64_t sc_u16_index(const uint16_t *data, uint64_t len, uint16_t unit);

/* Tổng có bù sai số: out[0] = tổng, out[1] = phần bù.
   Giống từng bit trên mọi ISA. Tổng không hữu hạn thì out[1] = 0. */
void sc_f64_sum2(const double *data, uint64_t len, double out[2]);

/* out[0] + out[1] của sc_f64_sum2. */
double sc_f64_sum(const double *data, uint64_t len);
#endif
