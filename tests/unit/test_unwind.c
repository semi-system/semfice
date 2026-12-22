/* Debugger và trình ghi crash phải đi được stack qua hàm asm.
   1. Mọi target: hàm asm gọi callback C, callback đi ngược tới người gọi hàm asm.
   2. Linux và Windows x64: chạy từng lệnh máy một (cờ TF) và đi stack ở mỗi lệnh,
      nên kiểm tra được cả giữa prologue và epilogue. */
#if !defined(_WIN32)
#define _GNU_SOURCE
#endif
#include "../harness/harness.h"
#include "semcore.h"
#if defined(_WIN32)
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#else
#include <signal.h>
#include <unwind.h>
#endif
#define NOINLINE __attribute__((noinline))
#if defined(__x86_64__) && !defined(__APPLE__)
#define STEP 1
#include <x86intrin.h>
#endif

uint64_t fx_walk(uint64_t (*)(uint64_t), uint64_t), fx_fib(uint64_t);
double fx_quarter(const double *);
/* fixed.sasm và random.sasm cần symbol này; ở đây không dùng tới */
uint64_t sasm_helper(uint64_t a) { return a; }

static void *volatile g_want;       /* địa chỉ trả về nằm ngoài hàm asm đang thử */
static volatile int g_found, g_step, g_steps, g_lost;
static volatile uintptr_t g_lost_at;

#if defined(_WIN32)
/* Đi theo bảng unwind như debugger. RtlCaptureStackBackTrace không dùng được: trên
   ARM64 nó theo chuỗi x29, mà clang không giữ x29 trong mọi hàm C. */
#if defined(__aarch64__)
#define PC Pc
#else
#define PC Rip
#endif
static void walk_from(CONTEXT c) {
    g_found = 0;
    for (int i = 0; i < 64 && c.PC && !g_found; i++) {
        ULONG_PTR base, est;
        void *data;
        PRUNTIME_FUNCTION f = RtlLookupFunctionEntry(c.PC, &base, 0);
        if (f) RtlVirtualUnwind(UNW_FLAG_NHANDLER, base, c.PC, f, &c, &data, &est, 0);
#if defined(__aarch64__)
        else c.Pc = c.Lr;
#else
        else { c.Rip = *(DWORD64 *)c.Rsp; c.Rsp += 8; }
#endif
        g_found = (void *)c.PC == g_want;
    }
}
static void walk(void) { CONTEXT c; RtlCaptureContext(&c); walk_from(c); }
#else
static _Unwind_Reason_Code frame(struct _Unwind_Context *c, void *arg) {
    (void)arg;
    g_found |= (void *)_Unwind_GetIP(c) == g_want;
    return g_found ? _URC_END_OF_STACK : _URC_NO_REASON;
}
static void walk(void) { g_found = 0; _Unwind_Backtrace(frame, 0); }
#endif

static uint64_t callback(uint64_t x) { walk(); return x + 1; }

#if STEP
static void stepped(uintptr_t pc) {
    g_steps++;
    if (!g_found && !g_lost++) g_lost_at = pc;
}
#if defined(_WIN32)
static LONG CALLBACK on_step(EXCEPTION_POINTERS *e) {
    if (e->ExceptionRecord->ExceptionCode != EXCEPTION_SINGLE_STEP) return EXCEPTION_CONTINUE_SEARCH;
    if (g_step) {
        walk_from(*e->ContextRecord);
        stepped(e->ContextRecord->Rip);
        e->ContextRecord->EFlags |= 0x100;
    }
    return EXCEPTION_CONTINUE_EXECUTION;
}
static void step_init(void) { AddVectoredExceptionHandler(1, on_step); }
#else
static void on_step(int sig, siginfo_t *si, void *arg) {
    (void)sig, (void)si;
    ucontext_t *u = arg;
    if (!g_step) { u->uc_mcontext.gregs[REG_EFL] &= ~0x100; return; }
    walk();
    stepped(u->uc_mcontext.gregs[REG_RIP]);
}
static void step_init(void) {
    struct sigaction a = { .sa_sigaction = on_step, .sa_flags = SA_SIGINFO };
    sigaction(SIGTRAP, &a, 0);
}
#endif
#endif

static double g_nums[100], g_out[2];
static uint16_t g_text[300];
static void run(int k) {
    switch (k) {
    case 0: CHECK(fx_walk(callback, 41) == 42, "fx_walk tra ve sai"); break;
    case 1: CHECK(fx_fib(7) == 13, "fx_fib"); break;
    case 2: g_nums[0] = 4; CHECK(fx_quarter(g_nums) == 1, "fx_quarter"); break;
    case 3: sc_f64_sum2(g_nums, 100, g_out); break;
    case 4: sc_f64_sum(g_nums, 5); break;
    case 5: CHECK(sc_u16_index(g_text, 300, 7) == -1, "u16_index"); break;
    default: {
        const sc_api *api;
        CHECK(sc_core_open(SC_VERSION_MAJOR, SC_VERSION_MINOR, &api) == SC_OK, "sc_core_open");
    } }
}

static NOINLINE void outer(int k) {
    g_want = __builtin_return_address(0);
#if STEP
    if (g_step) __writeeflags(__readeflags() | 0x100);
#endif
    run(k);
    g_step = 0;
    __asm__ volatile("");           /* không cho gọi đuôi */
}

int main(void) {
    harness_init();
    outer(0);
    CHECK(g_found, "khong di duoc stack qua fx_walk");
#if STEP
    step_init();
    uint32_t top = sc_isa_select(2);
    for (uint32_t isa = 0; isa <= top; isa++)
        for (int k = 0; k < 7; k++) {
            sc_isa_select(isa);
            int before = g_steps;
            g_lost = 0, g_step = 1;
            outer(k);
            CHECK(g_steps - before > 10, "khong chay tung lenh duoc");
            CHECK(!g_lost, "ham %d, ISA %u: mat stack o %d lenh, dau tien %p (sc_f64_sum2 o %p)", k, isa, g_lost,
                  (void *)g_lost_at, (void *)(uintptr_t)sc_f64_sum2);
        }
#endif
    if (g_steps) printf("OK unwind: qua callback va o tung lenh trong %d lenh may\n", g_steps);
    else printf("OK unwind: qua callback\n");
    return 0;
}
