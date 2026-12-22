"""Dịch sasm sang asm GAS:  python3 -m sasmc --target linux-x64 vào.sasm -o ra.S"""
import argparse
import os
import sys

from .a64 import A64
from .check import check
from .common import Target
from .ir import Parser, SasmError
from .x64 import X64

TARGETS = [f"{o}-{a}" for o in ("linux", "win", "macos") for a in ("x64", "arm64")]


def compile_text(path, text, target_name, allow_if=False, reader=None):
    t = Target(target_name)
    unit = Parser(path, text, t.arch, t.os, allow_if, reader).unit
    check(unit)
    return (X64 if t.arch == "x64" else A64)(t, unit).generate()


def main():
    p = argparse.ArgumentParser(prog="sasmc")
    p.add_argument("source")
    p.add_argument("--target", required=True, choices=TARGETS)
    p.add_argument("-I", dest="inc", action="append", default=[])
    p.add_argument("-o", dest="out", required=True)
    a = p.parse_args()
    src = a.source.replace("\\", "/")

    def reader(line, name):
        for d in [os.path.dirname(src)] + a.inc:
            f = os.path.join(d, name)
            if os.path.isfile(f):
                with open(f, encoding="utf-8") as h:
                    return h.read()
        raise SasmError(line, f"không tìm thấy file include {name}")

    with open(a.source, encoding="utf-8") as h:
        text = h.read()
    try:
        out = compile_text(src, text, a.target, "core/pal/" in src, reader)
    except SasmError as e:
        sys.stderr.reconfigure(encoding="utf-8")
        gh = f"::error file={src},line={e.line}::" if os.environ.get("GITHUB_ACTIONS") else ""
        print(f"{gh}{src}:{e.line}: lỗi: {e}", file=sys.stderr)
        return 1
    with open(a.out, "w", encoding="utf-8", newline="\n") as h:
        h.write(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
