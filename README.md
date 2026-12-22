# Semfice

Bộ office có core viết bằng assembly, tối ưu tới giới hạn phần cứng cho x86-64 và ARM64 trên Windows, Linux và macOS.

**Trạng thái: xong nền móng (M0), đang làm runtime (M1).** Hiện có `sasmc` (trình dịch asm khả chuyển cho x86-64 và ARM64), bộ sinh API, thư viện `semcore` với hai kernel đầu tiên và bộ test chạy trên 5 target. Chưa có ứng dụng nào dùng được.

## Build và test

Cần `bash`, `clang` và Python 3 (chỉ dùng lúc build):

```sh
./build.sh                      # build và test cho máy đang chạy
./build.sh linux-arm64 asm      # chỉ assemble, làm được cho cả 6 target
./build.sh linux-x64 bench      # so tốc độ với C -O3
```

Từ Linux x64 hoặc WSL có thể test chéo `win-x64` (cần mingw-w64) và `linux-arm64` (cần `gcc-aarch64-linux-gnu` và `qemu-user-static`).

## Tài liệu

Bắt đầu từ [docs/PLAN.md](docs/PLAN.md). Số đo của các kernel nằm trong [docs/reports/m0-kernels.md](docs/reports/m0-kernels.md).

## Giấy phép

[Apache License 2.0](LICENSE). Không nhận code dịch hoặc chép từ LibreOffice, xem [docs/PLAN.md](docs/PLAN.md) §8.
