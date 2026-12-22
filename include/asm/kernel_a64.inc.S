// Macro cho kernel AArch64 viết tay (Windows, Linux, macOS).
//
// Dùng tự do: x0-x15, v0-v7, v16-v31. Không dùng x18 (hệ điều hành giữ).
// Tránh v8-v15 vì phải bảo toàn nửa thấp. x16/x17 linker có thể ghi khi call.

#if defined(__APPLE__)
#define SYM(x) _##x
#define L(x) L##x
#else
#define SYM(x) x
#define L(x) .L##x
#endif

.macro FUNC_HEAD name
    .text
    .p2align 5
#if defined(__APPLE__)
    .globl _\name
#elif defined(_WIN32)
    .globl \name
    .def \name
    .scl 2
    .type 32
    .endef
    .seh_proc \name
#else
    .globl \name
    .type \name, %function
#endif
.endm

.macro FUNC_LABEL name
#if defined(__APPLE__)
_\name:
    .cfi_startproc
#elif defined(_WIN32)
\name:
#else
\name:
    .cfi_startproc
#endif
.endm

.macro PFUNC name
    FUNC_HEAD \name
    FUNC_LABEL \name
.endm

.macro KFUNC name
    FUNC_HEAD \name
#if defined(__APPLE__)
    .private_extern _\name
#elif !defined(_WIN32)
    .hidden \name
#endif
    FUNC_LABEL \name
.endm

.macro NOFRAME
#if defined(_WIN32)
    .seh_endprologue
#endif
.endm

// Frame: lưu x29/x30 và x19/x20 ở đỉnh, còn lại là biến cục bộ từ [sp+32].
// size chia hết cho 16 và nhỏ hơn 512.
.macro FRAME size
    stp x29, x30, [sp, #-(\size)]!
#if defined(_WIN32)
    .seh_save_fplr_x \size
#else
    .cfi_def_cfa_offset \size
    .cfi_offset x29, -(\size)
    .cfi_offset x30, -(\size)+8
#endif
    stp x19, x20, [sp, #16]
#if defined(_WIN32)
    .seh_save_regp x19, 16
#else
    .cfi_offset x19, -(\size)+16
    .cfi_offset x20, -(\size)+24
#endif
    mov x29, sp
#if defined(_WIN32)
    .seh_set_fp
    .seh_endprologue
#endif
.endm

.macro FRAME_RET size
#if defined(_WIN32)
    .seh_startepilogue
#endif
    ldp x19, x20, [sp, #16]
#if defined(_WIN32)
    .seh_save_regp x19, 16
#endif
    ldp x29, x30, [sp], #(\size)
#if defined(_WIN32)
    .seh_save_fplr_x \size
    .seh_endepilogue
#else
    .cfi_restore x19
    .cfi_restore x20
    .cfi_restore x29
    .cfi_restore x30
    .cfi_def_cfa_offset 0
#endif
    ret
.endm

.macro ENDFUNC name
#if defined(_WIN32)
    .seh_endproc
#elif defined(__APPLE__)
    .cfi_endproc
#else
    .cfi_endproc
    .size \name, .-\name
#endif
.endm

// Căn đầu vòng lặp. Trên Windows, clang cần biết chính xác độ dài hàm để ghi
// unwind info nên không chấp nhận căn lề giữa hàm.
.macro LOOP_ALIGN
#if !defined(_WIN32)
    .p2align 5
#endif
.endm

.macro ENDFILE
#if defined(__ELF__)
    .section .note.GNU-stack,"",%progbits
#endif
.endm
