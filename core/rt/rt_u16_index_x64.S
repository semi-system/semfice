#include "kernel_x64.inc.S"
// K01 — tìm code unit đầu tiên bằng unit trong data[0..len).
// in : A0 = data, A1 = len (code unit), A2w = unit
// out: rax = index, hoặc -1
// Không đọc ngoài [data, data+len). Phần đuôi đọc chồng lên phần đã xét, hoặc
// dùng mask ở v4.

// ---------------------------------------------------------------- SSE2
KFUNC _sc_u16_index_v2
    NOFRAME
    movd xmm0, A2d
    pshuflw xmm0, xmm0, 0
    punpcklqdq xmm0, xmm0
    cmp A1, 8
    jb L(v2_small)
    xor eax, eax
    lea r9, [A1 - 8]                    // vị trí cuối đọc được 8 unit
    cmp A1, 32
    jb L(v2_loop8)
    lea r10, [A1 - 32]
    .p2align 5
L(v2_loop32):
    movdqu xmm1, [A0 + rax*2]
    movdqu xmm2, [A0 + rax*2 + 16]
    movdqu xmm3, [A0 + rax*2 + 32]
    movdqu xmm4, [A0 + rax*2 + 48]
    pcmpeqw xmm1, xmm0
    pcmpeqw xmm2, xmm0
    pcmpeqw xmm3, xmm0
    pcmpeqw xmm4, xmm0
    packsswb xmm1, xmm2                 // mỗi unit còn 1 byte
    packsswb xmm3, xmm4
    movdqa xmm5, xmm1
    por xmm5, xmm3
    pmovmskb r11d, xmm5
    test r11d, r11d
    jnz L(v2_found32)
    add rax, 32
    cmp rax, r10
    jbe L(v2_loop32)
L(v2_loop8):
    cmp rax, r9
    ja L(v2_tail)
    movdqu xmm1, [A0 + rax*2]
    pcmpeqw xmm1, xmm0
    pmovmskb r11d, xmm1
    test r11d, r11d
    jnz L(v2_found8)
    add rax, 8
    jmp L(v2_loop8)
L(v2_tail):
    cmp rax, A1
    je L(v2_none)
    mov rax, r9
    movdqu xmm1, [A0 + rax*2]
    pcmpeqw xmm1, xmm0
    pmovmskb r11d, xmm1
    test r11d, r11d
    jz L(v2_none)
L(v2_found8):
    bsf r11d, r11d
    shr r11d, 1
    add rax, r11
    ret
L(v2_found32):
    pmovmskb r11d, xmm1
    pmovmskb r10d, xmm3
    shl r10d, 16
    or r11d, r10d
    bsf r11d, r11d
    add rax, r11
    ret
L(v2_small):
    cmp A1, 4
    jb L(v2_tiny)
    movq xmm1, qword ptr [A0]           // 4 unit đầu và 4 unit cuối
    movq xmm2, qword ptr [A0 + A1*2 - 8]
    punpcklqdq xmm1, xmm2
    pcmpeqw xmm1, xmm0
    pmovmskb r11d, xmm1
    test r11d, r11d
    jz L(v2_none)
    bsf eax, r11d
    shr eax, 1
    lea r10, [rax + A1 - 8]
    cmp eax, 4
    cmovae rax, r10
    ret
L(v2_tiny):
    xor eax, eax
L(v2_tiny_loop):
    cmp rax, A1
    je L(v2_none)
    cmp word ptr [A0 + rax*2], A2w
    je L(v2_done)
    inc rax
    jmp L(v2_tiny_loop)
L(v2_none):
    mov rax, -1
L(v2_done):
    ret
ENDFUNC _sc_u16_index_v2

// ---------------------------------------------------------------- AVX2 + BMI
KFUNC _sc_u16_index_v3
    NOFRAME
    vmovd xmm0, A2d
    vpbroadcastw ymm0, xmm0
    cmp A1, 16
    jb L(v3_small)
    xor eax, eax
    lea r9, [A1 - 16]
    cmp A1, 64
    jb L(v3_loop16)
    lea r10, [A0 + A1*2 - 128]          // địa chỉ cuối đọc được 64 unit
    mov rax, A0                         // dùng con trỏ: địa chỉ có index bị tách
                                        // thành 2 micro-op, chậm hơn ~25%
    cmp A1, 256
    jb L(v3_loop64)
    lea r9, [A0 + A1*2 - 256]
    .p2align 6
// Vòng chính 128 unit: gộp 8 phép so vào một lần kiểm tra để bớt lệnh vô hướng
// tranh cổng p0/p1. Trúng thì để vòng 64 unit bên dưới định vị.
L(v3_loop128):
    vpcmpeqw ymm1, ymm0, [rax]
    vpcmpeqw ymm2, ymm0, [rax + 32]
    vpcmpeqw ymm3, ymm0, [rax + 64]
    vpcmpeqw ymm4, ymm0, [rax + 96]
    vpor ymm1, ymm1, ymm2
    vpor ymm3, ymm3, ymm4
    vpcmpeqw ymm2, ymm0, [rax + 128]
    vpcmpeqw ymm4, ymm0, [rax + 160]
    vpor ymm1, ymm1, ymm3
    vpor ymm2, ymm2, ymm4
    vpcmpeqw ymm3, ymm0, [rax + 192]
    vpcmpeqw ymm5, ymm0, [rax + 224]
    vpor ymm1, ymm1, ymm2
    vpor ymm3, ymm3, ymm5
    vpor ymm1, ymm1, ymm3
    vpmovmskb r11d, ymm1
    test r11d, r11d
    jnz L(v3_loop64)
    add rax, 256
    cmp rax, r9
    jbe L(v3_loop128)
    cmp rax, r10
    ja L(v3_after64)
    .p2align 5
L(v3_loop64):
    vpcmpeqw ymm1, ymm0, [rax]
    vpcmpeqw ymm2, ymm0, [rax + 32]
    vpcmpeqw ymm3, ymm0, [rax + 64]
    vpcmpeqw ymm4, ymm0, [rax + 96]
    vpor ymm5, ymm1, ymm2
    vpor ymm5, ymm5, ymm3
    vpor ymm5, ymm5, ymm4
    vpmovmskb r11d, ymm5
    test r11d, r11d
    jnz L(v3_found64)
    sub rax, -128
    cmp rax, r10
    jbe L(v3_loop64)
L(v3_after64):
    lea r9, [A1 - 16]
    sub rax, A0
    shr rax, 1
L(v3_loop16):
    cmp rax, r9
    ja L(v3_tail)
    vpcmpeqw ymm1, ymm0, [A0 + rax*2]
    vpmovmskb r11d, ymm1
    test r11d, r11d
    jnz L(v3_found16)
    add rax, 16
    jmp L(v3_loop16)
L(v3_tail):
    cmp rax, A1
    je L(v3_none)
    mov rax, r9
    vpcmpeqw ymm1, ymm0, [A0 + rax*2]
    vpmovmskb r11d, ymm1
    test r11d, r11d
    jz L(v3_none)
L(v3_found16):
    tzcnt r11d, r11d
    shr r11d, 1
    add rax, r11
    vzeroupper
    ret
L(v3_found64):
    sub rax, A0
    shr rax, 1
    vpacksswb ymm1, ymm1, ymm2
    vpacksswb ymm3, ymm3, ymm4
    vpermq ymm1, ymm1, 0xD8             // pack chạy theo làn 128, xếp lại thứ tự
    vpermq ymm3, ymm3, 0xD8
    vpmovmskb r11d, ymm1
    vpmovmskb r10d, ymm3
    shl r10, 32
    or r11, r10
    tzcnt r11, r11
    add rax, r11
    vzeroupper
    ret
L(v3_small):
    cmp A1, 8
    jb L(v3_small8)
    vpcmpeqw xmm1, xmm0, [A0]
    vpcmpeqw xmm2, xmm0, [A0 + A1*2 - 16]
    vpacksswb xmm1, xmm1, xmm2
    vpmovmskb r11d, xmm1
    test r11d, r11d
    jz L(v3_none)
    tzcnt eax, r11d
    lea r10, [rax + A1 - 16]
    cmp eax, 8
    cmovae rax, r10
    vzeroupper
    ret
L(v3_small8):
    cmp A1, 4
    jb L(v3_tiny)
    vmovq xmm1, qword ptr [A0]
    vmovhps xmm1, xmm1, qword ptr [A0 + A1*2 - 8]
    vpcmpeqw xmm1, xmm1, xmm0
    vpmovmskb r11d, xmm1
    test r11d, r11d
    jz L(v3_none)
    tzcnt eax, r11d
    shr eax, 1
    lea r10, [rax + A1 - 8]
    cmp eax, 4
    cmovae rax, r10
    vzeroupper
    ret
L(v3_tiny):
    xor eax, eax
L(v3_tiny_loop):
    cmp rax, A1
    je L(v3_none)
    cmp word ptr [A0 + rax*2], A2w
    je L(v3_done)
    inc rax
    jmp L(v3_tiny_loop)
L(v3_none):
    mov rax, -1
L(v3_done):
    vzeroupper
    ret
ENDFUNC _sc_u16_index_v3

// ---------------------------------------------------------------- AVX-512 BW
// Chỉ dùng zmm16-31 nên không cần vzeroupper.
KFUNC _sc_u16_index_v4
    NOFRAME
    vpbroadcastw zmm16, A2d
    xor eax, eax
    cmp A1, 32
    jbe L(v4_tail)
    cmp A1, 128
    jb L(v4_loop32)
    lea r10, [A0 + A1*2 - 256]
    mov rax, A0
    .p2align 5
L(v4_loop128):                          // unit trùng thành 0 sau xor
    vpxorq zmm17, zmm16, [rax]
    vpxorq zmm18, zmm16, [rax + 64]
    vpxorq zmm19, zmm16, [rax + 128]
    vpxorq zmm20, zmm16, [rax + 192]
    vpminuw zmm21, zmm17, zmm18
    vpminuw zmm22, zmm19, zmm20
    vpminuw zmm21, zmm21, zmm22
    vptestnmw k1, zmm21, zmm21
    kortestd k1, k1
    jnz L(v4_found128)
    add rax, 256
    cmp rax, r10
    jbe L(v4_loop128)
    sub rax, A0
    shr rax, 1
L(v4_loop32):
    lea r9, [rax + 32]
    cmp r9, A1
    ja L(v4_tail)
    vpcmpeqw k1, zmm16, [A0 + rax*2]
    kmovd r11d, k1
    test r11d, r11d
    jnz L(v4_found)
    mov rax, r9
    jmp L(v4_loop32)
L(v4_tail):                             // còn 0..32 unit
    mov r9, A1
    sub r9, rax
    mov r11d, -1
    bzhi r11d, r11d, r9d
    kmovd k1, r11d
    vpcmpeqw k1{k1}, zmm16, [A0 + rax*2]
    kmovd r11d, k1
    test r11d, r11d
    jz L(v4_none)
L(v4_found):
    tzcnt r11d, r11d
    add rax, r11
    ret
L(v4_none):
    mov rax, -1
    ret
L(v4_found128):
    sub rax, A0
    shr rax, 1
    vptestnmw k1, zmm17, zmm17
    vptestnmw k2, zmm18, zmm18
    kunpckdq k1, k2, k1
    kmovq r11, k1
    test r11, r11
    jnz L(v4_found64)
    add rax, 64
    vptestnmw k1, zmm19, zmm19
    vptestnmw k2, zmm20, zmm20
    kunpckdq k1, k2, k1
    kmovq r11, k1
L(v4_found64):
    tzcnt r11, r11
    add rax, r11
    ret
ENDFUNC _sc_u16_index_v4
ENDFILE
