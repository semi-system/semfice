# Semfice — Đa nền tảng & hiệu năng

## 1. Ma trận target

Tất cả 6 target được assemble từ M0; CI chạy test trên 5 target, trừ `macos-arm64` (QUALITY.md §5). Thứ tự dưới đây chỉ là thứ tự hoàn thiện UI và phát hành.

| Target | ABI | Định dạng | Đợt | Baseline CPU |
|---|---|---|---|---|
| `win-x64` | Microsoft x64 | PE/COFF | 1 | x86-64-v2 |
| `linux-x64` | System V | ELF | 1 | x86-64-v2 |
| `macos-arm64` | AAPCS64, biến thể Apple | Mach-O | 1 | Apple M1 |
| `linux-arm64` | AAPCS64 | ELF | 2 | ARMv8.0 + NEON |
| `win-arm64` | AAPCS64, biến thể Windows | PE/COFF | 2 | ARMv8.0 + NEON |
| `macos-x64` | System V | Mach-O | 3 | x86-64-v2 |

"amd" ở đây là AMD64/x86-64, gồm cả CPU Intel và AMD. `macos-x64` xếp cuối vì macOS 26 là bản cuối hỗ trợ máy Intel.

## 2. Asm cho hai kiến trúc

Core là 100% asm, chia hai tầng (PERFORMANCE.md §2):

- **Tầng H, viết tay từng ISA**: `*_v2.S`, `*_v3.S`, `*_v4.S` cho x86-64; `*_neon.S`, `*_v82.S`, `*_sve2.S` cho ARM64. Dùng toàn bộ thanh ghi và lệnh riêng của CPU.
- **Tầng L, asm khả chuyển**: `*.sasm`, viết một lần, `sasmc` dịch ra `.S` cho cả 6 target (ABI.md §2).

Không viết tay hai lần toàn bộ vì phần logic không nằm trên đường nóng, mà hai bản rời nhau dễ lệch hành vi. Tiền lệ: WebKit dùng `offlineasm` cho interpreter đa kiến trúc; dav1d và FFmpeg viết kernel tay cho từng ISA.

## 3. Khác biệt phần cứng phải xử lý

| Vấn đề | x86-64 | AArch64 | Quy tắc |
|---|---|---|---|
| Thứ tự bộ nhớ | TSO, khá chặt | Yếu | Mọi atomic ghi rõ `relaxed/acquire/release/acqrel/seqcst`; test đa luồng bắt buộc trên arm64 |
| Giảm refcount | `lock xadd` | LSE `ldaddal` hoặc LL/SC | `release` khi giảm, `acquire` trước khi huỷ |
| Kích thước trang | 4 KB | 4, 16 hoặc 64 KB | Hỏi OS lúc chạy, không hard-code 4096 |
| Cache line | 64 B | 64 hoặc 128 B | Căn 128 B cho dữ liệu tránh false sharing |
| Chia nguyên cho 0 | Gây trap | Trả về 0 | Kiểm tra trước khi chia |
| Double → int khi tràn | Giá trị "indefinite" | Bão hoà | `f2i` của `sasm` định nghĩa là bão hoà |
| FMA | Tuỳ CPU | Luôn có | Không tự gộp; chỉ dùng khi ghi rõ |
| CAS 128-bit | `cmpxchg16b` | `casp` hoặc LL/SC | Tránh; dùng index 32-bit + tag 32-bit trong CAS 64-bit |

**Kết quả phải giống nhau trên mọi target.** Quy tắc cụ thể ở PERFORMANCE.md §8.

## 4. Lớp hệ điều hành

| Chức năng | Windows | Linux | macOS |
|---|---|---|---|
| Gọi hệ thống | Win32 DLL | libc (glibc trước) | `libSystem` |
| Bộ nhớ trang | `VirtualAlloc` | `mmap` | `mmap` |
| Chờ/đánh thức | `WaitOnAddress` | `futex` | `os_unfair_lock`, pthread cond |
| Cửa sổ | Win32 | Wayland, X11 dự phòng | AppKit qua `objc_msgSend` |
| Đưa ảnh lên màn hình | DXGI swapchain | `wl_shm`, sau đó dmabuf; XShm | `IOSurface` + `CALayer` |
| IME | IMM32, sau đó TSF | `text-input-v3`, IBus/Fcitx5 | `NSTextInputClient` |
| Tìm font | DirectWrite | fontconfig | CoreText |
| Hộp thoại file | `IFileDialog` | XDG Desktop Portal | `NSOpenPanel` |
| Accessibility | UI Automation | AT-SPI2 | `NSAccessibility` |
| In | Print Spooler/XPS | CUPS (gửi PDF) | `NSPrintOperation` |
| Cấu hình | `%APPDATA%\Semfice` | `$XDG_CONFIG_HOME/semfice` | `~/Library/Application Support/Semfice` |
| Ngôn ngữ giao diện | `GetUserPreferredUILanguages` | `LANGUAGE`, `LC_MESSAGES` | `NSLocale` |
| Đóng gói | MSI, có ký | Flatpak, AppImage | `.app`/DMG, ký và notarize |

- Không gọi syscall trực tiếp trên Windows và macOS vì số hiệu syscall không ổn định.
- **HarfBuzz + FreeType trên cả ba OS.** Nếu dùng engine riêng của từng OS, độ rộng chữ lệch nhau và cùng một tài liệu sẽ phân trang khác nhau. Đây là hai thư viện C bên thứ ba duy nhất trong core, nằm sau interface `sc_IFontEngine`. LibreOffice cũng dùng HarfBuzz trên mọi nền tảng.
- Cùng layout vẫn cần cùng font: đóng gói sẵn bộ font mặc định và báo khi font bị thay thế.

## 5. Hiệu năng

Xem [PERFORMANCE.md](PERFORMANCE.md).

## 6. Build và phát hành

- Toolchain: **clang** làm assembler (cú pháp GAS), GNU ld hoặc `lld` để link, chạy trong WSL; macOS dùng linker của Apple. Chi tiết ở WORKPLAN.md.
- Lệnh build: `./build.sh linux-arm64`.
- Cross-compile được Linux và Windows từ một máy khi có sysroot/SDK. Bản macOS build trên máy Mac để ký.
- Tên thư viện: `semcore.dll`, `libsemcore.so.1`, `libsemcore.1.dylib`.
- macOS có thể ghép hai kiến trúc thành universal binary bằng `lipo`.
- Bật CFI phần cứng khi OS hỗ trợ: CET/IBT (`endbr64`), BTI/PAC trên ARM. `sasm` sẽ tự chèn landing pad (chưa làm).
