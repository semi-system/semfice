#include "kernel_x64.inc.S"
// void call_checked(sc_call *c)
// Gọi c->fn với 3 tham số, kiểm tra mọi thanh ghi phải bảo toàn và rsp.
// struct sc_call { fn, a0, a1, a2, ret, fret, bad } — mỗi trường 8 byte.
// bad: bit 0 = thanh ghi nguyên, bit 1 = thanh ghi vector, bit 2 = rsp.
#define FN 0
#define ARG0 8
#define ARG1 16
#define ARG2 24
#define RET 32
#define FRET 40
#define BAD 48

    .bss
    .p2align 4
Lsaved_rsp: .quad 0
Lsaved_ctx: .quad 0
    .data
    .p2align 4
Lpattern: .quad 0x5A5A0001A5A5F00D, 0x5A5A0002A5A5F00D

PFUNC call_checked
#if defined(_WIN32)
    push rdi
    .seh_pushreg rdi
    push rsi
    .seh_pushreg rsi
#endif
    push rbx
    push rbp
    push r12
    push r13
    push r14
    push r15
#if defined(_WIN32)
    .seh_pushreg rbx
    .seh_pushreg rbp
    .seh_pushreg r12
    .seh_pushreg r13
    .seh_pushreg r14
    .seh_pushreg r15
    sub rsp, 200                        // 32 shadow + 160 xmm + 8 căn
    .seh_stackalloc 200
    .seh_endprologue
    movaps [rsp+32], xmm6
    movaps [rsp+48], xmm7
    movaps [rsp+64], xmm8
    movaps [rsp+80], xmm9
    movaps [rsp+96], xmm10
    movaps [rsp+112], xmm11
    movaps [rsp+128], xmm12
    movaps [rsp+144], xmm13
    movaps [rsp+160], xmm14
    movaps [rsp+176], xmm15
    .irp r, 6,7,8,9,10,11,12,13,14,15
    movaps xmm\r, [rip + Lpattern]
    .endr
#else
    sub rsp, 8
#endif
    mov [rip + Lsaved_ctx], A0
    mov [rip + Lsaved_rsp], rsp
    mov rax, A0
    mov rbx, 0x1111222233334444
    mov rbp, 0x2222333344445555
    mov r12, 0x3333444455556666
    mov r13, 0x4444555566667777
    mov r14, 0x5555666677778888
    mov r15, 0x6666777788889999
#if defined(_WIN32)
    mov rdi, 0x7777888899990000
    mov rsi, 0x8888999900001111
#endif
    mov A0, [rax + ARG0]
    mov A1, [rax + ARG1]
    mov A2, [rax + ARG2]
    call [rax + FN]
    xor r9d, r9d
    cmp rsp, [rip + Lsaved_rsp]
    je 7f
    or r9d, 4
    mov rsp, [rip + Lsaved_rsp]
7:
    mov r10, [rip + Lsaved_ctx]
    mov [r10 + RET], rax
    movsd [r10 + FRET], xmm0
.macro CHECK reg, val
    mov r11, \val
    cmp \reg, r11
    je 8f
    or r9d, 1
8:
.endm
    CHECK rbx, 0x1111222233334444
    CHECK rbp, 0x2222333344445555
    CHECK r12, 0x3333444455556666
    CHECK r13, 0x4444555566667777
    CHECK r14, 0x5555666677778888
    CHECK r15, 0x6666777788889999
#if defined(_WIN32)
    CHECK rdi, 0x7777888899990000
    CHECK rsi, 0x8888999900001111
    .irp r, 6,7,8,9,10,11,12,13,14,15
    pcmpeqb xmm\r, [rip + Lpattern]
    pmovmskb r11d, xmm\r
    cmp r11d, 0xFFFF
    je 9f
    or r9d, 2
9:
    .endr
    movaps xmm6, [rsp+32]
    movaps xmm7, [rsp+48]
    movaps xmm8, [rsp+64]
    movaps xmm9, [rsp+80]
    movaps xmm10, [rsp+96]
    movaps xmm11, [rsp+112]
    movaps xmm12, [rsp+128]
    movaps xmm13, [rsp+144]
    movaps xmm14, [rsp+160]
    movaps xmm15, [rsp+176]
    mov [r10 + BAD], r9
    add rsp, 200
#else
    mov [r10 + BAD], r9
    add rsp, 8
#endif
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbp
    pop rbx
#if defined(_WIN32)
    pop rsi
    pop rdi
#endif
    ret
ENDFUNC call_checked

// Ba lỗi cố ý để chứng minh harness bắt được.
PFUNC inject_clobber
    NOFRAME
    xor ebx, ebx
    ret
ENDFUNC inject_clobber
PFUNC inject_overread                   // đọc 1 byte ngay sau buffer
    NOFRAME
    movzx eax, byte ptr [A0 + A1]
    ret
ENDFUNC inject_overread
PFUNC inject_stack
    NOFRAME
    ret 16
ENDFUNC inject_stack
ENDFILE
