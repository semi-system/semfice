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
| `v0–v5` | `xmm0–5` | `xmm0–5` | `v0–v5` | Mất |
| Dành cho công cụ | `r11` | `r11` | `x16 x17` | — |

Có 12 thanh ghi nguyên vì x86-64 là giới hạn. Kernel arm64 viết tay dùng được toàn bộ thanh ghi volatile của máy.

### 2.2 Ví dụ

```
;; Tìm code unit trong buffer UTF-16; trả index hoặc -1
;; in: a0 = data, a1 = len, a2 = unit
leaf sc_rt_u16_index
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

### 2.3 Ngữ nghĩa cố định

- Lệnh ba toán hạng; không có cờ ẩn, so sánh và nhảy gộp trong `br.<đk>`.
- Địa chỉ: `[base + disp]` hoặc `[base + index*1/2/4/8]`.
- Load ghi rõ kích thước và cách mở rộng: `ld.u16`, `ld.s32`, `ld.64`.
- Atomic luôn ghi thứ tự: `atomic.add.acqrel t0, [a0], 1`.
- `call` nhận đích kết quả: `call t0, sc_mem_alloc, a0`. Nhờ vậy khác biệt `rax`/`x0` không lộ ra.
- `cvt` double → int bão hoà, NaN thành 0; `div` yêu cầu mẫu khác 0, debug có assert.
- `func … saves=s0,s1 locals=32` sinh prologue, epilogue và unwind info.
- Khối `%if arch(...)` chỉ được dùng trong `pal` và file kernel.

### 2.4 Kiểm tra của công cụ

`sasmc` báo lỗi khi: đọc thanh ghi chưa gán, dùng `a*`/`t*` sau `call` mà chưa gán lại, ghi `s*` không khai trong `saves`, hoặc có đường ra không qua `ret`. Bộ test của `sasmc` chạy từng lệnh với giá trị biên trên cả hai kiến trúc và so kết quả.

## 3. Unwind info

| Target | Cơ chế | Directive sinh ra |
|---|---|---|
| Windows x64/arm64 | `.pdata/.xdata` | `.seh_*` |
| Linux | DWARF `.eh_frame` | `.cfi_*` |
| macOS | Compact unwind, DWARF dự phòng | `.cfi_*` |

Mọi hàm không phải leaf phải có unwind info. `tools/check_unwind.py` dùng `llvm-readobj` để kiểm tra trên từng target. Kernel viết tay dùng macro `KPROC/KEND` cho cùng mục đích. Giữ frame pointer trong mọi hàm không phải leaf trên arm64, theo yêu cầu của Apple.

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
module text 1.0

struct sc_text_pos {
    u32 para
    u32 offset      # đơn vị UTF-16
}

# Chèn chuỗi vào đoạn. @borrows str
fn sc_text_insert(doc: sc_text_doc*, pos: sc_text_pos*, str: sc_str*) -> status
    errors: SC_E_INVALID_ARG, SC_E_NOMEM
    since: 1.0
```

`tools/gen_api.py` sinh:

| Đầu ra | Dùng cho |
|---|---|
| `semcore.h` | Test, fuzz, ứng dụng viết bằng ngôn ngữ khác |
| `semcore.sinc`, `semcore.inc.S` | Offset, hằng, slot vtable cho `sasm` và kernel |
| `semcore.def`, `semcore.map`, `semcore.exp` | Export cho Windows, Linux, macOS |
| `abi_asserts.c` | Bắt lệch layout giữa C và asm |
| `api_table.sinc` | Bảng hàm theo thứ tự ổn định |
| `docs/api/*.md` | Tài liệu tham chiếu |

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
