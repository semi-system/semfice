#include "kernel_a64.inc.S"
// K02 — tổng f64 có bù sai số, bản NEON. Định nghĩa ở đầu fx_sum_x64.S; phép
// tính và thứ tự ở đây phải cho đúng từng bit như thế.
//
// s: v0-v3   c: v4-v7   x: v20-v23   tạm: v16-v19

// Cộng x vào (s, c) của hai làn.
.macro STEP s, c, x
    fadd v17.2d, \s\().2d, \x\().2d     // t
    fsub v18.2d, v17.2d, \s\().2d       // b
    fsub v19.2d, v17.2d, v18.2d
    fsub v18.2d, v18.2d, \x\().2d
    fsub v19.2d, \s\().2d, v19.2d
    fsub v19.2d, v19.2d, v18.2d         // e
    fadd \c\().2d, \c\().2d, v19.2d
    mov \s\().16b, v17.16b
.endm

// Gộp (s2, c2) vào (s, c).
.macro MERGE s, c, s2, c2
    fadd \c\().2d, \c\().2d, \c2\().2d
    STEP \s, \c, \s2
.endm

// Hai làn của phần dư; hết dữ liệu thì nhảy tới reduce.
.macro TAIL s, c
    cmp x1, #2
    b.lo L(odd\@)
    ldr q20, [x0], #16
    STEP \s, \c, v20
    sub x1, x1, #2
    b L(next\@)
L(odd\@):
    cbz x1, L(reduce)
    ldr d20, [x0]                       // nửa cao tự bằng +0
    STEP \s, \c, v20
    b L(reduce)
L(next\@):
.endm

// void sc_f64_sum2(const double *data, uint64_t len, double out[2])
PFUNC sc_f64_sum2
    NOFRAME
    movi v0.2d, #0
    movi v1.2d, #0
    movi v2.2d, #0
    movi v3.2d, #0
    movi v4.2d, #0
    movi v5.2d, #0
    movi v6.2d, #0
    movi v7.2d, #0
    lsr x9, x1, #3
    and x1, x1, #7
    cbz x9, L(tail)
    LOOP_ALIGN
L(loop):
    ldp q20, q21, [x0]
    ldp q22, q23, [x0, #32]
    STEP v0, v4, v20
    STEP v1, v5, v21
    STEP v2, v6, v22
    STEP v3, v7, v23
    add x0, x0, #64
    subs x9, x9, #1
    b.ne L(loop)
L(tail):
    TAIL v0, v4
    TAIL v1, v5
    TAIL v2, v6
    TAIL v3, v7
L(reduce):
    MERGE v0, v4, v2, v6                // k với k+4
    MERGE v1, v5, v3, v7
    MERGE v0, v4, v1, v5                // k với k+2
    dup v1.2d, v0.d[1]                  // làn 0 với làn 1
    dup v5.2d, v4.d[1]
    MERGE v0, v4, v1, v5
    fsub d17, d0, d0                    // NaN khi S không hữu hạn
    fcmp d17, d17
    b.vc L(finite)
    fmov d4, xzr
    fcmp d0, d0
    b.vc L(finite)
    mov x9, #0x7FF8000000000000
    fmov d0, x9
L(finite):
    stp d0, d4, [x2]
    ret
ENDFUNC sc_f64_sum2

// double sc_f64_sum(const double *data, uint64_t len)
PFUNC sc_f64_sum
    FRAME 48
    add x2, sp, #32
    bl SYM(sc_f64_sum2)
    ldp d0, d1, [sp, #32]
    fadd d0, d0, d1
    FRAME_RET 48
ENDFUNC sc_f64_sum
ENDFILE
