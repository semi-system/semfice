# M0 — Số đo kernel K01 và K02

Đo ngày 2026-12-22 trên CPU Intel Tiger Lake (AVX-512, một cổng cộng số thực 512-bit), WSL2. C là gcc 11.4 `-O3 -ffp-contract=off` với `-march` cùng mức ISA. Mỗi số là trung vị của 31 mẫu. Chạy lại: `./build.sh linux-x64 bench`.

Xung nhịp được ước lượng bằng một vòng lặp riêng nên cột byte/chu kỳ có sai số vài phần trăm.

## K01 `sc_u16_index` — tìm ký tự

GB/s, trường hợp không tìm thấy. C không được compiler vector hoá.

| Cỡ | v2 | v3 | v4 | C tốt nhất |
|---|---|---|---|---|
| 16 B | 7.3 | 8.4 | 8.4 | 5.0 |
| 64 B | 29.1 | 20.6 | 33.5 | 4.1 |
| 200 B | 46.5 | 64.4 | 56.9 | 6.1 |
| 1 KB | 63 | 164 | **208** | 8.0 |
| 16 KB (L1) | 71 | 177 | **228** | 8.4 |
| 256 KB (L2) | 64 | 127 | **202** | 8.3 |
| 4 MB (L3) | 48 | 54 | 55 | 8.4 |
| 64 MB (RAM) | 18 | 21 | 20 | 8.0 |

## K02 `sc_f64_sum2` — tổng có bù sai số

GB/s. Ở đây compiler vector hoá được bản C, nên hai bên gần nhau.

| Cỡ | v2 | v3 | v4 | C v3 | C v4 |
|---|---|---|---|---|---|
| 16 B | 3.6 | 3.6 | 3.5 | 0.9 | 0.9 |
| 64 B | 14.1 | 14.1 | 14.1 | 9.6 | 10.5 |
| 1 KB | 16.0 | 29.0 | 30.3 | 30.4 | 30.9 |
| 16 KB (L1) | 20.0 | 36.1 | 37.5 | 31.7 | 33.3 |
| 256 KB (L2) | 20.0 | 36.3 | **39.2** | 34.4 | 34.0 |
| 64 MB (RAM) | 12.2 | 16.0 | **19.6** | 15.9 | 15.9 |

## So với giới hạn lý thuyết

| Vòng lặp | Giới hạn (byte/chu kỳ) | Đo được ở L1, L2 | Đạt |
|---|---|---|---|
| K01 v3, L1 | 48 (cổng thực thi) | 42.2 | 88% |
| K01 v3, L2 | 30.8 (băng thông đọc L2, đo riêng) | 29.7 | 96% |
| K01 v4, L1 | 64 (cổng thực thi) | 54.5 | 85% |
| K01 v4, L2 | 46.0 (băng thông đọc L2, đo riêng) | 47.1 | ~100% |
| K02 v2 | 4.57 (7 phép cộng mỗi 16 B, 2 cổng) | 4.4 / 4.5 | 96% / 98% |
| K02 v3 | 9.14 (7 phép cộng mỗi 32 B, 2 cổng) | 8.6 / 8.1 | 94% / 89% |
| K02 v4 | 9.14 (7 phép cộng mỗi 64 B, 1 cổng) | 8.3 / 8.7 | 91% / 95% |

Băng thông L2 đo bằng vòng lặp chỉ đọc, không xử lý: 30.8 byte/chu kỳ với `ymm`, 46.0 với `zmm` (trung vị của 31 mẫu).

## Kết luận

- Tiêu chí 80% giới hạn: cả K01 và K02 đều đạt trên máy này. K01 v3 lên từ 71% nhờ vòng chính 256 B, gộp tám phép so vào một lần kiểm tra. Ở L2, K01 đã chạm băng thông của cache.
- Tiêu chí không thua C: K01 đạt. K02 đạt trừ ở 512 B–1 KB, nơi nó chậm hơn C 2–7% tuỳ lần đo.
- **AVX-512 không phải lúc nào cũng nhanh hơn.** Với K02 dưới 2 KB, bản AVX2 nhanh hơn, nên v4 chuyển sang v3. Trên CPU có hai cổng 512-bit (Xeon, Zen 5) ngưỡng này có thể khác.
- Cách gộp làn đã đổi từ tuần tự sang dạng cây và bỏ việc chép phần dư qua bộ nhớ. Mảng 16 B nhanh lên từ 0.57 lên 3.6 GB/s.

## Trên máy khác

Đo trên máy CI của GitHub, dữ liệu 16 KB / 256 KB, đơn vị byte/chu kỳ. Máy dùng chung nên chỉ để tham khảo.

| CPU | K01 | K02 |
|---|---|---|
| AMD EPYC 9V74 (Zen 4), Linux | v2 20.9 / 21.1 · v3 **59.0** / 31.6 · v4 50.4 / 31.6 | v2 4.5 / 4.5 · v3 8.9 / 9.0 · v4 8.9 / 9.1 |
| AMD EPYC 9V74 (Zen 4), Windows | v2 21.2 / 21.2 · v3 58.1 / 30.8 | v2 4.5 / 4.6 · v3 9.0 / 9.1 |
| ARM64 (không rõ tên), Linux và Windows | NEON 14.0 / 13.9 | NEON 4.0 / 4.0 |

- Trên Zen 4, K01 bản AVX2 nhanh hơn bản AVX-512 17% ở L1 và ngang nhau ở L2. Khi có `pal` nhận diện CPU (W1.1), cho K01 dùng v3 trên Zen 4.
- Không ca nào chậm hơn C. Trên ARM64, K02 ngang C và K01 nhanh hơn 7 lần.

## Còn thiếu

- Số đo trên Apple Silicon.
- Giới hạn lý thuyết cho ARM64: cần biết tên CPU để tính.
