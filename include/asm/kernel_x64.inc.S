// Macro cho kernel x86-64 viết tay. Cú pháp Intel, không dùng tiền tố thanh ghi.
//
// Thanh ghi dùng chung được cho hàm tối đa 3 tham số trên cả Win64 và SysV:
//   A0 A1 A2     tham số
//   rax r9 r10 r11   tạm (mất qua call)
//   xmm0-5       tạm; Win64 bắt buộc bảo toàn xmm6-15 (dùng FRAME_XMM)
//   zmm16-31 k0-7    tạm trên cả hai ABI
.intel_syntax noprefix

#if defined(_WIN32)
#define A0  rcx
#define A1  rdx
#define A1d edx
#define A2  r8
#define A2d r8d
#define A2w r8w
#define SHADOW 32
#else
#define A0  rdi
#define A1  rsi
#define A1d esi
#define A2  rdx
#define A2d edx
#define A2w dx
#define SHADOW 0
#endif

#if defined(__APPLE__)
#define SYM(x) _##x
#define L(x) L##x
#define RODATA .section __TEXT,__const
#else
#define SYM(x) x
#define L(x) .L##x
#if defined(_WIN32)
#define RODATA .section .rdata,"dr"
#else
#define RODATA .section .rodata
#endif
#endif

// Mở hàm. KFUNC: chỉ thấy bên trong semcore. PFUNC: API public.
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
    .type \name, @function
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

// Đặt ngay sau PFUNC/KFUNC khi hàm không có frame.
.macro NOFRAME
#if defined(_WIN32)
    .seh_endprologue
#endif
.endm

// Frame cố định. size phải chia 16 dư 8 để rsp căn 16 sau prologue.
.macro FRAME size
    .if (\size) % 16 != 8
    .error "FRAME: size phai chia 16 du 8"
    .endif
    sub rsp, \size
#if defined(_WIN32)
    .seh_stackalloc \size
    .seh_endprologue
#else
    .cfi_adjust_cfa_offset \size
#endif
.endm

.macro FRAME_RET size
    add rsp, \size
#if !defined(_WIN32)
    .cfi_adjust_cfa_offset -(\size)
#endif
    ret
.endm

// Lưu xmm6..xmm(6+count-1) trên Win64; không làm gì trên SysV.
.macro FRAME_XMM count
#if defined(_WIN32)
    sub rsp, 16*\count+8
    .seh_stackalloc 16*\count+8
    .irp r, 6,7,8,9,10,11,12,13,14,15
    .if \r < 6+\count
    movaps [rsp+16*(\r-6)], xmm\r
    .seh_savexmm xmm\r, 16*(\r-6)
    .endif
    .endr
    .seh_endprologue
#endif
.endm

.macro FRAME_XMM_RET count
#if defined(_WIN32)
    .irp r, 6,7,8,9,10,11,12,13,14,15
    .if \r < 6+\count
    movaps xmm\r, [rsp+16*(\r-6)]
    .endif
    .endr
    add rsp, 16*\count+8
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

.macro ENDFILE
#if defined(__ELF__)
    .section .note.GNU-stack,"",@progbits
#endif
.endm
