#include "kernel_x64.inc.S"
// Nhận diện CPU và bảng dispatch.
// Bảng trỏ sẵn vào bản cơ sở nên gọi API trước sc_isa_select vẫn an toàn.

#define V3_LEAF1_ECX  0x18401000        /* OSXSAVE | AVX | MOVBE | FMA  */
#define V3_LEAF7_EBX  0x00000128        /* BMI2 | AVX2 | BMI1           */
#define V3_EXT_ECX    0x00000020        /* LZCNT                        */
#define V4_LEAF7_EBX  0xD0030000        /* VL | BW | CD | DQ | F        */

// uint32_t sc_isa_select(uint32_t max_level)
PFUNC sc_isa_select
    push rbx
#if defined(_WIN32)
    .seh_pushreg rbx
    .seh_endprologue
    mov r8d, ecx
#else
    .cfi_adjust_cfa_offset 8
    .cfi_offset rbx, -16
    mov r8d, edi
#endif
    xor r9d, r9d                        // r9d = mức chọn được
    xor eax, eax
    cpuid
    cmp eax, 7
    jb L(pick)
    mov eax, 1
    cpuid
    and ecx, V3_LEAF1_ECX
    cmp ecx, V3_LEAF1_ECX
    jne L(pick)
    mov eax, 0x80000000
    cpuid
    cmp eax, 0x80000001
    jb L(pick)
    mov eax, 0x80000001
    cpuid
    test ecx, V3_EXT_ECX
    jz L(pick)
    xor ecx, ecx                        // OS có lưu thanh ghi vector không
    xgetbv
    mov r10d, eax
    and eax, 0x06
    cmp eax, 0x06
    jne L(pick)
    mov eax, 7
    xor ecx, ecx
    cpuid
    mov eax, ebx
    and eax, V3_LEAF7_EBX
    cmp eax, V3_LEAF7_EBX
    jne L(pick)
    mov r9d, 1
    and r10d, 0xE6
    cmp r10d, 0xE6
    jne L(pick)
    and ebx, V4_LEAF7_EBX
    cmp ebx, V4_LEAF7_EBX
    jne L(pick)
    mov r9d, 2
L(pick):
    cmp r9d, r8d
    cmova r9d, r8d
    cmp r9d, 1
    ja L(use_v4)
    je L(use_v3)
    lea rax, [rip + SYM(_sc_u16_index_v2)]
    lea rcx, [rip + SYM(_sc_f64_lanes_v2)]
    jmp L(store)
L(use_v3):
    lea rax, [rip + SYM(_sc_u16_index_v3)]
    lea rcx, [rip + SYM(_sc_f64_lanes_v3)]
    jmp L(store)
L(use_v4):
    lea rax, [rip + SYM(_sc_u16_index_v4)]
    lea rcx, [rip + SYM(_sc_f64_lanes_v4)]
L(store):
    mov [rip + SYM(_sc_tab_u16_index)], rax
    mov [rip + SYM(_sc_tab_f64_lanes)], rcx
    mov eax, r9d
    pop rbx
#if !defined(_WIN32)
    .cfi_adjust_cfa_offset -8
    .cfi_restore rbx
#endif
    ret
ENDFUNC sc_isa_select

PFUNC sc_u16_index
    NOFRAME
    jmp [rip + SYM(_sc_tab_u16_index)]
ENDFUNC sc_u16_index

    .data
    .p2align 6
#if defined(__ELF__)
    .hidden _sc_tab_u16_index
    .hidden _sc_tab_f64_lanes
#elif defined(__APPLE__)
    .private_extern SYM(_sc_tab_u16_index)
    .private_extern SYM(_sc_tab_f64_lanes)
#endif
    .globl SYM(_sc_tab_u16_index)
SYM(_sc_tab_u16_index):
    .quad SYM(_sc_u16_index_v2)
    .globl SYM(_sc_tab_f64_lanes)
SYM(_sc_tab_f64_lanes):
    .quad SYM(_sc_f64_lanes_v2)
ENDFILE
