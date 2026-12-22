# M0 — Số đo kernel K01 và K02

Đo ngày 2026-12-22 trên CPU Intel Tiger Lake (AVX-512, một cổng cộng số thực 512-bit), WSL2. C là gcc 11.4 `-O3 -ffp-contract=off` với `-march` cùng mức ISA. Mỗi số là trung vị của 31 mẫu. Chạy lại: `./build.sh linux-x64 bench`.

Xung nhịp được ước lượng bằng một vòng lặp riêng nên cột byte/chu kỳ có sai số vài phần trăm.

## K01 `sc_u16_index` — tìm ký tự

GB/s, trường hợp không tìm thấy. C không được compiler vector hoá.

| Cỡ | v2 | v3 | v4 | C tốt nhất |
|---|---|---|---|---|
| 16 B | 7.7 | 8.7 | 8.7 | 5.2 |
| 64 B | 29.1 | 20.5 | 33.5 | 4.3 |
| 200 B | 49.5 | 64.1 | 59.7 | 6.5 |
| 16 KB (L1) | 73 | 149 | **222** | 8.7 |
| 256 KB (L2) | 69 | 138 | **212** | 9.0 |
| 4 MB (L3) | 52 | 58 | 58 | 8.8 |
| 64 MB (RAM) | 20 | 23 | 22 | 8.2 |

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
| K01 v3 | 48 (`llvm-mca`: 2.67 chu kỳ mỗi 128 B) | 34.0 / 30.6 | **71% / 64%, chưa đạt** |
| K01 v4 | 64 (`llvm-mca`: 4.0 chu kỳ mỗi 256 B) | 50.6 / 47.2 | **79% / 74%, chưa đạt** |
| K02 v2 | 4.57 (7 phép cộng mỗi 16 B, 2 cổng) | 4.4 / 4.5 | 96% / 98% |
| K02 v3 | 9.14 (7 phép cộng mỗi 32 B, 2 cổng) | 8.6 / 8.1 | 94% / 89% |
| K02 v4 | 9.14 (7 phép cộng mỗi 64 B, 1 cổng) | 8.3 / 8.7 | 91% / 95% |

## Kết luận

- Tiêu chí 80% giới hạn: K02 đạt, K01 còn thiếu ở v3 và v4. Không chặn W0.5, nhưng phải xử lý trước khi đóng M0.
- Tiêu chí không thua C: đạt trong mức nhiễu. K02 chậm hơn C tối đa 5% ở 512 B–1 KB.
- **AVX-512 không phải lúc nào cũng nhanh hơn.** Với K02 dưới 2 KB, bản AVX2 nhanh hơn, nên v4 chuyển sang v3. Trên CPU có hai cổng 512-bit (Xeon, Zen 5) ngưỡng này có thể khác.
- Cách gộp làn đã đổi từ tuần tự sang dạng cây và bỏ việc chép phần dư qua bộ nhớ. Mảng 16 B nhanh lên từ 0.57 lên 3.6 GB/s.

## Còn thiếu

- Số đo trên AMD, Apple và ARM thật. QEMU và CI chỉ xác nhận kết quả đúng.
- Đo trực tiếp trên Windows, không qua WSL.
