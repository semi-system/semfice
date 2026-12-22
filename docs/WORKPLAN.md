# Semfice — Chia việc M0 và M1

Chỉ hai milestone đầu được chia tới từng gói việc. Các milestone sau được chia ở tuần cuối của milestone liền trước, khi đã có số đo thật.

Ước lượng tính bằng người-tháng (pm) và là số thô. "Xong" nghĩa là đạt tiêu chí của gói cộng với Definition of Done (QUALITY.md §7).

## M0 — Nền móng (6 pm)

| Gói | Việc | File chính | Cần trước | pm | Xong khi |
|---|---|---|---|---|---|
| W0.1 ✅ | Khung repo, `build.sh` | `build.sh` | — | 0.3 | Một lệnh build và test được trên cả 3 OS và WSL |
| W0.2 ✅ | Macro kernel cho 4 biến thể ABI | `include/asm/kernel_x64.inc.S`, `kernel_a64.inc.S` | W0.1 | 0.3 | Hàm mẫu có frame và unwind assemble được cho cả 6 target |
| W0.3 ✅ | Harness test và benchmark | `tests/harness/`, `tests/bench/` | W0.1 | 0.5 | Bắt được ba lỗi cố ý: làm hỏng thanh ghi phải bảo toàn, đọc quá buffer 1 byte, lệch stack |
| W0.4 ✅ | Nhận diện CPU, dispatch, kernel K01 và K02 | `core/rt/rt_cpu_x64.S`, `rt_u16_index_*.S`, `core/formula/fx_sum_*.S` | W0.2, W0.3 | 0.6 | Đạt PERFORMANCE.md §1 trên x64 ở cả ba mức; NEON khớp bit với x64 qua QEMU |
| W0.5 ✅ | `sasmc`: parser, kiểm tra thanh ghi, thông báo lỗi | `tools/sasmc/` | W0.1 | 1.0 | Báo đúng dòng cho mọi lỗi ở ABI.md §2.6 |
| W0.6 ✅ | `sasmc`: sinh code x64 cho Win64 và SysV | `tools/sasmc/x64.py` | W0.2, W0.5 | 0.8 | Bộ test lệnh qua trên Windows và Linux |
| W0.7 ✅ | `sasmc`: sinh code ARM64 cho Windows, Linux, macOS | `tools/sasmc/a64.py` | W0.2, W0.5 | 0.8 | Bộ test lệnh qua dưới QEMU; ba biến thể assemble được |
| W0.8 ✅ | Test từng lệnh với giá trị biên, so chéo kiến trúc | `tests/sasm/` | W0.6, W0.7 | 0.5 | Kết quả x64 và ARM64 giống nhau trên toàn bộ ma trận |
| W0.9 ✅ | `gen_api.py` và spec đầu tiên | `tools/gen_api.py`, `api/core.api` | W0.1 | 0.5 | Sinh đủ đầu ra ở ABI.md §5; `abi_asserts.c` qua |
| W0.10 ✅ | Thư viện `semcore` đầu tiên: `sc_core_open`, export, unwind | `core/core_init.sasm` | W0.4, W0.6, W0.7, W0.9 | 0.4 | Test nạp thư viện động và gọi qua bảng hàm; debugger đi được stack qua hàm asm |
| W0.11 ✅ | CI | `.github/workflows/` | W0.10 | 0.2 | Năm target chạy test thật, `macos-arm64` assemble được. Có test nạp thư viện động |
| W0.12 ✅ | Cổng quyết định `sasm` | `docs/reports/m0-gate.md` | W0.8, W0.10 | 0.1 | Có số đo và kết luận, theo mục dưới |

✅ xong · 🔶 xong một phần. Số đo kernel ở [reports/m0-kernels.md](reports/m0-kernels.md); còn thiếu Apple Silicon.

**Thứ tự làm**: W0.1 → W0.2 + W0.3 → W0.4 → W0.5 → W0.6 + W0.7 → W0.8 + W0.9 → W0.10 → W0.11 + W0.12. W0.4 đi trước trình dịch để sớm chứng minh hướng hiệu năng bằng số đo thật.

**Cổng quyết định `sasm`**: viết hashmap, tìm chuỗi con và lexer công thức bằng `sasm`, rồi viết tay cho x64 và ARM64.
- `sasm` chậm hơn bản viết tay ≤ 1.25 lần: giữ nguyên cho tầng L.
- 1.25–1.6 lần: cải tiến `sasm` (thêm thanh ghi trên ARM64, lệnh gộp) rồi đo lại.
- Trên 1.6 lần: thu hẹp tầng L về UI và filter, viết tay phần còn lại và tính lại ước lượng.

Cả ba nhánh đều giữ core là asm.

**Kết quả**: nhánh thứ nhất, giữ `sasm`. Tỉ lệ cao nhất là 1.23, số đo ở [reports/m0-gate.md](reports/m0-gate.md).

## M1 — `pal` + `rt` (8 pm)

| Gói | Việc | Cần trước | pm | Xong khi |
|---|---|---|---|---|
| W1.1 | `pal`: bộ nhớ trang, CPU, topology | M0 | 0.5 | Đúng với trang 4, 16 và 64 KB; nhận ra nhân P/E |
| W1.2 | `pal`: file, đường dẫn, thư mục, ghi an toàn | W1.1 | 1.0 | Kill tiến trình giữa lúc ghi 1000 lần, file luôn là bản cũ hoặc bản mới nguyên vẹn |
| W1.3 | `pal`: thread, mutex, cond, TLS, thời gian | W1.1 | 0.8 | Stress 10⁶ vòng trên x64 và ARM64 thật |
| W1.4 | Allocator, pool, arena, debug allocator | W1.1, W1.3 | 1.2 | Bắt được tràn, dùng sau khi free, free hai lần và leak; alloc+free nhỏ ≤ 20 ns ở trung vị |
| W1.5 | `sc_str`, `sc_strbuf`, kernel K03, K05 | W1.4 | 1.2 | Khớp mô hình tham chiếu qua 10⁷ thao tác ngẫu nhiên |
| W1.6 | UTF-8 ↔ UTF-16 (K04) | W1.5 | 0.6 | Thử toàn bộ code point và mọi chuỗi UTF-8 sai dài ≤ 4 byte |
| W1.7 | vector, hashmap (K06), B+tree, `bigarr`, sort | W1.4 | 0.9 | Khớp mô hình tham chiếu; `bigarr` 10⁶ phần tử chèn giữa < 1 µs ở trung vị |
| W1.8 | Số ↔ chuỗi (K07) | W1.5 | 1.0 | Round-trip khớp bit 10⁷ mẫu; khớp glibc `strtod` trên các ca khó |
| W1.9 | Worker pool work-stealing | W1.3, W1.4 | 0.4 | Kết quả giống nhau với 1–64 luồng; huỷ việc không treo |
| W1.10 | Log, lỗi thread-local, băm, ngẫu nhiên | W1.4 | 0.4 | Có test và không cấp phát trên đường ghi log |

## Môi trường build

Trên máy phát triển, build trong **WSL2 Ubuntu 22.04**; object nằm trong `build/<target>`.

| Công cụ | Phiên bản đã có | Vai trò |
|---|---|---|
| clang | 14.0 | Assembler cho cả 6 target |
| gcc, mingw-w64, aarch64-linux-gnu | 11.4 / 10 / 11.4 | Link và biên dịch test C |
| QEMU user | 6.2, trong `~/.cache/semfice/qemu` | Chạy test ARM64 (chỉ kiểm tra đúng sai) |
| Python | 3, có sẵn trong WSL | `sasmc`, sinh mã |

| Target | Assemble | Link | Chạy test |
|---|---|---|---|
| `win-x64` | WSL | mingw-w64 | Windows trên máy này |
| `linux-x64` | WSL | gcc | WSL |
| `linux-arm64` | WSL | gcc chéo | QEMU; hiệu năng cần máy ARM |
| `win-arm64` | WSL | `lld-link` + import lib sinh từ `.def` | CI (link bằng clang + MSVC) |
| `macos-arm64`, `macos-x64` | WSL | Cần Xcode trên máy Mac | CI cho `macos-x64`; `macos-arm64` chưa có |

Máy phát triển là CPU Intel Tiger Lake có AVX-512, nên đo được cả ba mức x64. Kết quả AMD Zen cần một máy AMD riêng vì hai hãng có độ trễ và cổng thực thi khác nhau.
