#ifndef HARNESS_H
#define HARNESS_H
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* Khớp call_checked_*.S */
typedef struct {
    void (*fn)(void);
    uint64_t a0, a1, a2;
    uint64_t ret;
    double fret;
    uint64_t bad;
} sc_call;
void call_checked(sc_call *c);
void inject_clobber(void);
void inject_overread(void);
void inject_stack(void);

/* Vùng nhớ kẹp giữa hai guard page: đọc lệch 1 byte ở hai đầu là crash. */
typedef struct { uint8_t *base; size_t size; } guard_buf;
guard_buf guard_alloc(size_t min_size);
void harness_init(void);
uint64_t now_ns(void);
uint64_t rng_next(void);

extern uint64_t g_checks;
/* In lỗi dạng GitHub annotation để thấy ngay trên trang CI. */
#define CHECK(cond, ...) do { g_checks++; if (!(cond)) { \
    printf("::error file=%s,line=%d::", __FILE__, __LINE__); \
    printf(__VA_ARGS__); printf("\n"); fflush(stdout); exit(1); } } while (0)

/* Gọi hàm asm và kiểm tra ABI. */
static inline sc_call checked(void (*fn)(void), uint64_t a0, uint64_t a1, uint64_t a2) {
    sc_call c = { fn, a0, a1, a2, 0, 0, 0 };
    call_checked(&c);
    CHECK(c.bad == 0, "vi pham ABI, mask=%u", (unsigned)c.bad);
    return c;
}
#define FN(f) ((void (*)(void))(f))
#define PTR(p) ((uint64_t)(uintptr_t)(p))
#endif
