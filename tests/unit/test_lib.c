/* Nạp semcore như một ứng dụng: chỉ dùng header sinh ra và file thư viện. */
#include <stdio.h>
#include <string.h>
#include "semcore.h"
#if defined(_WIN32)
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
static void *load(const char *p) { return (void *)LoadLibraryA(p); }
static void *find(void *h, const char *n) { return (void *)(uintptr_t)GetProcAddress((HMODULE)h, n); }
#else
#include <dlfcn.h>
static void *load(const char *p) { return dlopen(p, RTLD_NOW | RTLD_LOCAL); }
static void *find(void *h, const char *n) { return dlsym(h, n); }
#endif

static int g_bad;
#define CHECK(c) do { if (!(c)) { printf("::error::test_lib.c:%d: %s\n", __LINE__, #c); g_bad = 1; } } while (0)

int main(int argc, char **argv) {
    void *lib = argc > 1 ? load(argv[1]) : 0;
    if (!lib) { printf("::error::khong nap duoc %s\n", argc > 1 ? argv[1] : "(thieu duong dan)"); return 1; }
    sc_status (*open)(uint32_t, uint32_t, const sc_api **) = 0;
    void *p = find(lib, "sc_core_open");
    memcpy(&open, &p, sizeof p);
    if (!open) { printf("::error::thieu export sc_core_open\n"); return 1; }

    const sc_api *api = (const sc_api *)&api;
    CHECK(open(SC_VERSION_MAJOR, SC_VERSION_MINOR, 0) == SC_E_INVALID_ARG);
    CHECK(open(SC_VERSION_MAJOR + 1, 0, &api) == SC_E_VERSION && !api);
    CHECK(open(SC_VERSION_MAJOR, SC_VERSION_MINOR + 1, &api) == SC_E_VERSION && !api);
    CHECK(open(SC_VERSION_MAJOR, SC_VERSION_MINOR, &api) == SC_OK);
    if (!api) return 1;
    CHECK(api->cb_size == sizeof *api && api->major == SC_VERSION_MAJOR && api->minor == SC_VERSION_MINOR);

    static const uint16_t text[] = u"xin chào";
    static const double nums[] = { 1e16, 1, -1e16 };
    double sum[2];
    CHECK(api->u16_index(text, 8, u'à') == 6 && api->u16_index(text, 8, u'z') == -1);
    CHECK(api->f64_sum(nums, 3) == 1);
    api->f64_sum2(nums, 3, sum);
    CHECK(sum[0] + sum[1] == 1);
    CHECK(api->isa_select(0) == 0 && api->u16_index(text, 8, u'x') == 0);

    p = find(lib, "sc_u16_index");
    CHECK(p && !memcmp(&p, &api->u16_index, sizeof p));
    /* Symbol nội bộ không được lộ ra */
    CHECK(!find(lib, "_core_api_table") && !find(lib, "_sc_u16_index_v2") && !find(lib, "_sc_u16_index_neon"));
    if (!g_bad) printf("OK thu vien: %u byte bang ham\n", api->cb_size);
    return g_bad;
}
