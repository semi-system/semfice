#include "kernel_x64.inc.S"
// Bản viết tay x86-64 của ba routine trong cổng quyết định; thuật toán giống gate_ref.c.
#if defined(_WIN32)
#define A3 r9
#define T9 rsi          /* tạm thứ tư, phải lưu */
#define T9d esi
#define T9w si
#else
#define A3 rcx
#define T9 r9
#define T9d r9d
#define T9w r9w
#endif
#define SP 1
#define DG 2
#define ID 4
#define CT 8
#define QT 16
#define RL 32
#define DT 64

// A0 = map, A1 = key
PFUNC h_map_slot
    NOFRAME
    movabs rax, 0x9E3779B97F4A7C15
    mov r10d, [A0 + 8]                  // mask < 2^32
    mov r11, [A0]
    imul rax, A1
    shr rax, 32
    shl rax, 4                          // từ đây dùng độ lệch byte
    shl r10, 4
    .p2align 4
L(m_loop):
    and rax, r10
    mov r9, [r11 + rax]
    cmp r9, A1
    je L(m_done)
    add rax, 16
    test r9, r9
    jnz L(m_loop)
    sub rax, 16
L(m_done):
    add rax, r11
    ret
ENDFUNC h_map_slot

// A0 = hay, A1 = n, A2 = needle, A3 = k
PFUNC h_find
#if defined(_WIN32)
    push rsi
    .seh_pushreg rsi
    .seh_endprologue
#endif
    test A3, A3
    jz L(f_zero)
    sub A1, A3
    jb L(f_none)
    movzx r10d, word ptr [A2]
    lea A1, [A0 + A1*2]                 // vị trí cuối có thể khớp
    mov rax, A0
    .p2align 4
L(f_scan):
    cmp [rax], r10w
    je L(f_verify)
L(f_next):
    add rax, 2
    cmp rax, A1
    jbe L(f_scan)
L(f_none):
    mov rax, -1
    jmp L(f_ret)
L(f_verify):
    mov r11d, 1
L(f_cmp):
    cmp r11, A3
    je L(f_found)
    movzx T9d, word ptr [rax + r11*2]
    inc r11
    cmp T9w, [A2 + r11*2 - 2]
    je L(f_cmp)
    jmp L(f_next)
L(f_found):
    sub rax, A0
    shr rax, 1
    jmp L(f_ret)
L(f_zero):
    xor eax, eax
L(f_ret):
#if defined(_WIN32)
    pop rsi
#endif
    ret
ENDFUNC h_find

// A0 = src, A1 = len, A2 = out. r9 = đọc tới đâu, r10 = đầu token, r11 = bảng lớp
PFUNC h_lex
    NOFRAME
    mov r9, A0
    lea A1, [A0 + A1*2]
    lea r11, [rip + SYM(gate_class)]
    .p2align 4
L(l_loop):
    cmp r9, A1
    jae L(l_done)
    movzx eax, word ptr [r9]
    mov r10, r9
    add r9, 2
    cmp eax, 128
    jae L(l_name)
    movzx eax, byte ptr [r11 + rax]
    test al, SP
    jnz L(l_loop)
    test al, ID
    jnz L(l_name)
    test al, DG | DT
    jnz L(l_number)
    test al, QT | RL
    jz L(l_op)
    test al, QT
    jnz L(l_string)
    cmp r9, A1
    jae L(l_op)
    movzx eax, word ptr [r9]
    cmp eax, '='
    je L(l_op2)
    cmp eax, '>'
    jne L(l_op)
    cmp word ptr [r10], '<'
    jne L(l_op)
L(l_op2):
    add r9, 2
L(l_op):
    mov eax, 4
L(l_emit):
    mov [A2], eax
    mov rax, r9
    sub rax, r10
    sub r10, A0
    shr eax, 1
    shr r10, 1
    mov [A2 + 8], eax
    mov [A2 + 4], r10d
    add A2, 12
    jmp L(l_loop)
L(l_done):
    mov rax, A2
    ret

    .p2align 4
L(l_name):
    cmp r9, A1
    jae L(l_name_end)
    movzx eax, word ptr [r9]
    cmp eax, 128
    jae L(l_name_more)
    test byte ptr [r11 + rax], CT
    jz L(l_name_end)
L(l_name_more):
    add r9, 2
    jmp L(l_name)
L(l_name_end):
    mov eax, 2
    jmp L(l_emit)

    .p2align 4
L(l_number):
    cmp r9, A1
    jae L(l_number_end)
    movzx eax, word ptr [r9]
    cmp eax, 128
    jae L(l_number_end)
    test byte ptr [r11 + rax], DG | DT
    jz L(l_exponent)
    add r9, 2
    jmp L(l_number)
L(l_exponent):
    or eax, 32
    cmp eax, 'e'
    jne L(l_number_end)
    mov [A2], r9                        // ô token sắp ghi: giữ tạm chỗ kết thúc số
    add r9, 2
    cmp r9, A1
    jae L(l_exp_end)
    movzx eax, word ptr [r9]
    cmp eax, '+'
    je L(l_sign)
    cmp eax, '-'
    jne L(l_digit)
L(l_sign):
    add r9, 2
    cmp r9, A1
    jae L(l_exp_end)
    movzx eax, word ptr [r9]
L(l_digit):
    sub eax, '0'
    cmp eax, 10
    jae L(l_exp_end)
L(l_digits):
    add r9, 2
    mov [A2], r9
    cmp r9, A1
    jae L(l_exp_end)
    movzx eax, word ptr [r9]
    sub eax, '0'
    cmp eax, 10
    jb L(l_digits)
L(l_exp_end):
    mov r9, [A2]
L(l_number_end):
    mov eax, 1
    jmp L(l_emit)

L(l_string):
    cmp r9, A1
    jae L(l_bad)
    movzx eax, word ptr [r9]
    add r9, 2
    cmp eax, '"'
    jne L(l_string)
    cmp r9, A1
    jae L(l_string_end)
    cmp word ptr [r9], '"'
    jne L(l_string_end)
    add r9, 2
    jmp L(l_string)
L(l_string_end):
    mov eax, 3
    jmp L(l_emit)
L(l_bad):
    mov eax, 5
    jmp L(l_emit)
ENDFUNC h_lex
ENDFILE
