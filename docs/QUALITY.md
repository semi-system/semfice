# Semfice — Chất lượng: kiểm thử, fuzz, hiệu năng, CI, debug

## 1. Kim tự tháp kiểm thử

| Tầng | Công cụ | Phạm vi | Chạy khi |
|---|---|---|---|
| Unit | Harness C (`tests/harness`), link với object asm hoặc thư viện `semcore` | Mọi hàm public | Mỗi commit |
| ABI | `abi_asserts.c` sinh tự động (offset/size struct C ↔ asm) | Mọi struct public, 6 target | Mỗi commit |
| `sasmc` | Chương trình ngẫu nhiên với giá trị biên, so mã máy của từng target với trình thông dịch tham chiếu | Trình dịch | Mỗi commit |
| Kernel | Bản viết tay so với bản `sasm`, mọi mức ISA, mọi độ dài 0–256 và độ lệch căn | Kernel SIMD | Mỗi commit |
| So chéo target | So kết quả công thức, vị trí ngắt dòng, ảnh render giữa 6 target | `formula`, `text`, `gfx` | Nightly |
| Property/model-based | C: mô hình tham chiếu đơn giản (vd. chuỗi C thuần cho piece table) + chuỗi thao tác ngẫu nhiên, so sánh trạng thái | `rt/cont`, `text`, `model/undo`, calc storage | Mỗi commit (10⁴ bước), nightly (10⁷) |
| Golden | File mẫu trong `tests/golden/` → output so với kết quả lưu | Parser, numfmt, formula, layout (dump dòng) | Mỗi commit |
| Oracle LibreOffice | `tools/lo_oracle.py` chạy `soffice --headless --convert-to` / macro Basic để xuất giá trị | ODF round-trip, công thức, numfmt | Nightly |
| Chuẩn bên ngoài | Unicode test files, W3C XML conformance, zlib test vectors | `i18n`, `io` | Mỗi commit |
| Fuzz | libFuzzer (clang `-fsanitize=fuzzer`) link với object asm | inflate, zip, xml, numfmt parse, formula parse, odf import, csv | Nightly + 10 phút/PR |
| UI smoke | Script điều khiển qua API accessibility của từng OS: mở app, gõ, lưu, so file | App | Nightly |
| Benchmark | `tests/bench/` + so ngưỡng | Hàm nóng | Nightly, cảnh báo nếu chậm > 10% |

Lưu ý: sanitizer (ASan) **không** instrument được code asm — vì vậy debug allocator của core (guard page, canary, poison) là lớp bảo vệ chính khi fuzz.

## 2. Ví dụ harness

```c
#include "semcore.h"
#include "harness.h"

TEST(rt_str, concat_basic) {
    sc_str *a = sc_str_from_utf8("Xin ", 4);
    sc_str *b = sc_str_from_utf8("chào", 5);
    sc_str *c = NULL;
    ASSERT_EQ(sc_str_concat(a, b, &c), SC_OK);
    ASSERT_STR_UTF8(c, "Xin chào");
    sc_str_release(a); sc_str_release(b); sc_str_release(c);
}
```

Harness kiểm tra sau mỗi test: không leak (debug allocator) và thanh ghi phải bảo toàn không đổi. Việc sau dùng thunk `call_checked`, có bản riêng cho từng ABI ở ABI.md §1.

## 3. Bộ dữ liệu kiểm thử

- `tests/golden/odf/`: ≥ 100 ODT + 100 ODS tạo bằng LibreOffice, phủ tính năng v1 (sinh bằng macro LO để tái tạo được).
- `tests/golden/formula/`: CSV `công thức, kết quả LO` sinh tự động (≥ 2000 dòng).
- `tests/golden/numfmt/`: `format code, giá trị, locale, kết quả LO`.
- Corpus fuzz khởi tạo từ golden + file ODF công khai (tự kiểm giấy phép).

## 4. Hiệu năng — ngân sách mục tiêu v1

| Kịch bản | Mục tiêu |
|---|---|
| Khởi động lạnh tới cửa sổ trống | < 150 ms |
| Mở ODT 100 trang | < 300 ms tới trang đầu hiển thị |
| Gõ phím → caret cập nhật | < 16 ms (p99) |
| Cuộn tài liệu 10⁴ dòng | 60 fps |
| Mở ODS 10⁶ ô | < 1.5 s |
| Tính lại 10⁵ công thức | < 1 s (1 luồng), song song khi có thể |
| Bộ nhớ app trống | < 30 MB |

Đo trên máy thật cố định, mỗi hãng CPU (Intel, AMD, Apple, ARM khác) ít nhất một máy; runner CI dùng chung quá nhiễu để đặt ngưỡng. Báo cả trung vị và p99. Công cụ: ETW/WPA và VTune/uProf (Windows), `perf` (Linux), Instruments (macOS). Các con số trên là mục tiêu ban đầu, cần chốt lại khi có cấu hình máy chuẩn ở M1.

## 5. CI (GitHub Actions)

| Target | Runner | Test |
|---|---|---|
| `linux-x64` | `ubuntu-latest` | Có, bắt buộc chạy tới mức AVX2 |
| `win-x64` | `windows-latest` | Có, bắt buộc chạy tới mức AVX2 |
| `macos-x64` | `macos-15-intel` | Có |
| `linux-arm64` | `ubuntu-24.04-arm` | Có |
| `win-arm64` | `windows-11-arm` | Có |
| `macos-arm64` | — | Chỉ assemble |

Bảng dưới là đích đến; hiện mới có `test` và `assemble`.

| Job | Nội dung |
|---|---|
| `build` | `build.sh` cho mọi target × Debug, Release |
| `gen-check` | chạy lại `gen_api.py`, `gen_unicode.py`… → `git diff --exit-code` (file sinh phải được commit đồng bộ) |
| `lint` | `check_deps.py`, `check_unwind.py` |
| `test` | unit + ABI + golden (Debug với debug allocator) |
| `abi-check` | so với tag release gần nhất |
| `fuzz-short` | mỗi target 10 phút |
| `nightly` | oracle LO, property test dài, benchmark, fuzz 1 giờ |

## 6. Debug

- Bản debug (chưa làm): sinh thông tin dòng trỏ về file `.sasm` (CodeView/PDB trên Windows, DWARF trên Linux/macOS), step được trong WinDbg, GDB và LLDB.
- `SC_TRACE=module1,module2`: log trace theo module.
- `sc_debug_dump_*`: dump cấu trúc (piece table, cây B+, đồ thị phụ thuộc) ra text/DOT.
- Dump khi crash: minidump trên Windows, core dump trên Linux, crash report trên macOS; lưu file symbol của mỗi bản phát hành.
- `debug_types.c` biên dịch kèm để file debug có định nghĩa struct, nhờ đó debugger xem được `sc_str` và các kiểu khác.

## 7. Definition of Done cho một hàm/feature core

- [ ] Khai báo trong `api/*.api` (kèm ownership, lỗi, `since`)
- [ ] Hiện thực bằng `sasm`, có tiêu đề hàm, không vi phạm `check_deps`; test qua trên cả 6 target
- [ ] Unit test C: ca thường, biên, lỗi; không leak; giữ non-volatile
- [ ] Fuzz target nếu xử lý dữ liệu ngoài
- [ ] Benchmark nếu nằm trên đường nóng; kernel viết tay đạt PERFORMANCE.md §1 và §9
- [ ] Tài liệu sinh ra đọc được; ghi nguồn LibreOffice nếu dịch từ đó
- [ ] Review bởi 1 người (2 người nếu đổi ABI)
