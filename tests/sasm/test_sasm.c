#include "../harness/harness.h"
#include "random_expect.h"
#if defined(_WIN32)
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
typedef HANDLE thread_t;
#define THREAD DWORD WINAPI
static thread_t spawn(LPTHREAD_START_ROUTINE f) { return CreateThread(0, 0, f, 0, 0, 0); }
static void join(thread_t t) { WaitForSingleObject(t, INFINITE); CloseHandle(t); }
#else
#include <pthread.h>
typedef pthread_t thread_t;
#define THREAD void *
static thread_t spawn(void *(*f)(void *)) { pthread_t t; if (pthread_create(&t, 0, f, 0)) abort(); return t; }
static void join(thread_t t) { pthread_join(t, 0); }
#endif

/* Khớp helper() trong gen.py. */
uint64_t sasm_helper(uint64_t a, uint64_t b, uint64_t c, uint64_t d) {
    return a * 3 + (b ^ 0x1234) - c * 5 + (d >> 7 | d << 57);
}

uint64_t fx_sel(uint64_t, uint64_t), fx_far(uint8_t *);
uint64_t fx_const(void), fx_chars(void), fx_counter(void), fx_fib(uint64_t);
int64_t fx_index(const uint16_t *, uint64_t, uint64_t);
const uint8_t *fx_table(void);
uint64_t fx_tail(uint64_t, uint64_t, uint64_t, uint64_t);
uint64_t fx_tail_ptr(uint64_t, uint64_t, uint64_t, void *);
double fx_half(const double *), fx_quarter(const double *);
void fx_atomic_add(uint64_t *, uint64_t), fx_spin(uint32_t *, uint64_t *, uint64_t);
extern const uint8_t fx_hello[];

static uint64_t fnv(const uint8_t *p, size_t n) {
    uint64_t h = 0xCBF29CE484222325u, x;
    for (size_t i = 0; i < n; i += 8) { memcpy(&x, p + i, 8); h = (h ^ x) * 0x100000001B3u; }
    return h;
}

enum { THREADS = 4, LOOPS = 100000 };
static uint64_t g_count, g_plain;
static uint32_t g_lock;
static THREAD worker(void *arg) {
    (void)arg;
    fx_atomic_add(&g_count, LOOPS);
    fx_spin(&g_lock, &g_plain, LOOPS);
    return 0;
}

int main(void) {
    harness_init();
    CHECK(fx_const() == 16, "const");
    CHECK(fx_chars() == 0x3B2C22 - 0x2C, "hang ky tu");
    CHECK(checked(FN(fx_index), PTR(u"abcdef"), 6, 'e').ret == 4, "fx_index");
    CHECK((int64_t)checked(FN(fx_index), PTR(u"abcdef"), 6, 'z').ret == -1, "fx_index khong thay");
    static const uint8_t want[] = { 1, 2, 0xFF, 0xFE, 0xFF, 0xF0, 0xDE, 0xBC, 0x9A, 0x78, 0x56, 0x34, 0x12,
                                    0, 0, 0, 0, 0, 0, 0xF8, 0xBF };
    CHECK(!memcmp(fx_table(), want, sizeof want), "rodata");
    static const uint16_t hello[] = u"Xin chào; 𝄞";
    uint32_t head[2];
    memcpy(head, fx_hello, 8);
    CHECK(head[0] == 0x80000000u && head[1] == 12 && !memcmp(fx_hello + 8, hello, sizeof hello), "str_literal");
    CHECK(fx_counter() == 42 && fx_counter() == 43, "data va bss");
    CHECK(checked(FN(fx_fib), 20, 0, 0).ret == 6765, "goi qua con tro, de quy");
    CHECK(fx_tail(11, 22, 33, 44) == sasm_helper(22, 33, 44, 11), "tail");
    CHECK(fx_tail_ptr(1, 2, 3, (void *)sasm_helper) == sasm_helper(3, 2, 1, 9), "tail qua con tro");
    CHECK(fx_sel(1, 2) == 23 && fx_sel(2, 1) == 16 && fx_sel(3, 3) == 0, "sel hai hang");
    static uint8_t far_buf[8192];
    far_buf[301] = 0x34, far_buf[302] = 0x12, far_buf[304] = 0x56;
    CHECK(fx_far(far_buf) == 0x1234 && far_buf[4102] == 0x56, "offset lon, khong can");
    double x = 10;
    CHECK(checked(FN(fx_quarter), PTR(&x), 0, 0).fret == 2.5, "callf, fret");

    thread_t t[THREADS];
    for (int i = 0; i < THREADS; i++) t[i] = spawn(worker);
    for (int i = 0; i < THREADS; i++) join(t[i]);
    CHECK(g_count == (uint64_t)THREADS * LOOPS, "atomic.add mat luot: %llu", (unsigned long long)g_count);
    CHECK(g_plain == (uint64_t)THREADS * LOOPS, "khoa quay hong: %llu", (unsigned long long)g_plain);

    for (int p = 0; p < SASM_PROGRAMS; p++)
        for (int v = 0; v < SASM_VECTORS; v++) {
            _Alignas(16) uint8_t buf[SASM_BUF];
            memcpy(buf, sasm_in[v], SASM_BUF);
            sc_call c = checked(FN(sasm_fn[p]), PTR(buf), 0, 0);
            CHECK(c.ret == sasm_want[p][v][0], "sasm_rand_%d, dau vao %d: tra ve sai", p, v);
            CHECK(fnv(buf, SASM_BUF) == sasm_want[p][v][1], "sasm_rand_%d, dau vao %d: bo nho hoac thanh ghi sai", p, v);
        }
    printf("OK sasm: %d chuong trinh ngau nhien x %d dau vao, %llu phep kiem tra\n", SASM_PROGRAMS,
           SASM_VECTORS, (unsigned long long)g_checks);
    return 0;
}
