"""Mỗi lỗi phải được báo đúng dòng. Dòng lỗi mong đợi là dòng có ';!' trong mẫu."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools"))
from sasmc.__main__ import TARGETS, compile_text  # noqa: E402
from sasmc.ir import SasmError  # noqa: E402

CASES = {
    "chưa chắc đã gán": "leaf f args=1\n ret a1 ;!\nend",
    "chưa chắc đã gán ": "leaf f args=1\n br.eq a0, 0, .x\n mov t0, 1\n.x:\n ret t0 ;!\nend",
    "mất giá trị sau call": "extern g\nfunc f args=1\n call _, g\n ret a0 ;!\nend",
    "mất giá trị sau call ": "extern g\nfunc f args=1 saves=s0\n mov s0, 3\n.l:\n add a0, a0, 1 ;!\n"
                             " call _, g\n sub s0, s0, 1\n br.ne s0, 0, .l\n ret\nend",
    "saves= không có": "func f args=1\n mov s0, a0 ;!\n ret s0\nend",
    "không ghi s1": "func f args=1 saves=s0,s1 ;!\n mov s0, a0\n ret s0\nend",
    "không có ret": "leaf f args=1\n add a0, a0, 1 ;!\nend",
    "không có ret ": "leaf f args=1\n br.eq a0, 0, .x\n ret\n.x:\n mov a0, 1 ;!\nend",
    "không bao giờ được chạy": "leaf f\n ret\n mov a0, 1 ;!\nend",
    "không có nhãn": "leaf f\n jmp .x ;!\nend",
    "không được dùng": "leaf f\n mov a0, 1\n.x: ;!\n ret\nend",
    "đã có": "leaf f\n jmp .x\n.x:\n jmp .x\n.x: ;!\n ret\nend",
    "leaf không được gọi": "extern g\nleaf f\n call _, g ;!\n ret\nend",
    "không biết symbol": "leaf f\n tail g ;!\nend",
    "không tồn tại": "leaf f args=1\n foo a0, a0 ;!\n ret\nend",
    "cần một trong": "leaf f args=1\n ld.u64 a0, [a0] ;!\n ret\nend",
    "toán hạng": "leaf f args=1\n add a0, 1, a0 ;!\n ret\nend",
    "cần 3 toán hạng": "leaf f args=1\n add a0, a0 ;!\n ret\nend",
    "sai loại": "leaf f args=1\n fadd v0, a0, v0 ;!\n ret\nend",
    "ngoài biến cục bộ": "func f\n local x, 8\n st.64 [x + 8], 0 ;!\n ret\nend",
    "số bit dịch": "leaf f args=1\n shl.32 a0, a0, 32 ;!\n ret\nend",
    "chia cho 0": "leaf f args=1\n div.u a0, a0, 0 ;!\n ret\nend",
    "không vừa 32": "leaf f args=1\n add.32 a0, a0, 1 << 33 ;!\n ret\nend",
    "%if chỉ được dùng": "leaf f\n%if arch(x64) ;!\n ret\n%endif\nend",
    "thứ tự release": "leaf f args=1\n atomic.ld.64.release a0, [a0] ;!\n ret\nend",
    "thiếu 'end'": "leaf f ;!\n ret",
    "đã được định nghĩa": "leaf f\n ret\nend\nleaf f ;!\n ret\nend",
    "tối đa 4": "extern g\nfunc f\n call _, g, 1, 2, 3, 4, 5 ;!\n ret\nend",
    "không vừa u8": "rodata d\n u8 256 ;!\nend",
    "không biết tên": "leaf f\n mov a0, X + 1 ;!\n ret\nend",
    "cần 2 tham số": "leaf g args=2\n ret a1\nend\nfunc f\n call _, g, 1 ;!\n ret\nend",
    "cần 1 tham số": "extern g args=1\nleaf f\n tail g ;!\nend",
    "extern ghi 2": "extern f args=2\nleaf f args=1 ;!\n ret\nend",
    "nhiều thanh ghi": "leaf f args=3\n ld.64 a0, [a0 + a1 + a2] ;!\n ret\nend",
}


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    bad = 0
    for want, src in CASES.items():
        line = next(i for i, s in enumerate(src.split("\n"), 1) if ";!" in s)
        for t in TARGETS:
            try:
                compile_text("t.sasm", src, t)
                got = "không báo lỗi"
            except SasmError as e:
                got = None if e.line == line and want.strip() in str(e) else f"dòng {e.line}: {e}"
            if got:
                bad += 1
                print(f"::error::sasmc [{t}] mong đợi dòng {line} '{want.strip()}', nhận {got}\n{src}\n")
                break
    print(f"sasmc: {len(CASES) - bad}/{len(CASES)} loại lỗi báo đúng dòng")
    return bad != 0


if __name__ == "__main__":
    sys.exit(main())
