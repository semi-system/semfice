# Semfice — ABI & chuẩn viết assembly

`sasm` dùng cho tầng L; phần nóng viết tay bằng `.S` theo từng ISA. Cách chia tầng ở [PERFORMANCE.md](PERFORMANCE.md) §2.

## 1. Quy ước gọi hàm

Hàm public theo **ABI C chuẩn của từng target**, nên C, Rust, Swift… gọi được trực tiếp.

| Mục | Microsoft x64 | System V x64 | AAPCS64 |
|---|---|---|---|
| Tham số nguyên | `rcx rdx r8 r9` | `rdi rsi rdx rcx r8 r9` | `x0–x7` |
| Tham số float | `xmm0–3` (theo vị trí) | `xmm0–7` | `v0–v7` |
| Trả về | `rax` / `xmm0` | `rax` / `xmm0` | `x0` / `v0` |
| Phải bảo toàn | `rbx rbp rdi rsi r12–r15 xmm6–15` | `rbx rbp r12–r15` | `x19–x28 x29`, nửa thấp `v8–v15` |
| Shadow space | 32 byte | Không | Không |
| Red zone | Không | 128 byte | Không dùng |
| Căn stack | 16 byte tại `call` | 16 byte tại `call` | `sp` luôn căn 16 |

Lưu ý riêng: không dùng `x18` (Windows và macOS giữ cho hệ thống). Apple xếp tham số trên stack và variadic khác AAPCS64 chuẩn.

Để API giống nhau trên cả bốn biến thể:

- Tối đa **4 tham số**; nhiều hơn thì dùng struct `*_params` có `cb_size`.
- Không truyền hoặc trả struct theo giá trị, không variadic.
- Chỉ dùng kiểu có kích thước cố định; không dùng `long` hay `wchar_t`.
- `sasm` không dùng red zone.

## 2. `sasm` — assembly khả chuyển

Mỗi lệnh dịch ra một số ít lệnh máy cố định. Không có cấp phát thanh ghi tự động hay tối ưu ngầm: lập trình viên vẫn tự quản lý thanh ghi và bộ nhớ.

### 2.1 Thanh ghi ảo

| Ảo | Win x64 | SysV x64 | AArch64 | Qua `call` |
|---|---|---|---|---|
| `a0–a3` | `rcx rdx r8 r9` | `rdi rsi rdx rcx` | `x0–x3` | Mất |
| `t0 t1` | `rax r10` | `rax r10` | `x9 x10` | Mất |
| `s0–s5` | `rbx rbp r12–r15` | `rbx rbp r12–r15` | `x19–x24` | Giữ |
| `v0–v4` | `xmm0–4` | `xmm0–4` | `v0–v4` | Mất |
| Dành cho công cụ | `r11 xmm5` | `r11 xmm5` | `x11–x17`, `v16` trở lên | — |

Có 12 thanh ghi nguyên vì x86-64 là giới hạn. Kernel arm64 viết tay dùng được toàn bộ thanh ghi volatile của máy.

### 2.2 Ví dụ

```
;; Tìm code unit trong buffer UTF-16; trả index hoặc -1
;; in: a0 = data, a1 = len, a2 = unit
pub leaf sc_rt_u16_index args=3
    mov     t0, 0
.loop:
    br.geu  t0, a1, .none
    ld.u16  t1, [a0 + t0*2]
    br.eq   t1, a2, .found
    add     t0, t0, 1
    jmp     .loop
.none:
    ret     -1
.found:
    ret     t0
end
```

### 2.3 Khai báo

| Cú pháp | Ý nghĩa |
|---|---|
| `[pub] leaf tên args=N … end` | Hàm không gọi hàm khác, không có frame |
| `[pub] func tên args=N saves=s0,s1 … end` | Có frame và unwind info; tự lưu, tự trả các `s*` đã khai |
| `local tên, cỡ` | Biến trên stack, căn 16 byte, viết ở đầu `func`; tổng tối đa 3072 byte |
| `const TÊN = biểu_thức` | Hằng lúc dịch: `+ - * // << >> & \| ^ ~`, ngoặc và ký tự `'x'` |
| `include "file"` | Chỉ nhận file chứa `const` và `extern` |
| `extern tên [args=N]` | Symbol định nghĩa ở file khác; có `args` thì số tham số khi gọi được kiểm tra |
| `[pub] rodata tên … end`, `data` | Dữ liệu gồm `u8 u16 u32 u64 f64 ptr`, xếp liền nhau, không tự chèn padding |
| `[pub] bss tên, cỡ` | Vùng nhớ ban đầu bằng 0 |
| `[pub] str_literal tên, "chữ"` | `sc_str` tĩnh (UTF-16) |
| `%if arch(x64)`, `%if os(win)`, `%else`, `%endif` | Chỉ dùng được trong `core/pal` |

`args=N` là số tham số nguyên (0–4) có sẵn trong `a0…` khi vào hàm. Không có `pub` thì symbol chỉ thấy trong file.

### 2.4 Lệnh

Hậu tố `.32` làm phép tính 32 bit và xoá nửa cao của đích. Toán hạng cuối của lệnh số nguyên có thể là hằng.

| Nhóm | Lệnh |
|---|---|
| Số nguyên | `mov add sub and or xor mul shl shr sar ror neg not clz ctz popcnt bswap`, `sext.N zext.N` (8, 16, 32), `div.u div.s rem.u rem.s`, `mulhi.u mulhi.s` |
| Bộ nhớ | `ld.{u8,u16,u32,s8,s16,s32,64}`, `st.{8,16,32,64}`, `lea` |
| Điều khiển | `br.CC a, b, .nhãn`, `jmp`, `set.CC d, a, b`, `sel.CC d, a, b, x, y` (đúng thì `x`, sai thì `y`) |
| Gọi hàm | `call đích, hàm, …`, `callf đích_v, hàm, …`, `tail hàm, …`, `ret [x]`, `fret v` |
| Atomic | `atomic.{add,xchg,cas,ld,st}.{32,64}.{relaxed,acquire,release,acqrel,seqcst}`, `fence` |
| Số thực (double) | `fld fst fmov fadd fsub fmul fdiv fsqrt fbr.CC i2f f2i fbits bitsf` |

`CC` là `eq ne ltu leu gtu geu lt le gt ge`; `fbr` dùng `eq ne lt le gt ge un ord`.

### 2.5 Ngữ nghĩa cố định

- Lệnh ba toán hạng; không có cờ ẩn, so sánh gộp luôn trong `br`, `set`, `sel`.
- Địa chỉ: `[base + index*1/2/4/8 + disp]`; `base` là thanh ghi hoặc biến `local`.
- `clz`, `ctz` của 0 bằng độ rộng phép tính. Số bit dịch trong thanh ghi lấy theo modulo độ rộng.
- `div`, `rem` có dấu làm tròn về 0; `INT_MIN / -1` bằng `INT_MIN`, dư 0. Chia cho 0 **không xác định**, người gọi phải tự chặn.
- `f2i` bão hoà, NaN thành 0. So sánh số thực với NaN đều sai, trừ `ne` và `un`.
- Đích của `call` là thanh ghi hoặc `_` (bỏ kết quả); hàm được gọi là tên, thanh ghi hoặc `[địa chỉ]` (vtable). Nhờ vậy khác biệt `rax`/`x0` không lộ ra.
- `call` chỉ truyền tham số nguyên. Hàm nhận tham số thực thì truyền con trỏ; `callf` nhận kết quả thực.
- `atomic.add/xchg/cas` trả giá trị cũ.

### 2.6 Kiểm tra của công cụ

`sasmc` báo lỗi kèm số dòng khi: đọc thanh ghi chưa gán, dùng `a*`/`t*`/`v*` sau `call` mà chưa gán lại, ghi `s*` không khai trong `saves`, `leaf` gọi hàm, có đường ra không qua `ret`, gọi hàm sai số tham số, hoặc truy cập ngoài biến `local` với offset hằng.

Cách test: `tests/sasm/gen.py` sinh chương trình ngẫu nhiên, `interp.py` (trình thông dịch độc lập) tính kết quả đúng, rồi mã máy của từng target phải cho cùng kết quả. `mutate.py` làm hỏng `sasmc` từng chỗ để kiểm tra bộ test có phát hiện không.

Vòng lặp trong cùng được căn 32 byte, trừ Windows ARM64 vì clang không cho căn giữa hàm có unwind info.

Chưa có: tự chèn landing pad (`endbr64`, `bti c`), thông tin dòng cho debugger.

## 3. Unwind info

| Target | Cơ chế | Directive sinh ra |
|---|---|---|
| Windows x64/arm64 | `.pdata/.xdata` | `.seh_*` |
| Linux | DWARF `.eh_frame` | `.cfi_*` |
| macOS | Compact unwind, DWARF dự phòng | `.cfi_*` |

Mọi hàm không phải leaf phải có unwind info. `tests/unit/test_unwind.c` kiểm tra bằng cách chạy thật: hàm asm gọi callback C và callback đi ngược stack (mọi target); trên Linux và Windows x64 còn chạy từng lệnh máy và đi stack ở mỗi lệnh, kể cả giữa prologue và epilogue. Kernel viết tay dùng macro `KFUNC/FRAME/ENDFUNC` cho cùng mục đích. Giữ frame pointer trong mọi hàm không phải leaf trên arm64, theo yêu cầu của Apple.

## 4. Đặt tên

| Loại | Mẫu | Ví dụ |
|---|---|---|
| Hàm public | `sc_<module>_<object>_<verb>` | `sc_io_zip_open` |
| Hàm nội bộ | `_<module>_<tên>`, visibility hidden | `_rt_hash_grow` |
| Kernel | `_<module>_<tên>_<mức>` | `_rt_u16_index_v3`, `_rt_u16_index_neon` |
| Struct | `sc_<module>_<name>` | `sc_gfx_rect` |
| Hằng | `SC_<MODULE>_<NAME>` | `SC_IO_SEEK_END` |
| Interface | `sc_I<Name>`, `SC_IID_<NAME>` | `sc_IDocument` |
| Lỗi | `SC_E_<NAME>` | `SC_E_NOMEM` |

Dấu `_` đầu symbol của Mach-O do công cụ tự thêm.

## 5. Đặc tả API & sinh mã

Nguồn sự thật duy nhất là `api/*.api`:

```
module text

opaque sc_text_doc

struct sc_text_pos {
    u32 para
    u32 offset      # đơn vị UTF-16
}

# Chèn chuỗi vào đoạn. @borrows str
fn sc_text_insert(doc: sc_text_doc*, pos: const sc_text_pos*, str: sc_str*) -> status
    errors: SC_E_INVALID_ARG, SC_E_NOMEM
    since: 1.0
```

Ngoài `fn`, `struct`, `opaque` còn có `enum tên { … }`, `interface sc_IX : sc_IObject { fn … }` và mảng trong struct (`u8 tag[4]`). Kiểu gốc: `u8–u64 i8–i64 f32 f64 status`. `version` khai một lần, trong `api/core.api`. File mẫu dùng mọi tính năng: `tests/api/sample.api`.

`tools/gen_api.py` chạy đầu mỗi lần build và ghi vào `build/<target>/gen`. File sinh ra không commit nên không thể lệch với đặc tả.

| Đầu ra | Dùng cho |
|---|---|
| `semcore.h` | Test, fuzz, ứng dụng viết bằng ngôn ngữ khác; kèm chú thích từ đặc tả |
| `semcore.sinc`, `semcore.inc.S` | Hằng cho `sasm` và kernel: enum, offset `sc_text_pos__offset`, cỡ `sc_text_pos__sizeof`, slot `sc_IObject__release`, `SC_IID_*` |
| `semcore.def`, `semcore.map`, `semcore.exp` | Export cho Windows, Linux, macOS |
| `abi_asserts.c` | Bắt lệch layout giữa C và asm |
| `api_table.sasm` | Bảng hàm, xếp theo `since` nên hàm mới luôn ở cuối |

Công cụ báo lỗi kèm số dòng khi: struct thiếu padding tường minh, hàm quá 4 tham số (phương thức: 3, chưa kể self), truyền struct hoặc số thực theo giá trị, thiếu `since`, hoặc dùng kiểu hay mã lỗi chưa khai. `semcore.sinc` còn ghi số tham số của từng hàm, nhờ đó `sasmc` bắt được lời gọi sai số tham số.

Struct có layout giống nhau trên cả 6 target: con trỏ 8 byte, little-endian, padding khai tường minh.

## 6. Version & tương thích

- `sc_core_open(u32 major, u32 minor, const sc_api** out)` trả bảng hàm tương thích hoặc lỗi.
- Trong cùng MAJOR: bảng hàm chỉ nối thêm ở cuối; vtable đã phát hành **không đổi**, thêm phương thức thì tạo interface mới (`sc_IView2`) vì ứng dụng cũng có thể hiện thực interface; struct public chỉ thêm trường ở cuối và đọc theo `cb_size`; giá trị enum không đổi.
- Struct không có `cb_size` (ví dụ `sc_text_pos`) coi như đóng băng.
- CI so export, bảng hàm và layout với bản release gần nhất; đổi hoặc xoá thì fail nếu chưa tăng MAJOR.

## 7. Chuẩn viết asm

1. Offset struct luôn dùng tên; không số magic.
2. Tiêu đề mỗi hàm ghi `in`, `out`, lỗi, quyền sở hữu và nguồn tham chiếu.
3. Kernel viết tay phải có bản `sasm` tham chiếu và test so sánh trên cả hai kiến trúc.
4. Không đọc quá cuối buffer, trừ khi có chứng minh không vượt trang và được ghi chú; debug allocator sẽ bắt lỗi này.
5. Kernel đã ghi `ymm0–15` hoặc `zmm0–15` gọi `vzeroupper` trước khi trả về. Kernel AVX-512 ưu tiên `zmm16–31`: không phải lưu trên Win64 và không cần `vzeroupper`.
6. Mã vị trí độc lập (PIC) trên mọi target; không có section vừa ghi vừa thực thi.
7. Không thay đổi `sp` giữa thân hàm; dùng slot local.
8. Không dịch hay chép code LibreOffice (PLAN.md §8). Mục `ref` ở tiêu đề hàm ghi bài báo, chuẩn hoặc tài liệu đã dựa vào.
