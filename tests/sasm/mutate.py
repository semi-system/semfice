"""Kiểm tra bộ test: làm hỏng sasmc từng chỗ một, test phải phát hiện.

    python3 tests/sasm/mutate.py linux-x64 | linux-arm64

Chạy trên một bản sao của repo vì script sửa tạm tools/sasmc. Chạy tay khi đổi backend hoặc bộ sinh chương trình; mỗi đột biến build lại một lần."""
import os
import shutil
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
X64 = [
    ("mov(SCR, dr)\n                self.mov(dr, xr, w)", "mov(SCR, xr)\n                self.mov(dr, xr, w)"),
    ("if dst != src or w == 32:", "if dst != src:"),
    ('self.restore("rcx", 0)', "pass"),
    ('normal = self.fresh()\n            self.o(f"cmp {sc}, -1")', 'normal = self.fresh()\n            self.o(f"cmp {sc}, -2")'),
    ('ltu="b", leu="be"', 'ltu="b", leu="b"'),
    ('lt="ge", le="gt"', 'lt="gt", le="gt"'),
    ("p, q, cc = q, p, NEG[cc]", "p, q = q, p"),
    ("moves = {k: (s if v == d else v) for k, v in moves.items()}", "pass"),
    ("if r != er)", "if True)"),
    ('self.o(f"jbe {ok}")', 'self.o(f"ja {ok}")'),
    ('y = "xmm5"', "pass"),
    ("{b.w - 1}", "{b.w}"),
    ('x, y, cc = y, x, {"lt": "gt", "le": "ge"}[cc]', 'cc = {"lt": "gt", "le": "ge"}[cc]'),
    ("movsxd' if w == 32 else 'movsx'} {self.r(d)}, {self.m", "movsx' if w == 32 else 'movzx'} {self.r(d)}, {self.m"),
    ("'lock xadd' if", "'xadd' if"),
    ("for r in reversed(self.push):", "for r in self.push:"),
    ("self.locals_at = shadow + slots", "self.locals_at = shadow"),
    ('self.movi(SCR, p.value, False)', 'self.movi(SCR, p.value)'),
]
A64 = [
    ("if dst != src or w == 32:", "if dst != src:"),
    ('ltu="lo", leu="ls"', 'ltu="lo", leu="lo"'),
    ('lt="mi", le="ls"', 'lt="lt", le="le"'),
    ("moves = {k: (SCR if v == s else v) for k, v in moves.items()}", "moves.popitem()"),
    ("if disp == 0 and m.scale in (1, size)", "if m.scale in (1, size)"),
    ('self.o(f"msub', 'self.o(f"madd'),
    ("p ^ 0xFFFF", "p"),
    ("-4096 < v < 0", "v < 4096"),
    ('qo = self.ro(p, 64, SCR), self.ro(q, 64, SCR2)', 'qo = self.ro(p, 64, SCR), self.ro(q, 64, SCR)'),
    ("i, off = i + 2, off + 16", "i, off = i + 2, off + 8"),
    ("32 if k[0] == 'u' else 64", "64 if k[0] == 'u' else 32"),
    ('self.o(f"cbnz w12, {again}")\n        self.mov', 'pass\n        self.mov'),
    (").count(\"1\") == 1", ").count(\"1\") <= 2"),
    ("disp % size == 0 and 0 <= disp", "0 <= disp"),
]


def main():
    target = sys.argv[1]
    name, muts = ("x64.py", X64) if target.endswith("x64") else ("a64.py", A64)
    path = os.path.join(ROOT, "tools", "sasmc", name)
    with open(path, encoding="utf-8") as h:
        good = h.read()
    shutil.copy(path, path + ".orig")
    missed = 0
    try:
        for i, (old, new) in enumerate(muts):
            assert good.count(old) >= 1, f"đột biến {i} không còn khớp: {old}"
            with open(path, "w", encoding="utf-8", newline="\n") as h:
                h.write(good.replace(old, new))
            r = subprocess.run(["bash", "build.sh", target, "test"], cwd=ROOT, capture_output=True, text=True)
            last = (r.stderr + r.stdout).strip().split("\n")[-1][:110]
            missed += r.returncode == 0
            print(f"{'BỎ LỌT ' if r.returncode == 0 else 'bắt được'} {i:2}: {old[:50]!r}  ← {last}", flush=True)
    finally:
        shutil.move(path + ".orig", path)
    print(f"{len(muts) - missed}/{len(muts)} đột biến bị phát hiện")
    return missed != 0


if __name__ == "__main__":
    sys.exit(main())
