"""Phần dùng chung của hai backend: target, symbol, section dữ liệu."""


class Target:
    def __init__(self, name):
        self.name = name
        self.os, self.arch = name.split("-")
        self.arch = {"x64": "x64", "arm64": "a64"}[self.arch]
        self.win, self.mac, self.elf = (self.os == x for x in ("win", "macos", "linux"))

    def sym(self, s):
        return "_" + s if self.mac else s

    def lab(self, fn, s):
        return ("L" if self.mac else ".L") + f"{fn}__{s}"


class Emitter:
    def __init__(self, target, unit):
        self.t, self.unit = target, unit
        self.out = []
        self.uniq = 0

    def o(self, s):
        self.out.append("    " + s)

    def raw(self, s):
        self.out.append(s)

    def fresh(self):
        self.uniq += 1
        return self.t.lab(self.f.name, f"_{self.uniq}")

    def visibility(self, name, pub, func):
        t, s = self.t, self.t.sym(name)
        self.o(f".globl {s}")
        if not pub and not t.win:
            self.o((".private_extern " if t.mac else ".hidden ") + s)
        if t.elf:
            self.o(f".type {s}, " + ("%function" if func else "%object"))

    def datas(self):
        t = self.t
        size = {"u8": ".byte", "u16": ".short", "u32": ".long", "u64": ".quad", "ptr": ".quad"}
        for d in self.unit.datas:
            if d.kind == "bss":
                self.o(".bss" if not t.mac else ".section __DATA,__bss")
            elif d.kind == "data":
                self.o(".data")
            elif any(k == "ptr" for k, _ in d.items):   # cần relocation lúc nạp
                self.o('.section .rdata,"dr"' if t.win else ".section __DATA,__const" if t.mac
                       else '.section .data.rel.ro,"aw",%progbits')
            else:
                self.o('.section .rdata,"dr"' if t.win else ".section __TEXT,__const" if t.mac
                       else ".section .rodata")
            self.o(".p2align 4")
            self.visibility(d.name, d.pub, False)
            self.raw(f"{t.sym(d.name)}:")
            if d.kind == "bss":
                self.o(f".space {d.size}")
            for k, v in d.items:
                self.o(f"{size[k]} {t.sym(v) if k == 'ptr' else v}")

    def finish(self):
        self.datas()
        if self.t.elf:
            self.o('.section .note.GNU-stack,"",%progbits')
        return "\n".join(self.out) + "\n"
