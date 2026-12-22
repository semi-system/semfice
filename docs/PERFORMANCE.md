# Semfice — Hiệu năng tới giới hạn phần cứng

## 1. Định nghĩa "tối đa"

Một routine nóng được coi là đạt khi thoả cả bốn điều kiện, đo trên máy thật:

1. **Biết giới hạn**: tiêu đề hàm ghi nút thắt lý thuyết (cổng thực thi, độ trễ chuỗi phụ thuộc, băng thông L1/L2/L3/RAM) tính bằng `llvm-mca` và số đo băng thông của máy.
2. **Gần giới hạn**: đạt ≥ 80% giới hạn đó với dữ liệu nằm trong L1 và L2.
3. **Không thua compiler**: không chậm hơn C `-O3` cùng mức ISA. C chỉ là thước đo, không có trong sản phẩm.
4. **Không hại input ngắn**: với đầu vào 1–32 phần tử, không chậm hơn bản cơ sở quá 5%.

Dữ liệu lớn hơn L3 bị chặn bởi RAM. Khi đó vector rộng hơn không giúp gì; cách tăng tốc là đọc ít byte hơn, chia khối theo cache hoặc dùng nhiều luồng.

## 2. Hai tầng asm

| Tầng | Viết bằng | Dùng cho | Số bản |
|---|---|---|---|
| **H** (hot) | `.S` viết tay, dùng hết thanh ghi và lệnh của từng CPU | Vòng lặp dữ liệu và đường gõ phím → vẽ | 1 bản mỗi mức ISA |
| **L** (logic) | `sasm` (ABI.md §2) | Điều khiển, UI, filter, quản lý đối tượng | 1 bản cho mọi target |

Cả hai tầng đều là asm. Quy tắc chuyển tầng: routine chiếm > 3% thời gian của một kịch bản trong ngân sách (QUALITY.md §4) thì viết lại ở tầng H.

**Module có phần tầng H**: `rt/mem`, `rt/str`, `rt/cont` (hashmap, B+tree), `rt/num`, `io` (inflate, deflate, CRC, XML, CSV), `i18n` (tra bảng, tìm điểm ngắt), `gfx/raster`, `gfx/font` (cache), `text/layout`, `formula/interp`, lưu trữ ô của Calc.

## 3. Các mức ISA

| Mức | Yêu cầu | Máy tiêu biểu |
|---|---|---|
| `x64-v2` (cơ sở) | SSE4.2, POPCNT, CMPXCHG16B | Từ khoảng 2009 |
| `x64-v3` | AVX2, BMI1/2, FMA, LZCNT, MOVBE | Haswell, Zen trở lên |
| `x64-v4` | AVX-512 F/BW/CD/DQ/VL | Ice/Tiger Lake, Zen 4 trở lên |
| `a64-neon` (cơ sở) | ARMv8.0 + NEON | Mọi máy ARM64 |
| `a64-v82` | LSE, dotprod, CRC32, PMULL | Apple M1, Neoverse N1, Snapdragon X |
| `a64-sve2` | SVE2 | Neoverse V2/N2, Cortex-X2 trở lên. Apple không có |

Tính năng rời (VBMI, GFNI, VAES, VPCLMULQDQ, SHA) kiểm tra riêng. CPUID báo có AVX vẫn chưa đủ: phải kiểm tra thêm XCR0 xem OS có lưu thanh ghi không.

**Dispatch**
- Đọc CPU một lần khi khởi tạo, ghi bảng con trỏ, rồi chuyển trang đó sang chỉ đọc.
- Trước khi khởi tạo, bảng trỏ sẵn vào bản cơ sở nên luôn an toàn.
- Gọi theo khối, không theo phần tử. Tầng nóng nhất (interpreter, raster) chọn bản cho **cả vòng lặp ngoài**, tránh gọi gián tiếp bên trong.
- Biến môi trường `SC_ISA=x64-v2` ép mức thấp hơn để test và benchmark.
- Chọn theo số đo, không mặc định mức cao nhất là nhanh nhất. Đã gặp ở K02: dưới khoảng 2 KB, bản AVX2 nhanh hơn AVX-512 nên kernel v4 chuyển mảng ngắn sang v3.

## 4. Danh mục kernel

| ID | Kernel | x64-v2 / v3 / v4 | ARM64 | Mốc |
|---|---|---|---|---|
| K01 | Tìm code unit, tìm chuỗi con UTF-16 | SSE2 / AVX2 / BW mask | NEON | M0 |
| K02 | Tổng f64 có bù sai số | SSE2 / AVX2 / 512 | NEON | M0 |
| K03 | So sánh, băm chuỗi | SSE4.2 / AVX2 / BW | NEON | M1 |
| K04 | UTF-8 ↔ UTF-16 kèm kiểm tra hợp lệ | SSSE3 / AVX2 / VBMI | NEON | M1 |
| K05 | Copy/fill khối lớn | `rep movsb` hoặc vector theo kích thước | NEON, `dc zva` cho fill 0 | M1 |
| K06 | Dò nhóm trong hashmap (16 control byte) | SSE2 | NEON | M1 |
| K07 | Số ↔ chuỗi, xử lý 8–16 chữ số một lần | SSE4.1 / BMI2 | NEON | M1 |
| K08 | CRC32, Adler32 | PCLMUL / — / VPCLMUL | CRC32, PMULL | M2 |
| K09 | Vòng giải mã inflate và chép match | BMI2 / AVX2 | NEON | M2 |
| K10 | Tìm match cho deflate | SSE4.2 / AVX2 / BW | NEON | M2 |
| K11 | Phân loại cấu trúc XML/CSV thành bitmap | SSSE3 / AVX2 / BW | NEON | M2 |
| K12 | Đoạn "đơn giản": bỏ qua bidi và phân tích script | SSE4.1 / AVX2 / BW | NEON | M3 |
| K13 | Tích luỹ coverage, tô span | SSE4.1 / AVX2 / 512 | NEON | M5 |
| K14 | Trộn src-over và glyph mask | SSE4.1 / AVX2 / BW | NEON | M5 |
| K15 | Co giãn ảnh, đổi định dạng pixel | SSE4.1 / AVX2 / BW | NEON | M5 |
| K16 | Cộng dồn advance, tìm điểm tràn dòng | SSE4.1 / AVX2 | NEON | M6 |
| K17 | MIN/MAX/COUNT, SUMIF, so sánh theo cột | SSE4.1 / AVX2 / mask | NEON, SVE2 | M7 |
| K18 | Phép toán cột ⊕ cột cho nhóm công thức giống nhau | SSE2 / AVX2 / 512 | NEON, SVE2 | M10 |
| K19 | `exp`, `log`, `pow`, `sin`, `cos` theo vector | SSE2 / AVX2 / 512 | NEON | M7 |

Mỗi kernel gồm: bản tham chiếu `sasm`, các bản tầng H, test so khớp, benchmark và ghi chú giới hạn lý thuyết.

## 5. Thiết kế dữ liệu để phần cứng chạy hết sức

SIMD chỉ có ích khi dữ liệu liền khối, nên các ràng buộc sau có hiệu lực từ đầu:

- **Calc đọc theo khối**: `ICellProvider` có `get_block(range) → {kind, ptr, stride, count, validity bitmap}`. Truy cập từng ô chỉ là đường phụ.
- **Công thức giống nhau theo cột** được gộp nhóm (dạng tham chiếu tương đối như nhau) và chạy một lần cho cả khối.
- **XML hai pha**: pha 1 tạo bitmap vị trí cấu trúc, pha 2 duyệt bitmap để sinh token.
- **Vẽ theo display list**: ghi lệnh vẽ thành mảng, chia theo tile rồi raster song song, không gọi vtable cho từng pixel hay span.
- **Shaping có cache hai cấp**: từ → glyph run, glyph → bitmap. HarfBuzz/FreeType chỉ được gọi khi trượt cache.
- **Nóng/lạnh tách riêng**: struct nóng ≤ 64 byte, trường dùng cùng nhau nằm cùng cache line; dữ liệu của các luồng khác nhau cách nhau 128 byte.
- Index 32-bit thay con trỏ trong cấu trúc lớn; cấp phát theo arena để dữ liệu liên quan nằm gần nhau.
- Khối lớn xin huge page khi OS cho phép; thất bại thì dùng trang thường.

## 6. Dùng hết các nhân CPU

- Worker pool work-stealing, số luồng bằng số nhân hiệu năng; việc nền chạy ở nhân tiết kiệm điện qua QoS.
- Đơn vị việc 50–500 µs: đủ lớn để bù chi phí lập lịch, đủ nhỏ để không chặn UI.
- Chạy song song: entry zip, sheet khi load, nhóm công thức cùng cấp trong đồ thị phụ thuộc, tile, layout trang ngoài màn hình.
- Kết quả không phụ thuộc số luồng: chia khối cố định theo dữ liệu, gộp theo thứ tự cố định.

## 7. GPU, đĩa và khởi động

| Phần | Quyết định v1 | Lý do |
|---|---|---|
| GPU | Ghép tile, cuộn và zoom bằng compositor (D3D11 qua DXGI, dmabuf/EGL, Metal); raster bằng CPU | Cuộn không phải vẽ lại; pixel giống nhau trên mọi máy |
| Raster bằng GPU | Sau v1, khi số đo ở 4K/120 Hz cho thấy cần | Shader không phải asm và kết quả khác nhau theo driver |
| Đọc file | Đọc cả file nhỏ, `mmap` file lớn cục bộ; file trên mạng luôn đọc vào buffer | File tài liệu thường nhỏ, `io_uring` không đem lại lợi ích đáng kể. File mạng bị ngắt khi đang `mmap` sẽ làm crash |
| Khởi động | Bảng dữ liệu trong section chỉ đọc, nạp trễ filter/font, dò font ở luồng nền | Ngân sách < 150 ms |

## 8. Tính đúng của số học

Kết quả phải **giống từng bit giữa mọi ISA, mọi số luồng và mọi OS**.

- **SUM**: LibreOffice dùng tổng Neumaier và cộng giá trị khác 0 cuối cùng theo kiểu `approxAdd` để `0.1+0.2-0.3` ra 0 (`sc/inc/kahan.hxx`). Semfice làm cùng ý tưởng với bố cục cố định: **8 làn logic** (1 thanh ghi 512-bit, 2 thanh ghi 256-bit hoặc 4 thanh ghi 128-bit), mỗi làn giữ tổng và sai số bằng TwoSum; gộp làn dạng cây (k với k+4, k với k+2, 0 với 1); giá trị khác 0 cuối cùng do hàm SUM xử lý riêng. Định nghĩa chính xác ở đầu `core/formula/fx_sum_x64.S`.
- So với LibreOffice: khớp ở 15 chữ số có nghĩa, không yêu cầu khớp bit vì cách chia làn khác nhau.
- Tổng vô cực trả vô cực, không để phần bù biến nó thành NaN. NaN trả về luôn là `0x7FF8000000000000` vì NaN mặc định của x86 và ARM khác dấu.
- Không tự gộp FMA. K19 dùng cùng đa thức và cùng thứ tự phép tính ở mọi ISA; sai số mục tiêu < 1 ULP.
- MXCSR/FPCR đặt chuẩn (làm tròn gần nhất, không flush denormal) ở đầu mỗi luồng của core, vì plugin hoặc driver có thể đã đổi.

## 9. Quy trình cho một kernel

1. Có số đo cho thấy nó nóng, hoặc nằm trong danh mục §4.
2. Viết bản tham chiếu và test: mọi độ dài 0–256, mọi độ lệch căn, vùng nhớ sát guard page ở cả hai đầu.
3. Tính giới hạn lý thuyết bằng `llvm-mca`.
4. Viết từng mức ISA, so khớp từng bit.
5. Benchmark theo bốn cỡ dữ liệu: L1, L2, L3, RAM; báo trung vị và p99.
6. Chỉ nhận bản ISA cao hơn khi nhanh hơn mức dưới ≥ 1.15 lần ở ít nhất một cỡ thực tế và không chậm hơn ở cỡ nào.

Trong mục 6, "không chậm hơn" cho phép nhiễu đo 3%. QEMU chỉ kiểm tra đúng sai; mọi số hiệu năng ARM phải đo trên phần cứng ARM.
