"""gen_api phải từ chối đặc tả sai, đúng dòng, và giữ thứ tự bảng hàm."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools"))
from gen_api import Api, ApiError  # noqa: E402

HEAD = "module m\nversion 1.2\nenum status {\n SC_E_X = -1\n}\n"
ROOT = "interface sc_IObject {\n fn release() -> u32\n}\n"
CASES = {  # dòng lỗi là dòng có #!
    "thiếu 4 byte": "struct sc_a { #!\n u32 x\n u64 y\n}",
    "cuối struct thiếu 4": "struct sc_a { #!\n u64 x\n u32 y\n}",
    "chứa chính nó": "struct sc_a { #!\n sc_a x\n}",
    "chính nó": "struct sc_a { \n sc_b x\n}\nstruct sc_b { #!\n sc_a x\n}",
    "không biết kiểu": "struct sc_a { #!\n u33 x\n}",
    "không biết kiểu 'long": "fn sc_f(a: long) -> void #!\n since: 1.0",
    "phải dùng qua con trỏ": "struct sc_a {\n u32 x\n}\nfn sc_f(a: sc_a) -> void #!\n since: 1.0",
    "const chỉ dùng": "fn sc_f(a: const u32) -> void #!\n since: 1.0",
    "tối đa 4 tham số": "fn sc_f(a: u32, b: u32, c: u32, d: u32, e: u32) -> void #!",
    "tối đa 3 tham số": ROOT + "interface sc_IA : sc_IObject {\n fn f(a: u8, b: u8, c: u8, d: u8) -> void #!\n}",
    "qua con trỏ (docs": "fn sc_f(a: f64) -> void #!\n since: 1.0",
    "cần since": "fn sc_f() -> void #!",
    "không lớn hơn version": "fn sc_f() -> void #!\n since: 1.3",
    "không có mã lỗi": "fn sc_f() -> status #!\n errors: SC_E_Y\n since: 1.0",
    "phải trả status": "fn sc_f() -> u32 #!\n errors: SC_E_X\n since: 1.0",
    "đã được định nghĩa": "opaque sc_a\nopaque sc_a #!",
    "SC_E_X đã được": "enum sc_e {\n SC_E_X = 2 #!\n}",
    "sai quy ước": "fn f() -> void #!",
    "thiếu '}'": "struct sc_a { #!\n u32 x",
    "trùng tên với interface cha": ROOT + "interface sc_IA : sc_IObject { #!\n fn release() -> u32\n}",
    "phải kế thừa": "interface sc_IA { #!\n fn f() -> u32\n}",
    "interface cha không hợp lệ": "interface sc_IA : sc_IB { #!\n fn f() -> u32\n}",
    "phải thụt vào": "opaque sc_a\n since: 1.0 #!",
    "chú thích không": "opaque sc_a # x */ #!",
    "không hiểu": "func sc_f #!",
    "vừa i32": "enum sc_e {\n SC_A = 0x80000000 #!\n}",
}


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    bad = 0
    for want, src in CASES.items():
        src = HEAD + src
        line = next(i for i, s in enumerate(src.split("\n"), 1) if "#!" in s)
        try:
            Api([("t.api", src)])
            got = "không báo lỗi"
        except ApiError as e:
            got = None if e.line == line and want in str(e) else f"dòng {e.line}: {e}"
        if got:
            bad += 1
            print(f"::error::gen_api mong đợi dòng {line} '{want}', nhận {got}\n{src}\n")
    # Hàm thêm ở phiên bản sau phải đứng cuối bảng dù nằm ở file đầu tiên
    a = Api([("a.api", HEAD + "fn sc_new() -> void\n since: 1.2\nfn sc_a() -> void\n since: 1.0"),
             ("b.api", "module b\nfn sc_b() -> void\n since: 1.0")])
    if [f.name for f in a.fns] != ["sc_a", "sc_b", "sc_new"]:
        bad += 1
        print("::error::gen_api: sai thứ tự bảng hàm")
    print(f"gen_api: {len(CASES) + 1 - bad}/{len(CASES) + 1} ca")
    return bad != 0


if __name__ == "__main__":
    sys.exit(main())
