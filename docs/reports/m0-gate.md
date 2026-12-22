# M0 — Cổng quyết định `sasm`

**Kết luận: giữ `sasm` cho toàn bộ tầng L.** Trên sáu cấu hình đã đo, `sasm` chậm hơn bản viết tay nhiều nhất 1.23 lần, đa số dưới 1.10. Ngưỡng đặt trước là 1.25 (WORKPLAN.md).

Đo ngày 2026-12-22. Mỗi routine có ba bản cùng thuật toán: `sasm`, asm viết tay cho từng kiến trúc, và C `-O3`. Trước khi đo, cả ba được so kết quả trên dữ liệu ngẫu nhiên. Mỗi số là trung vị của 41 mẫu, ba bản đo xen kẽ nhau. Chạy lại: `./build.sh linux-x64 gate`.

## Tỉ lệ thời gian `sasm` / viết tay

Nhỏ hơn 1 là `sasm` nhanh hơn. Cột cuối so với bản nhanh nhất giữa viết tay và C.

| Routine | Intel, Linux | AMD, Linux | AMD, Windows | Intel, macOS | ARM64, Linux | ARM64, Windows | Tệ nhất so với bản nhanh nhất |
|---|---|---|---|---|---|---|---|
| Bảng băm 64 KB, có key | 1.04 | 0.96 | 1.21 | 1.02 | 1.00 | 1.05 | 1.21 |
| Bảng băm 64 KB, không có key | 1.03 | 1.03 | 0.87 | 1.05 | 0.96 | 0.83 | 1.05 |
| Bảng băm 32 MB | 1.01 | 0.99 | 1.00 | 1.04 | 1.00 | 1.03 | 1.10 |
| Tìm chuỗi, ký tự đầu hiếm | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.01 | 1.01 |
| Tìm chuỗi, ký tự đầu hay gặp | 1.10 | 0.98 | **1.23** | 1.11 | 0.94 | 0.99 | 1.23 |
| Tìm trong chuỗi 16 ký tự | 1.10 | 1.05 | 1.00 | 0.92 | 1.10 | 1.10 | 1.10 |
| Lexer công thức, 8K ký tự | 1.09 | 0.87 | 1.09 | 0.95 | 1.05 | 1.02 | 1.21 |
| Lexer công thức, 24 ký tự | 1.01 | 1.02 | 1.06 | 1.00 | 1.05 | 1.07 | 1.12 |

Máy: Intel Core i5-11400H (máy phát triển, WSL2). Các cột còn lại là máy CI của GitHub: AMD EPYC 9V45 (Linux) và 9V74 (Windows), Intel Core i7-8700B (macOS), ARM64 không rõ tên CPU. Máy CI dùng chung nên từng số có thể lệch khoảng 10–20% giữa các lần chạy.

## Đã sửa nhờ phép đo này

- **Căn lề vòng lặp.** Lần đo đầu trên linux-x64 của CI, tìm chuỗi bằng `sasm` chậm gấp 1.5–2.0 lần bản viết tay: vòng quét mất 2 chu kỳ thay vì 1. Bản tay có căn lề, `sasmc` thì không. Giờ `sasmc` căn 32 byte đầu mỗi vòng lặp trong cùng và tỉ lệ ở ca này về 1.00. Riêng Windows ARM64 chưa căn được vì clang không cho căn giữa hàm có unwind info.
- **Hằng ký tự** `'x'` được thêm vào ngôn ngữ khi viết lexer.

## Giới hạn của kết luận

- Ba routine đều là vòng lặp nhỏ, ít gọi hàm. Code UI và filter gọi hàm nhiều hơn; chi phí đó chưa đo.
- Bản viết tay do cùng một người viết trong thời gian ngắn và có chỗ thua C, nên có thêm cột so với bản nhanh nhất.
- Routine nóng vẫn thuộc tầng H. Bảng băm trong `rt/cont` và lexer nếu chiếm trên 3% thời gian thì viết tay như PERFORMANCE.md §2 đã định.
