#!/usr/bin/env bash
# Build và test Semfice.
#   ./build.sh [target] [asm|test|bench|gate]
# target: linux-x64 linux-arm64 win-x64 win-arm64 macos-x64 macos-arm64
# Bỏ trống target thì lấy theo máy đang chạy; hành động mặc định là test.
#
# asm   chỉ assemble core, làm được cho cả 6 target từ bất kỳ máy nào
# test  build và chạy test (chạy chéo qua QEMU hoặc WSL khi có thể)
# bench build và chạy benchmark; chỉ có ý nghĩa trên máy thật
# gate  so sasm với bản viết tay và C (docs/reports/m0-gate.md)
set -euo pipefail
cd "$(dirname "$0")"

host() {
    local os arch
    case "$(uname -s)" in
        Linux) os=linux ;; Darwin) os=macos ;; MINGW*|MSYS*|CYGWIN*) os=win ;;
        *) echo "He dieu hanh khong ho tro" >&2; exit 2 ;;
    esac
    arch=$(uname -m)
    # Git Bash trên Windows ARM chạy giả lập x64 nên uname báo sai
    [ "$os" = win ] && case "${PROCESSOR_ARCHITEW6432:-${PROCESSOR_ARCHITECTURE:-}}${PROCESSOR_IDENTIFIER:-}" in *ARM*) arch=arm64 ;; esac
    case "$arch" in aarch64|arm64) arch=arm64 ;; *) arch=x64 ;; esac
    echo "$os-$arch"
}

HOST=${HOST_TARGET:-$(host)}   # CI đặt sẵn vì Windows ARM hay báo nhầm kiến trúc
TARGET=${1:-$HOST}
ACTION=${2:-test}
CLANG=${CLANG:-clang}
OUT=build/$TARGET
RUN=()
EXE=
LIBS=()

case "$TARGET" in
    linux-x64)   TRIPLE=x86_64-unknown-linux-gnu ;;
    linux-arm64) TRIPLE=aarch64-unknown-linux-gnu ;;
    win-x64)     TRIPLE=x86_64-pc-windows-msvc; EXE=.exe ;;
    win-arm64)   TRIPLE=aarch64-pc-windows-msvc; EXE=.exe ;;
    macos-x64)   TRIPLE=x86_64-apple-macos11 ;;
    macos-arm64) TRIPLE=arm64-apple-macos11 ;;
    *) echo "Target la: $TARGET" >&2; exit 2 ;;
esac
CC=("$CLANG" "--target=$TRIPLE")
if [ "$TARGET" != "$HOST" ] && [ "$ACTION" != asm ]; then
    case "$HOST>$TARGET" in
        linux-x64\>linux-arm64)
            CC=(aarch64-linux-gnu-gcc)
            RUN=("${QEMU:-$(command -v qemu-aarch64-static || echo "$HOME/.cache/semfice/qemu/usr/bin/qemu-aarch64-static")}" -L /usr/aarch64-linux-gnu) ;;
        linux-x64\>win-x64)     # WSL chạy thẳng được .exe
            TRIPLE=x86_64-pc-windows-gnu
            CC=(x86_64-w64-mingw32-gcc) ;;
        *) echo "May $HOST chi assemble duoc $TARGET: them hanh dong 'asm'" >&2; exit 2 ;;
    esac
fi

case "$TARGET" in win-*) ;; *) LIBS=(-pthread) ;; esac
GEN=$OUT/gen
mkdir -p "$GEN"
case "$TARGET" in *-x64) ISA=x64 ;; *) ISA=a64 ;; esac
CFLAGS=(-O3 -std=gnu11 -Wall -Wextra -ffp-contract=off -fasynchronous-unwind-tables "-I$GEN" "-I$OUT")
# Core luôn do clang assemble. Kernel tự chọn ISA lúc chạy nên bật mọi lệnh ở đây.
ASFLAGS=(-Iinclude/asm "-I$GEN" -Werror)
# Python chỉ dùng lúc build (sasmc, gen_api)
PY=${PYTHON:-$(command -v python3 || command -v python || true)}
[ -n "$PY" ] || { echo "Can Python 3 de build" >&2; exit 2; }
export PYTHONPATH=tools PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1

assemble() { # thêm object của nguồn $1 vào OBJS; lỗi thì dừng cả script
    local o; o=$OUT/$(basename "$1" .S).o
    "$CLANG" "--target=$TRIPLE" "${ASFLAGS[@]}" -c "$1" -o "$o"
    OBJS+=("$o")
}
sasm() { # dịch $1 (.sasm) rồi assemble
    local s; s=$OUT/$(basename "$1" .sasm).gen.S
    "$PY" -m sasmc --target "$TARGET" -I include/asm -I "$GEN" "$1" -o "$s"
    assemble "$s"
}
shopt -s nullglob
"$PY" tools/gen_api.py -o "$GEN" api/*.api
OBJS=()
for f in core/*/*_"$ISA".S; do assemble "$f"; done
for f in core/*.sasm core/*/*.sasm "$GEN/api_table.sasm"; do sasm "$f"; done
# Các file test sasm cũng được dịch thử cho cả 6 target
if [ "$ACTION" = asm ] || [ "$ACTION" = test ]; then
    CORE=("${OBJS[@]}")
    OBJS=()
    "$PY" tests/sasm/test_errors.py
    "$PY" tests/api/test_gen_api.py
    "$PY" tests/sasm/gen.py "$OUT" "${SASM_PROGRAMS:-400}" "${SASM_SEED:-1}"
    sasm "$OUT/random.sasm"
    sasm tests/sasm/fixed.sasm
    SASM_OBJS=("${OBJS[@]}")
    OBJS=("${CORE[@]}")
fi
if [ "$ACTION" = asm ]; then echo "$TARGET: ${#OBJS[@]} object asm"; exit 0; fi

# Thư viện động chỉ gồm object của core, không cần CRT
MAJOR=$(sed -n 's/^#define SC_VERSION_MAJOR //p' "$GEN/semcore.h")
case "$TARGET" in
    linux-*) LIB=$OUT/libsemcore.so.$MAJOR
        "${CC[@]}" -shared -nostdlib "${OBJS[@]}" -o "$LIB" -Wl,-soname,"${LIB##*/}" -Wl,-Bsymbolic \
            -Wl,-z,relro,-z,now,-z,defs,--version-script="$GEN/semcore.map" ;;
    macos-*) LIB=$OUT/libsemcore.$MAJOR.dylib
        "${CC[@]}" -dynamiclib "${OBJS[@]}" -o "$LIB" -install_name "@rpath/${LIB##*/}" \
            -Wl,-exported_symbols_list,"$GEN/semcore.exp" ;;
    win-*) LIB=$OUT/semcore.dll
        case "$TRIPLE" in
            *-gnu) "${CC[@]}" -shared -nostdlib "${OBJS[@]}" "$GEN/semcore.def" -o "$LIB" -Wl,--entry=0 ;;
            *) "${CC[@]}" -shared -nostdlib "${OBJS[@]}" -o "$LIB" -Wl,-DEF:"$GEN/semcore.def",-NOENTRY ;;
        esac ;;
esac

assemble "tests/harness/call_checked_$ISA.S"
ref() { "${CC[@]}" "${CFLAGS[@]}" "$2" -DSUFFIX="$1" -c tests/harness/ref.c -o "$OUT/ref_$1.o"; OBJS+=("$OUT/ref_$1.o"); }
if [ "$ISA" = x64 ]; then
    ref base -march=x86-64-v2
    ref v3 -march=x86-64-v3
    ref v4 -march=x86-64-v4
else
    ref base -march=armv8-a
fi
link() { "${CC[@]}" "${CFLAGS[@]}" "$1" tests/harness/harness.c "${OBJS[@]}" -o "$2" "${LIBS[@]+"${LIBS[@]}"}"; }

case "$ACTION" in
    test)
        T=$OUT/test_core$EXE
        link tests/unit/test_core.c "$T"
        # Harness phải bắt được từng lỗi cố ý, đúng lý do, và không báo nhầm
        "${RUN[@]+"${RUN[@]}"}" "$T" --inject none
        for bug in clobber stack overread; do
            ( "${RUN[@]+"${RUN[@]}"}" "$T" --inject "$bug" ) >"$OUT/inject.log" 2>&1 && rc=0 || rc=$?
            case "$bug" in
                clobber) want="mask=1" ;;
                stack) want="mask=4" ;;
                overread) want= ;;      # crash, không có thông báo từ harness
            esac
            if [ "$rc" = 0 ] || { [ -n "$want" ] && ! grep -q "$want" "$OUT/inject.log"; } ||
               { [ -z "$want" ] && grep -q "::error" "$OUT/inject.log"; }; then
                sed "s/^::error/  loi/" "$OUT/inject.log"
                echo "::error::harness bo lot loi: $bug (rc=$rc)"; exit 1
            fi
            echo "harness bat duoc: $bug"
        done
        echo "== $TARGET"
        if [ -n "${MIN_ISA:-}" ]; then
            "${RUN[@]+"${RUN[@]}"}" "$T" --min-isa "$MIN_ISA"
        else
            "${RUN[@]+"${RUN[@]}"}" "$T"
        fi
        # Bố cục struct do gen_api tính phải khớp trình biên dịch C
        "$PY" tools/gen_api.py -o "$OUT/gen_sample" api/*.api tests/api/sample.api
        for d in "$GEN" "$OUT/gen_sample"; do
            "${CC[@]}" -std=c11 -pedantic -Wall -Wextra -Werror -c "$d/abi_asserts.c" -o "$OUT/abi_asserts.o"
        done
        T=$OUT/test_lib$EXE
        case "$TARGET" in linux-*) LIBS+=(-ldl) ;; esac
        "${CC[@]}" "${CFLAGS[@]}" tests/unit/test_lib.c -o "$T" "${LIBS[@]+"${LIBS[@]}"}"
        "${RUN[@]+"${RUN[@]}"}" "$T" "$LIB"
        T=$OUT/test_sasm$EXE
        OBJS+=("${SASM_OBJS[@]}")
        link tests/sasm/test_sasm.c "$T"
        "${RUN[@]+"${RUN[@]}"}" "$T"
        T=$OUT/test_unwind$EXE
        link tests/unit/test_unwind.c "$T"
        "${RUN[@]+"${RUN[@]}"}" "$T" ;;
    bench)
        link tests/bench/bench_core.c "$OUT/bench_core$EXE"
        "${RUN[@]+"${RUN[@]}"}" "$OUT/bench_core$EXE" ;;
    gate)
        sasm tests/gate/gate.sasm
        assemble "tests/gate/gate_$ISA.S"
        "${CC[@]}" "${CFLAGS[@]}" -c tests/gate/gate_ref.c -o "$OUT/gate_ref.o"
        OBJS+=("$OUT/gate_ref.o")
        link tests/gate/gate_main.c "$OUT/gate$EXE"
        "${RUN[@]+"${RUN[@]}"}" "$OUT/gate$EXE" ;;
    *) echo "Hanh dong la: $ACTION" >&2; exit 2 ;;
esac
