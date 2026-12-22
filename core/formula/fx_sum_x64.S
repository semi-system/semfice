#include "kernel_x64.inc.S"
// K02 — tổng f64 có bù sai số, giống từng bit trên mọi ISA.
//
// ĐỊNH NGHĨA (đổi bất kỳ điểm nào là đổi kết quả tính của người dùng):
// 1. 8 làn logic, phần tử i thuộc làn i mod 8. Mỗi làn giữ (s, c), đầu bằng +0:
//      t = s + x;  b = t - s;  e = (s - (t - b)) + (x - b);  c += e;  s = t
// 2. Gộp dạng cây: làn k với k+4, rồi k với k+2, rồi 0 với 1. Gộp (s,c) và
//    (s',c'): cộng s' vào s như bước 1 được t, e; phần bù mới = (c + c') + e.
// 3. Tổng không hữu hạn thì phần bù bằng 0 và NaN là 0x7FF8000000000000.
//
// Làn không có dữ liệu được bỏ qua: cộng +0 không đổi (s, c) vì cả hai không
// bao giờ là -0.
//
// Kernel: in A0 = data, A1 = len, A2 = state. state[0..7] = s, state[8..15] = c.
// Nút thắt: 7 phép cộng mỗi vector, giới hạn bởi số cổng cộng số thực.

// ---------------------------------------------------------------- SSE2
// x bị phá. Tạm: xmm9, xmm10.
.macro STEP_V2 s, c, x
    movapd xmm9, \s
    addpd xmm9, \x                      // t
    movapd xmm10, xmm9
    subpd xmm10, \s                     // b
    subpd \x, xmm10                     // x - b
    subpd xmm10, xmm9                   // -(t - b)
    addpd \s, xmm10
    addpd \s, \x                        // e
    addpd \c, \s
    movapd \s, xmm9
.endm

// Hai làn của phần dư; hết dữ liệu thì nhảy tới s2_done.
.macro TAIL_V2 s, c, off
    cmp A1, 2
    jb L(s2_odd\@)
    movupd xmm8, [A0 + \off]
    STEP_V2 \s, \c, xmm8
    sub A1, 2
    jmp L(s2_next\@)
L(s2_odd\@):
    test A1, A1
    jz L(s2_done)
    movsd xmm8, qword ptr [A0 + \off]
    STEP_V2 \s, \c, xmm8
    jmp L(s2_done)
L(s2_next\@):
.endm

KFUNC _sc_f64_lanes_v2
    FRAME_XMM 5
    xorps xmm0, xmm0
    xorps xmm1, xmm1
    xorps xmm2, xmm2
    xorps xmm3, xmm3
    xorps xmm4, xmm4
    xorps xmm5, xmm5
    xorps xmm6, xmm6
    xorps xmm7, xmm7
    mov r10, A1
    and A1, 7                           // phần dư
    shr r10, 3                          // số khối 8
    jz L(s2_tail)
    .p2align 5
L(s2_loop):
    movupd xmm8, [A0]
    STEP_V2 xmm0, xmm4, xmm8
    movupd xmm8, [A0 + 16]
    STEP_V2 xmm1, xmm5, xmm8
    movupd xmm8, [A0 + 32]
    STEP_V2 xmm2, xmm6, xmm8
    movupd xmm8, [A0 + 48]
    STEP_V2 xmm3, xmm7, xmm8
    add A0, 64
    dec r10
    jnz L(s2_loop)
L(s2_tail):
    TAIL_V2 xmm0, xmm4, 0
    TAIL_V2 xmm1, xmm5, 16
    TAIL_V2 xmm2, xmm6, 32
    TAIL_V2 xmm3, xmm7, 48
L(s2_done):
    movupd [A2], xmm0
    movupd [A2 + 16], xmm1
    movupd [A2 + 32], xmm2
    movupd [A2 + 48], xmm3
    movupd [A2 + 64], xmm4
    movupd [A2 + 80], xmm5
    movupd [A2 + 96], xmm6
    movupd [A2 + 112], xmm7
    FRAME_XMM_RET 5
ENDFUNC _sc_f64_lanes_v2

// ---------------------------------------------------------------- AVX2
.macro STEP_V3 s, c, x
    vaddpd ymm4, \s, \x                 // t
    vsubpd ymm5, ymm4, \s               // b
    vsubpd ymm6, ymm4, ymm5             // t - b
    vsubpd ymm5, ymm5, \x               // b - x
    vsubpd ymm6, \s, ymm6
    vsubpd ymm6, ymm6, ymm5             // e
    vaddpd \c, \c, ymm6
    vmovapd \s, ymm4
.endm

KFUNC _sc_f64_lanes_v3
    FRAME_XMM 2
    vxorpd xmm0, xmm0, xmm0
    vxorpd xmm1, xmm1, xmm1
    vxorpd xmm2, xmm2, xmm2
    vxorpd xmm3, xmm3, xmm3
    mov r10, A1
    and A1, 7
    shr r10, 3
    jz L(s3_tail)
    .p2align 5
L(s3_loop):
    STEP_V3 ymm0, ymm2, [A0]
    STEP_V3 ymm1, ymm3, [A0 + 32]
    add A0, 64
    dec r10
    jnz L(s3_loop)
L(s3_tail):
    test A1, A1
    jz L(s3_done)
    // Cửa sổ trượt trên bảng 8 số -1 rồi 8 số 0 cho đúng A1 phần tử được nạp;
    // phần tử bị che không gây lỗi truy cập và bằng +0.
    lea r11, [rip + SYM(_sc_mask64)]
    shl A1, 3
    sub r11, A1
    vmovdqu ymm7, [r11 + 64]
    vmaskmovpd ymm7, ymm7, [A0]
    STEP_V3 ymm0, ymm2, ymm7
    cmp A1, 32
    jbe L(s3_done)
    vmovdqu ymm7, [r11 + 96]
    vmaskmovpd ymm7, ymm7, [A0 + 32]
    STEP_V3 ymm1, ymm3, ymm7
L(s3_done):
    vmovupd [A2], ymm0
    vmovupd [A2 + 32], ymm1
    vmovupd [A2 + 64], ymm2
    vmovupd [A2 + 96], ymm3
    vzeroupper
    FRAME_XMM_RET 2
ENDFUNC _sc_f64_lanes_v3

// ---------------------------------------------------------------- AVX-512
.macro STEP_V4 x
    vaddpd zmm19, zmm16, \x             // t
    vsubpd zmm20, zmm19, zmm16          // b
    vsubpd zmm21, zmm19, zmm20
    vsubpd zmm20, zmm20, \x
    vsubpd zmm21, zmm16, zmm21
    vsubpd zmm21, zmm21, zmm20          // e
    vaddpd zmm17, zmm17, zmm21
    vmovapd zmm16, zmm19
.endm

// Mảng ngắn chuyển sang bản AVX2: sau lệnh 512-bit, CPU Intel tạm đóng cổng
// vector 1 nên phần gộp 128-bit chạy chậm hơn phần tiết kiệm được.
#define V4_MIN 256
KFUNC _sc_f64_lanes_v4
    NOFRAME
    cmp A1, V4_MIN
    jb SYM(_sc_f64_lanes_v3)
    vpxorq xmm16, xmm16, xmm16
    vpxorq xmm17, xmm17, xmm17
    mov r10, A1
    and A1d, 7
    shr r10, 3
    jz L(s4_tail)
    .p2align 5
L(s4_loop):
    STEP_V4 [A0]
    add A0, 64
    dec r10
    jnz L(s4_loop)
L(s4_tail):
    test A1d, A1d
    jz L(s4_done)
    mov eax, -1
    bzhi eax, eax, A1d
    kmovd k1, eax
    vmovupd zmm18{k1}{z}, [A0]
    STEP_V4 zmm18
L(s4_done):
    vmovupd [A2], zmm16
    vmovupd [A2 + 64], zmm17
    ret
ENDFUNC _sc_f64_lanes_v4

// ---------------------------------------------------------------- API
// TwoSum: t = a + b, a trở thành sai số, b bị phá. Tạm: xmm5.
.macro TWOSUM a, b, t
    movapd \t, \a
    addpd \t, \b
    movapd xmm5, \t
    subpd xmm5, \a
    subpd \b, xmm5
    subpd xmm5, \t
    addpd \a, xmm5
    addpd \a, \b
.endm

// void sc_f64_sum2(const double *data, uint64_t len, double out[2])
#define S2_S    SHADOW
#define S2_OUT  SHADOW+128
#define S2_SIZE SHADOW+152
PFUNC sc_f64_sum2
    FRAME S2_SIZE
    cmp A1, 8
    jbe L(short)
    mov [rsp + S2_OUT], A2
    lea A2, [rsp + S2_S]
    call [rip + SYM(_sc_tab_f64_lanes)]
    lea r10, [rsp + S2_S]
    mov r11, [rsp + S2_OUT]
    movupd xmm0, [r10]           // làn 0,1
    movupd xmm1, [r10 + 16]      // làn 2,3
    movupd xmm2, [r10 + 32]      // làn 4,5
    movupd xmm3, [r10 + 48]      // làn 6,7
    // Tầng 1: k với k+4
    TWOSUM xmm0, xmm2, xmm4             // xmm4 = s, xmm0 = e
    movupd xmm2, [r10 + 64]
    movupd xmm5, [r10 + 96]
    addpd xmm2, xmm5
    addpd xmm0, xmm2                    // c làn 0,1
    TWOSUM xmm1, xmm3, xmm2             // xmm2 = s, xmm1 = e
    movupd xmm3, [r10 + 80]
    movupd xmm5, [r10 + 112]
    addpd xmm3, xmm5
    addpd xmm1, xmm3                    // c làn 2,3
L(level2):                              // s: xmm4, xmm2   c: xmm0, xmm1
    TWOSUM xmm4, xmm2, xmm3             // xmm3 = s, xmm4 = e
    addpd xmm0, xmm1
    addpd xmm0, xmm4
    // Tầng 3: làn 0 với làn 1
    movapd xmm2, xmm3
    unpckhpd xmm2, xmm2
    TWOSUM xmm3, xmm2, xmm4             // xmm4 = S, xmm3 = e
    movapd xmm1, xmm0
    unpckhpd xmm1, xmm1
    addsd xmm0, xmm1
    addsd xmm0, xmm3                    // C
    movapd xmm2, xmm4
    subsd xmm2, xmm2                    // NaN khi S không hữu hạn
    ucomisd xmm2, xmm2
    jp L(nonfinite)
L(store_out):
    movsd qword ptr [r11], xmm4
    movsd qword ptr [r11 + 8], xmm0
    FRAME_RET S2_SIZE

    // Tới 8 phần tử: mỗi làn có nhiều nhất một giá trị nên s = x, c = 0.
    // Cộng +0 để -0 thành +0 như khi chạy qua làn.
L(short):
#if !defined(_WIN32)
    .cfi_adjust_cfa_offset S2_SIZE      // FRAME_RET ở trên đã đưa CFA về 0
#endif
    mov r11, A2
    xorps xmm0, xmm0
    xorps xmm1, xmm1
    xorps xmm2, xmm2
    xorps xmm3, xmm3
.macro LOAD_SHORT reg, off
    cmp A1, 2
    jb L(sh_odd\@)
    movupd \reg, [A0 + \off]
    sub A1, 2
    jmp L(sh_next\@)
L(sh_odd\@):
    test A1, A1
    jz L(sh_go)
    movsd \reg, qword ptr [A0 + \off]
    jmp L(sh_go)
L(sh_next\@):
.endm
    LOAD_SHORT xmm0, 0
    LOAD_SHORT xmm1, 16
    LOAD_SHORT xmm2, 32
    LOAD_SHORT xmm3, 48
L(sh_go):
    xorps xmm5, xmm5
    addpd xmm0, xmm5
    addpd xmm1, xmm5
    TWOSUM xmm0, xmm2, xmm4
    TWOSUM xmm1, xmm3, xmm2
    xorps xmm5, xmm5                    // (c + c') + e với c = c' = +0
    addpd xmm0, xmm5
    addpd xmm1, xmm5
    jmp L(level2)

L(nonfinite):
    xorps xmm0, xmm0
    ucomisd xmm4, xmm4
    jnp L(store_out)
    mov rax, 0x7FF8000000000000
    movq xmm4, rax
    jmp L(store_out)
ENDFUNC sc_f64_sum2

// double sc_f64_sum(const double *data, uint64_t len)
#define S1_OUT  SHADOW
#define S1_SIZE SHADOW+24
PFUNC sc_f64_sum
    FRAME S1_SIZE
    lea A2, [rsp + S1_OUT]
    call SYM(sc_f64_sum2)
    movsd xmm0, qword ptr [rsp + S1_OUT]
    addsd xmm0, qword ptr [rsp + S1_OUT + 8]
    FRAME_RET S1_SIZE
ENDFUNC sc_f64_sum

    RODATA
    .p2align 6
#if defined(__APPLE__)
    .private_extern SYM(_sc_mask64)
#elif defined(__ELF__)
    .hidden _sc_mask64
#endif
    .globl SYM(_sc_mask64)
SYM(_sc_mask64):
    .quad -1, -1, -1, -1, -1, -1, -1, -1
    .quad 0, 0, 0, 0, 0, 0, 0, 0
ENDFILE
