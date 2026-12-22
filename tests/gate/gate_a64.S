#include "kernel_a64.inc.S"
// Bản viết tay AArch64 của ba routine trong cổng quyết định; thuật toán giống gate_ref.c.
#define SP_BIT 0
#define ID_BIT 2
#define CT_BIT 3
#define QT_BIT 4
#define RL_BIT 5
#define DG_DT 66

// x0 = map, x1 = key
PFUNC h_map_slot
    NOFRAME
    ldp x2, x3, [x0]                    // slots, mask
    movz x4, #0x7C15
    movk x4, #0x7F4A, lsl #16
    movk x4, #0x79B9, lsl #32
    movk x4, #0x9E37, lsl #48
    mul x4, x4, x1
    lsr x4, x4, #32
L(m_loop):
    and x4, x4, x3
    add x0, x2, x4, lsl #4
    ldr x5, [x0]
    cmp x5, x1
    ccmp x5, #0, #4, ne                 // Z = trùng key hoặc ô trống
    add x4, x4, #1
    b.ne L(m_loop)
    ret
ENDFUNC h_map_slot

// x0 = hay, x1 = n, x2 = needle, x3 = k
PFUNC h_find
    NOFRAME
    cbz x3, L(f_zero)
    subs x1, x1, x3
    b.lo L(f_none)
    ldrh w4, [x2], #2                   // x2 = needle + 1
    add x1, x0, x1, lsl #1              // vị trí cuối có thể khớp
    sub x3, x3, #1
    mov x5, x0                          // x5 = ngay sau unit vừa đọc
L(f_scan):
    ldrh w6, [x5], #2
    cmp w6, w4
    b.eq L(f_verify)
L(f_next):
    cmp x5, x1
    b.ls L(f_scan)
L(f_none):
    mov x0, #-1
    ret
L(f_verify):
    mov x7, #0
L(f_cmp):
    cmp x7, x3
    b.eq L(f_found)
    ldrh w8, [x5, x7, lsl #1]
    ldrh w9, [x2, x7, lsl #1]
    add x7, x7, #1
    cmp w8, w9
    b.eq L(f_cmp)
    b L(f_next)
L(f_found):
    sub x0, x5, x0
    lsr x0, x0, #1
    sub x0, x0, #1
    ret
L(f_zero):
    mov x0, #0
    ret
ENDFUNC h_find

// x0 = src, x1 = len, x2 = out. x3 = đọc tới đâu, x4 = đầu token, x5 = bảng lớp
PFUNC h_lex
    NOFRAME
    mov x3, x0
    add x1, x0, x1, lsl #1
#if defined(__APPLE__)
    adrp x5, _gate_class@PAGE
    add x5, x5, _gate_class@PAGEOFF
#else
    adrp x5, gate_class
    add x5, x5, :lo12:gate_class
#endif
    mov w10, #DG_DT
L(l_loop):
    cmp x3, x1
    b.hs L(l_done)
    mov x4, x3
    ldrh w6, [x3], #2
    cmp w6, #128
    b.hs L(l_name)
    ldrb w7, [x5, x6]
    tbnz w7, #SP_BIT, L(l_loop)
    tbnz w7, #ID_BIT, L(l_name)
    tst w7, w10
    b.ne L(l_number)
    tbnz w7, #QT_BIT, L(l_string)
    mov w9, #4
    tbz w7, #RL_BIT, L(l_emit)
    cmp x3, x1
    b.hs L(l_emit)
    ldrh w7, [x3]
    cmp w7, #'='
    b.eq L(l_op2)
    cmp w7, #'>'
    b.ne L(l_emit)
    cmp w6, #'<'
    b.ne L(l_emit)
L(l_op2):
    add x3, x3, #2
L(l_emit):
    sub x7, x4, x0
    sub x8, x3, x4
    lsr x7, x7, #1
    lsr x8, x8, #1
    stp w9, w7, [x2]
    str w8, [x2, #8]
    add x2, x2, #12
    b L(l_loop)
L(l_done):
    mov x0, x2
    ret

L(l_name):
    mov w9, #2
L(l_name_loop):
    cmp x3, x1
    b.hs L(l_emit)
    ldrh w6, [x3]
    cmp w6, #128
    b.hs L(l_name_more)
    ldrb w7, [x5, x6]
    tbz w7, #CT_BIT, L(l_emit)
L(l_name_more):
    add x3, x3, #2
    b L(l_name_loop)

L(l_number):
    mov w9, #1
L(l_number_loop):
    cmp x3, x1
    b.hs L(l_emit)
    ldrh w6, [x3]
    cmp w6, #128
    b.hs L(l_emit)
    ldrb w7, [x5, x6]
    tst w7, w10
    b.eq L(l_exponent)
    add x3, x3, #2
    b L(l_number_loop)
L(l_exponent):
    orr w6, w6, #32
    cmp w6, #'e'
    b.ne L(l_emit)
    add x11, x3, #2                     // x11 = thử đọc phần mũ
    cmp x11, x1
    b.hs L(l_emit)
    ldrh w6, [x11]
    cmp w6, #'+'
    b.eq L(l_sign)
    cmp w6, #'-'
    b.ne L(l_digit)
L(l_sign):
    add x11, x11, #2
    cmp x11, x1
    b.hs L(l_emit)
    ldrh w6, [x11]
L(l_digit):
    sub w6, w6, #'0'
    cmp w6, #10
    b.hs L(l_emit)
L(l_digits):
    add x11, x11, #2
    mov x3, x11
    cmp x11, x1
    b.hs L(l_emit)
    ldrh w6, [x11]
    sub w6, w6, #'0'
    cmp w6, #10
    b.lo L(l_digits)
    b L(l_emit)

L(l_string):
    mov w9, #5
    cmp x3, x1
    b.hs L(l_emit)
    ldrh w6, [x3], #2
    cmp w6, #'"'
    b.ne L(l_string)
    mov w9, #3
    cmp x3, x1
    b.hs L(l_emit)
    ldrh w6, [x3]
    cmp w6, #'"'
    b.ne L(l_emit)
    add x3, x3, #2
    b L(l_string)
ENDFUNC h_lex
ENDFILE
