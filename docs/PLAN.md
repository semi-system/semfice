# Semfice — Kế hoạch tổng thể

> Bộ office viết bằng assembly cho **x86-64 và ARM64**, chạy trên **Windows, Linux và macOS**, lấy kiến trúc [LibreOffice/core](https://github.com/LibreOffice/core) làm bản đồ tham chiếu.
> Trọng tâm: một **core dùng chung** (`semcore`) hiệu năng cao, đủ ổn định để mọi ứng dụng office sau này (Writer, Calc, Impress, …) xây lên trên.

Bộ tài liệu:

| File | Nội dung |
|---|---|
| [PLAN.md](PLAN.md) | Mục tiêu, quyết định chính, lộ trình, nhân lực, rủi ro, giấy phép |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Phân tầng, quy tắc phụ thuộc, cấu trúc repo, mô hình đối tượng, bộ nhớ, luồng, lỗi |
| [PERFORMANCE.md](PERFORMANCE.md) | Định nghĩa và cách đạt hiệu năng tối đa: hai tầng asm, mức ISA, danh mục kernel, số học |
| [PLATFORMS.md](PLATFORMS.md) | 6 target, asm cho hai kiến trúc, lớp OS, build và phát hành |
| [ABI.md](ABI.md) | Quy ước gọi hàm, ngôn ngữ `sasm`, unwind info, đặt tên, đặc tả API & sinh mã, version, chuẩn viết asm |
| [MODULES.md](MODULES.md) | Đặc tả từng module core: trách nhiệm, API, cấu trúc dữ liệu, file LibreOffice tham chiếu, tiêu chí nghiệm thu |
| [QUALITY.md](QUALITY.md) | Kiểm thử, fuzz, đo hiệu năng, CI, debug, Definition of Done |
| [WORKPLAN.md](WORKPLAN.md) | Gói việc cụ thể của M0 và M1, môi trường build |

---

## 1. Mục tiêu

1. **Core dùng chung, ABI ổn định**: thư viện `semcore` cung cấp runtime, I/O, Unicode/i18n, mô hình tài liệu, engine văn bản, engine công thức, đồ hoạ, UI, framework tài liệu, bộ lọc ODF. Ứng dụng (`semwriter`, `semcalc`, …) chỉ chứa logic riêng của mình.
2. **Tương thích ODF**: đọc/ghi được ODT/ODS (và FODT/FODS) mà LibreOffice mở đúng — LibreOffice là "oracle" để kiểm thử.
3. **Hiệu năng tới giới hạn phần cứng**: phần nóng viết tay riêng cho từng mức CPU và đạt ≥ 80% giới hạn lý thuyết (PERFORMANCE.md §1).
4. **Đa nền tảng từ ngày đầu**: 6 target (Windows/Linux/macOS × x86-64/ARM64) build và test core trong CI từ M0; cùng một file cho cùng kết quả tính và cùng layout khi dùng cùng font.
5. **Kiểm thử được từng hàm**: mọi API public gọi được từ C, nên test/fuzz viết bằng C.

## 2. Không làm (non-goals) — giữ cố định để tránh phình phạm vi

| Thành phần LibreOffice | Lý do bỏ |
|---|---|
| UNO đầy đủ (`cppu`, `cppuhelper`, `bridges`, `stoc`, `udkapi`/`offapi` IDL) | Thay bằng mô hình interface nhẹ kiểu COM-lite (xem ARCHITECTURE §5). Không IPC, không reflection, không bridge ngôn ngữ |
| `basic`, `scripting`, `wizards` | Macro/script để sau v1 |
| `connectivity`, `dbaccess`, `reportdesign` | Base/DB không nằm trong phạm vi |
| `writerfilter`, `oox`, `sw/source/filter/ww8` (DOCX/XLSX/DOC) | Sau v1; v1 chỉ ODF + TXT/CSV |
| `chart2`, `svx` 3D, `slideshow`, `avmedia` | Sau v1 |
| Hệ 32-bit, big-endian, di động, web | Ngoài 6 target đã chọn |
| Tối ưu không có số đo | Mọi kernel phải qua quy trình ở PERFORMANCE.md §9 |
| Mở/lưu file ODF có mật khẩu | Sau v1; v1 báo lỗi rõ ràng |
| Plugin bên thứ ba | ABI chừa sẵn đường, chưa cam kết hỗ trợ ở v1 |
| Cộng tác thời gian thực, đám mây | Ngoài phạm vi |

## 3. Quyết định kỹ thuật chính

| Hạng mục | Quyết định | Ghi chú |
|---|---|---|
| Kiến trúc CPU | Cơ sở **x86-64-v2** và **ARMv8.0 + NEON**; bản riêng cho v3, v4 (AVX-512), ARMv8.2, SVE2 | Chọn lúc chạy, PERFORMANCE.md §3 |
| Ngôn ngữ core | **100% asm**: phần nóng viết tay `.S` cho từng ISA, phần logic viết `sasm` | Đã chốt, không có phương án chuyển sang C |
| Toolchain | clang assembler + GNU ld/lld, build bằng `build.sh`, chạy được trên cả 3 OS và WSL; linker Apple cho macOS | Không dùng NASM (thiếu ARM) và Zig. WORKPLAN.md |
| Công cụ phụ trợ | C (test, fuzz, benchmark), Python 3 trong WSL (`sasmc`, sinh mã) | Không có trong sản phẩm. HarfBuzz và FreeType là ngoại lệ duy nhất, xem §10 |
| Calling convention | ABI C chuẩn của từng target | ABI.md §1 |
| Chuỗi nội bộ | UTF-16, có độ dài + refcount (giống `rtl_uString`) | Khớp LibreOffice, Win32 và NSString; Linux chuyển UTF-8 ở biên `pal` |
| Mô hình lỗi | Trả mã trạng thái i32 (`SC_OK = 0`, lỗi < 0) + out-param | Không dùng exception |
| Mô hình đối tượng | Header `{vtbl, refcnt, type}` + interface ID 64-bit (COM-lite) | ARCHITECTURE §5 |
| Đồ hoạ | Raster CPU theo tile có SIMD, ghép tile bằng GPU; HarfBuzz + FreeType sau cache | PERFORMANCE.md §7 |
| Định dạng file v1 | TXT, CSV, FODT/FODS, ODT/ODS (zip) | Tự viết inflate/deflate + SAX XML |
| Đơn vị nội bộ | Độ dài: **1/100 mm** (giống `MapUnit::Map100thMM` của LO); toạ độ màn hình: pixel thiết bị | Chuyển đổi tập trung ở `gfx` |
| Giấy phép | **Apache-2.0** | §8 |

## 4. Lộ trình (milestones)

Ước lượng thô theo **người-tháng (pm)** cho người đã quen asm và API hệ thống; cần hiệu chỉnh lại sau M1. Mỗi milestone chỉ xong khi đạt toàn bộ tiêu chí thoát **trên các target thuộc phạm vi của nó**: M0–M4 và M7 là cả 6 target; phần có UI là target đợt 1, đợt 2–3 hoàn tất ở M11.

| # | Milestone | Nội dung | Ước lượng | Tiêu chí thoát |
|---|---|---|---|---|
| **M0** | Nền móng | Repo, `build.sh`, dispatch CPU, hai kernel đầu tiên, trình dịch `sasmc` cho 4 biến thể ABI, unwind info, `gen_api.py`, harness test C, CI | 6 | Bộ test lệnh `sasm` cho kết quả giống nhau trên x64 và arm64; test C gọi `sc_core_open` trên cả 6 target; stack walk đúng trong WinDbg/GDB/LLDB; K01, K02 đạt PERFORMANCE.md §1; qua cổng quyết định ở WORKPLAN.md |
| **M1** | `pal` + `rt` | PAL cho 3 OS, bộ nhớ, chuỗi UTF-16, container, số↔chuỗi, assert/log, atomic, thread, worker pool, kernel K03–K07 | 8 | Mọi hàm public có test ca thường, biên và lỗi; round-trip `double→string→double` khớp bit trên 10⁷ mẫu; test đa luồng sạch trên arm64; không leak |
| **M2** | `io` | Stream, CRC32, inflate/deflate, ZIP, SAX XML + writer, base64, URL/đường dẫn, kernel K08–K11 | 6 | Giải nén được toàn bộ file mẫu ODF; fuzz 24h inflate & XML không crash; vượt phần well-formed của W3C XML test suite |
| **M3** | `i18n` + `numfmt` | Bảng Unicode từ UCD, normalization, ngắt dòng/từ/grapheme, bidi, locale vi-VN và en-US, so sánh chuỗi, định dạng số, kernel K12 | 5 | Vượt các file test chuẩn của Unicode; format code khớp LO trên ≥ 500 ca |
| **M4** | `model` kernel | Object/interface, property set, broadcaster/listener, undo manager, style pool, command registry | 3 | Undo/redo 10⁵ bước ngẫu nhiên khớp mô hình tham chiếu viết bằng C |
| **M5** | `gfx` + `ui` | Hình học, rasterizer tile, HarfBuzz/FreeType, backend Win32, Wayland/X11 và AppKit, input, IME, clipboard, widget tối thiểu, bản dịch giao diện, compositor GPU, kernel K13–K15 | 17 | Demo gõ tiếng Việt qua IME đúng trên cả 3 OS; 60 fps khi cuộn 10⁴ dòng; ảnh render khớp nhau giữa các target |
| **M6** | `text` engine | Đoạn, run thuộc tính, cursor/selection, sửa + undo, layout dòng, hit-test, vẽ, bidi, cache shaping, kernel K16 | 7 | Gõ phím < 16 ms (p99) với file 10 MB; vị trí ngắt dòng giống nhau trên mọi target; fuzz thao tác không lệch bất biến |
| **M7** | `formula` engine | Lexer, parser, RPN, interpreter, ~80 hàm, `ICellProvider`, đọc ô theo khối, kernel K17 và K19 | 7 | Khớp LibreOffice ở 15 chữ số có nghĩa trên ≥ 2000 công thức; kết quả giống từng bit giữa 6 target |
| **M8** | `doc` framework + `odf` | Document/View/Controller, filter registry, ODF package, style chung, cấu hình, autosave/recovery | 5 | Round-trip ODT/ODS mẫu, LibreOffice mở không cảnh báo; khôi phục được sau khi kill tiến trình |
| **M9** | **Writer MVP** (`app/writer`) | Phân trang, định dạng, style, danh sách, bảng đơn giản, tìm/thay | 9 | Mở/sửa/lưu 100 ODT mẫu; LO mở lại không mất văn bản & định dạng cơ bản; số trang giống nhau trên 3 OS |
| **M10** | **Calc MVP** (`app/calc`) | Lưu ô dạng cột, lưới UI, chọn vùng, nhập liệu, tính lại song song theo nhóm, nhiều sheet, CSV/ODS, kernel K18 | 11.5 | 10⁶ ô số + 10⁵ công thức tính lại < 1 s; ODS round-trip với LO |
| **M11** | Hoàn thiện v1 | Accessibility và in ấn trên 3 OS, PDF, đóng gói + ký, crash reporter, hoàn tất target đợt 2–3, tinh chỉnh trên Intel, AMD, Apple và ARM khác | 14 | Release candidate cho cả 6 target; không lỗi P0/P1 mở; fuzz 7 ngày sạch |
| **M12+** | Sau v1 | Viết lại shaping và raster font bằng asm; Impress (`app/impress`); DOCX/XLSX; raster bằng GPU; ODF có mật khẩu | — | — |

**Tổng đến v1 (Writer + Calc, 6 target)**: ≈ 98.5 pm, tức ít nhất **33 tháng với 3 người** nếu song song hoá hoàn hảo; nên dự trù 3.5–4 năm. Mục tiêu tối đa phần cứng chiếm khoảng 14.5 pm trong số này.

Có bản dùng được sớm hơn: trình soạn thảo TXT sau M6, Writer mở được ODT sau M9.

### Phụ thuộc & song song hoá

| Milestone | Cần xong trước |
|---|---|
| M1 | M0 |
| M2, M3, M4 | M1 (ba nhánh song song) |
| M5 | M1; phần PNG cần M2 |
| M6 | M3, M4, M5 |
| M7 | M3 |
| M8 | M2, M4, M5, M6 |
| M9 | M6, M8 |
| M10 | M6, M7, M8 |
| M11 | M9, M10 |

- Đường găng: M0 → M1 → M5 → M6 → M8 → M10 → M11. M5 là khối lớn nhất nên cần bắt đầu ngay sau M1.
- M7 làm song song với M5/M6; Writer và Calc song song khi M8 xong.

## 5. Nhân sự gợi ý (3 người)

| Vai trò | Phụ trách chính |
|---|---|
| Core/hiệu năng | M0 (`sasmc`), M1, M2, M4, kernel SIMD, ABI, CI |
| Text/UI | M3, M5, M6, M9; cần thành thạo ít nhất hai trong ba OS |
| Data/format | M7, M8 (ODF), M10 |

Review chéo bắt buộc cho mọi thay đổi trong `api/` (thay đổi ABI).

## 6. Quản lý thay đổi ABI của core

- Core có **phiên bản API** `MAJOR.MINOR`. Trong cùng MAJOR: chỉ được **thêm** hàm (cuối bảng), thêm interface mới, thêm trường cuối struct có `cb_size`. Không đổi/xoá, không sửa vtable đã phát hành.
- Mọi thay đổi ABI phải đi qua file spec `api/*.api` → `gen_api.py` → review diff header sinh ra. CI có job **abi-check** so sánh với bản release trước.
- Ứng dụng gọi `sc_core_open(SC_API_MAJOR, SC_API_MINOR, &api)` lúc khởi động; core từ chối nếu không tương thích.

Chi tiết: [ABI.md](ABI.md) §6.

## 7. Rủi ro & giảm thiểu

| Rủi ro | Mức | Giảm thiểu |
|---|---|---|
| Lỗi bộ nhớ khó tìm trong asm | Cao | Debug allocator (guard page, canary, poison, leak report), assert biên module, fuzz liên tục, kiểm tra căn stack trong bản debug |
| Năng suất thấp, phạm vi phình | Cao | Non-goals cố định (§2); milestone có tiêu chí thoát; ưu tiên dùng thư viện và dịch vụ OS sẵn có thay vì tự viết |
| Text layout/complex script | Cao | HarfBuzz lo shaping; core lo itemize, bidi, ngắt dòng và bố cục đoạn |
| Không tương thích ODF | Trung bình | So sánh tự động với LibreOffice headless trên bộ mẫu lớn |
| Số thực (format/parse/hàm toán) sai lệch so với LO | Trung bình | Thuật toán Ryu/shortest round-trip; so sánh bit-exact với LO trên bộ mẫu; tham chiếu `sal/rtl/math.cxx` |
| Unwind info thiếu → debugger/crash dump vô dụng | Trung bình | `sasm` tự sinh cho cả 3 định dạng; CI kiểm tra trên từng target |
| `sasm` có lỗi hoặc sinh code chậm | Cao | Test từng lệnh trên cả hai kiến trúc; cổng quyết định cuối M0; phần chậm được viết tay |
| Lỗi đa luồng chỉ lộ trên ARM | Cao | Atomic ghi rõ thứ tự; stress test trên máy arm64 thật từ M1 |
| UI ba OS tốn công, nhất là Wayland và IME | Cao | Giữ backend mỏng, widget tự vẽ dùng chung; làm lần lượt theo đợt |
| Hai đến bốn bản của mỗi kernel lệch hành vi | Cao | Mọi bản so khớp từng bit với bản tham chiếu ở mỗi commit |
| Tối ưu theo Intel nhưng chậm trên AMD/ARM | Trung bình | Đo trên ít nhất một máy mỗi hãng trước khi nhận kernel; `SC_ISA` để so nhanh |
| Kết quả lệch giữa các target | Trung bình | Không dùng libm của OS; CI so kết quả công thức, layout và ảnh giữa 6 target |

## 8. Giấy phép

Semfice dùng **Apache-2.0**. LibreOffice core chủ yếu là **MPL-2.0**, nên:

- Được đọc LibreOffice để hiểu thiết kế và dùng nó làm chuẩn so sánh hành vi (chạy `soffice`, so kết quả).
- **Không dịch hay chép** code, bảng dữ liệu hoặc file test của LibreOffice, kể cả dịch sang asm. File như vậy vẫn thuộc MPL-2.0 và làm repo có hai giấy phép.
- Viết theo chuẩn công khai: ODF, OpenFormula, UAX của Unicode, RFC. File trong cột "Tham chiếu LO" chỉ để đối chiếu.
- Dữ liệu locale lấy từ **Unicode CLDR**, dữ liệu ký tự từ **UCD**, đều theo Unicode License v3; kèm giấy phép trong `third_party/`.
- HarfBuzz (MIT) và FreeType (chọn FTL) dùng kèm được với Apache-2.0; giữ thông báo bản quyền trong `NOTICE`.

## 9. Bước tiếp theo

Tiến độ từng gói việc ở [WORKPLAN.md](WORKPLAN.md). Gói kế tiếp là W0.12, đo `sasm` so với bản viết tay để quyết định phạm vi của tầng L.

## 10. Quyết định của chủ dự án (2026-12-22)

| # | Câu hỏi | Kết quả |
|---|---|---|
| D1 | HarfBuzz + FreeType? | Dùng cho v1, nằm sau `sc_IFontEngine`. **Sau v1 viết lại bằng asm** (khoảng 10–15 pm), bắt đầu với chữ Latin và tiếng Việt |
| D2 | CI? | GitHub Actions tại `semi-system/semfice`: x64 trên Linux, Windows, macOS; ARM64 trên Linux, Windows |
| D3 | Giấy phép? | Apache-2.0 |
| D4 | Máy đo hiệu năng ARM, Mac, AMD? | Chưa có máy riêng. CI kiểm tra đúng sai; số đo trên CI chỉ để tham khảo |
