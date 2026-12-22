#include "kernel_a64.inc.S"
// K01 — tìm code unit đầu tiên bằng unit trong data[0..len). Bản NEON.
// in : x0 = data, x1 = len, w2 = unit      out: x0 = index, hoặc -1
// Không đọc ngoài [data, data+len).

// ARM64 hiện chỉ có một mức nên không cần bảng dispatch.
PFUNC sc_isa_select
    NOFRAME
    mov w0, #0
    ret
ENDFUNC sc_isa_select

PFUNC sc_u16_index
    NOFRAME
    dup v0.8h, w2
    mov x8, #0                          // x8 = vị trí đang xét
    cmp x1, #8
    b.lo L(small)
    sub x9, x1, #8                      // vị trí cuối đọc được 8 unit
    cmp x1, #32
    b.lo L(loop8)
    sub x10, x1, #32
    LOOP_ALIGN
L(loop32):
    add x11, x0, x8, lsl #1
    ldp q1, q2, [x11]
    ldp q3, q4, [x11, #32]
    cmeq v1.8h, v1.8h, v0.8h
    cmeq v2.8h, v2.8h, v0.8h
    cmeq v3.8h, v3.8h, v0.8h
    cmeq v4.8h, v4.8h, v0.8h
    uzp1 v1.16b, v1.16b, v2.16b         // mỗi unit còn 1 byte
    uzp1 v3.16b, v3.16b, v4.16b
    orr v5.16b, v1.16b, v3.16b
    umaxp v5.4s, v5.4s, v5.4s
    fmov x12, d5
    cbnz x12, L(found32)
    add x8, x8, #32
    cmp x8, x10
    b.ls L(loop32)
L(loop8):
    cmp x8, x9
    b.hi L(tail)
    add x11, x0, x8, lsl #1
    ldr q1, [x11]
    cmeq v1.8h, v1.8h, v0.8h
    xtn v1.8b, v1.8h
    fmov x12, d1
    cbnz x12, L(found8)
    add x8, x8, #8
    b L(loop8)
L(tail):
    cmp x8, x1
    b.eq L(none)
    mov x8, x9                          // đọc chồng 8 unit cuối
    add x11, x0, x8, lsl #1
    ldr q1, [x11]
    cmeq v1.8h, v1.8h, v0.8h
    xtn v1.8b, v1.8h
    fmov x12, d1
    cbz x12, L(none)
L(found8):                              // 8 bit cho mỗi unit
    rbit x12, x12
    clz x12, x12
    add x0, x8, x12, lsr #3
    ret
L(found32):
    shrn v1.8b, v1.8h, #4               // 4 bit cho mỗi unit
    fmov x12, d1
    cbnz x12, L(found16)
    add x8, x8, #16
    shrn v3.8b, v3.8h, #4
    fmov x12, d3
L(found16):
    rbit x12, x12
    clz x12, x12
    add x0, x8, x12, lsr #2
    ret
L(small):
    and w2, w2, #0xffff
L(small_loop):
    cmp x8, x1
    b.eq L(none)
    ldrh w12, [x0, x8, lsl #1]
    cmp w12, w2
    b.eq L(small_found)
    add x8, x8, #1
    b L(small_loop)
L(small_found):
    mov x0, x8
    ret
L(none):
    mov x0, #-1
    ret
ENDFUNC sc_u16_index
ENDFILE
