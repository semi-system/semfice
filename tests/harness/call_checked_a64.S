#include "kernel_a64.inc.S"
// Xem call_checked_x64.S. Kiểm x19-x28, nửa thấp v8-v15 và sp.
// Ngữ cảnh lưu ở vùng tĩnh vì hàm được gọi có thể làm hỏng cả sp lẫn thanh ghi.
#if defined(__APPLE__)
#define ADR(r, s) adrp r, s@PAGE
#define LO(s) s@PAGEOFF
#else
#define ADR(r, s) adrp r, s
#define LO(s) :lo12:s
#endif

    .bss
    .p2align 4
Lsaved: .space 16                       // sp, ctx

.macro FILL n
    mov x\n, #0x1000+\n
.endm
.macro CHECK n
    cmp x\n, #0x1, lsl #12              // so phần 0x1000
    b.lo 1f
    sub x\n, x\n, #0x1, lsl #12
    cmp x\n, #\n
    b.eq 2f
1:  orr w9, w9, #1
2:
.endm

PFUNC call_checked
    stp x29, x30, [sp, #-160]!
#if defined(_WIN32)
    .seh_save_fplr_x 160
    .seh_endprologue
#endif
    stp x19, x20, [sp, #16]
    stp x21, x22, [sp, #32]
    stp x23, x24, [sp, #48]
    stp x25, x26, [sp, #64]
    stp x27, x28, [sp, #80]
    stp d8, d9, [sp, #96]
    stp d10, d11, [sp, #112]
    stp d12, d13, [sp, #128]
    stp d14, d15, [sp, #144]
    ADR(x9, Lsaved)
    add x9, x9, LO(Lsaved)
    mov x10, sp
    stp x10, x0, [x9]
    .irp n, 19,20,21,22,23,24,25,26,27,28
    FILL \n
    .endr
    .irp n, 8,9,10,11,12,13,14,15
    mov x11, #0x2000+\n
    fmov d\n, x11
    .endr
    mov x10, x0
    ldr x16, [x10]
    ldp x0, x1, [x10, #8]
    ldr x2, [x10, #24]
    blr x16
    ADR(x12, Lsaved)
    add x12, x12, LO(Lsaved)
    ldp x13, x10, [x12]
    mov w9, #0
    mov x14, sp
    cmp x14, x13
    b.eq 3f
    orr w9, w9, #4
    mov sp, x13
3:
    str x0, [x10, #32]
    str d0, [x10, #40]
    .irp n, 19,20,21,22,23,24,25,26,27,28
    CHECK \n
    .endr
    .irp n, 8,9,10,11,12,13,14,15
    mov x11, #0x2000+\n
    fmov x12, d\n
    cmp x11, x12
    b.eq 4f
    orr w9, w9, #2
4:
    .endr
    str x9, [x10, #48]
    ldp x19, x20, [sp, #16]
    ldp x21, x22, [sp, #32]
    ldp x23, x24, [sp, #48]
    ldp x25, x26, [sp, #64]
    ldp x27, x28, [sp, #80]
    ldp d8, d9, [sp, #96]
    ldp d10, d11, [sp, #112]
    ldp d12, d13, [sp, #128]
    ldp d14, d15, [sp, #144]
    ldp x29, x30, [sp], #160
    ret
ENDFUNC call_checked

PFUNC inject_clobber
    NOFRAME
    mov x19, #0
    ret
ENDFUNC inject_clobber
PFUNC inject_overread
    NOFRAME
    ldrb w0, [x0, x1]
    ret
ENDFUNC inject_overread
PFUNC inject_stack
    NOFRAME
    sub sp, sp, #16
    ret
ENDFUNC inject_stack
ENDFILE
