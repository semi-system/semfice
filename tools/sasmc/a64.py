"""Backend AArch64 (ARMv8.0). x11-x17 và v16+ dành riêng cho trình dịch."""
from .common import Emitter
from .ir import Imm, Ins, LabelDef, Mem, Reg, Sym

MAP = dict(a0="x0", a1="x1", a2="x2", a3="x3", t0="x9", t1="x10",
           s0="x19", s1="x20", s2="x21", s3="x22", s4="x23", s5="x24",
           v0="d0", v1="d1", v2="d2", v3="d3", v4="d4")
CCA = dict(eq="eq", ne="ne", ltu="lo", leu="ls", gtu="hi", geu="hs", lt="lt", le="le", gt="gt", ge="ge")
FCCA = dict(eq="eq", ne="ne", lt="mi", le="ls", gt="gt", ge="ge", un="vs", ord="vc")
ADDR, SCR, SCR2 = "x17", "x16", "x15"


def sub(r, w):
    return "w" + r[1:] if w == 32 and r[0] == "x" else r


def logical_imm(v, w):
    """Hằng mã hoá được cho and/orr/eor: mẫu lặp của một dải bit 1 quay vòng."""
    v &= (1 << w) - 1
    if v in (0, (1 << w) - 1):
        return False
    size = w
    while size > 2:
        half = size // 2
        if v & ((1 << half) - 1) != (v >> half) & ((1 << half) - 1):
            break
        size = half
    e = v & ((1 << size) - 1)
    # dải bit 1 quay vòng ⇔ có đúng một chỗ chuyển 0→1
    return bin(e & ~((e << 1 | e >> (size - 1)) & ((1 << size) - 1))).count("1") == 1


class A64(Emitter):
    def generate(self):
        for f in self.unit.funcs:
            self.func(f)
        return self.finish()

    # ---- frame: [sp] biến cục bộ ... rồi x29, x30, s*
    def func(self, f):
        t, self.f = self.t, f
        calls = any(isinstance(b, Ins) and b.op in ("call", "callf") for b in f.body)
        self.saves = [MAP[s] for s in f.saves]
        self.frame = bool(calls or self.saves or f.locals_size)
        self.area = 16 + (8 * len(self.saves) + 15 & ~15)
        name = t.sym(f.name)
        self.o(".text")
        self.o(".p2align 4")
        self.visibility(f.name, f.pub, True)
        if t.win:
            for d in (f".def {name}", ".scl 2", ".type 32", ".endef", f".seh_proc {name}"):
                self.o(d)
        self.raw(f"{name}:")
        if not t.win:
            self.o(".cfi_startproc")
        if self.frame:
            self.o(f"stp x29, x30, [sp, #-{self.area}]!")
            if t.win:
                self.o(f".seh_save_fplr_x {self.area}")
            else:
                self.o(f".cfi_def_cfa_offset {self.area}")
                self.o(f".cfi_offset x29, -{self.area}")
                self.o(f".cfi_offset x30, -{self.area - 8}")
            for r, r2, off in self.pairs():
                self.o(f"stp {r}, {r2}, [sp, #{off}]" if r2 else f"str {r}, [sp, #{off}]")
                if t.win:
                    self.o(f".seh_save_regp {r}, {off}" if r2 else f".seh_save_reg {r}, {off}")
                else:
                    self.o(f".cfi_offset {r}, -{self.area - off}")
                    if r2:
                        self.o(f".cfi_offset {r2}, -{self.area - off - 8}")
            self.o("mov x29, sp")
            self.o(".seh_set_fp" if t.win else f".cfi_def_cfa x29, {self.area}")
            if f.locals_size:
                self.o(f"sub sp, sp, #{f.locals_size}")
                if t.win:
                    self.o(f".seh_stackalloc {f.locals_size}")
        if t.win:
            self.o(".seh_endprologue")
        for b in f.body:
            if isinstance(b, LabelDef):
                self.raw(t.lab(f.name, b.name) + ":")
            else:
                getattr(self, "i_" + b.op)(b)
        self.o(".seh_endproc" if t.win else ".cfi_endproc")
        if t.elf:
            self.o(f".size {name}, .-{name}")

    def pairs(self):
        """Ghép cặp theo số thanh ghi: unwind của Windows đòi cặp liền nhau."""
        regs = sorted(self.saves, key=lambda r: int(r[1:]))
        off, i, out = 16, 0, []
        while i < len(regs):
            if i + 1 < len(regs) and int(regs[i + 1][1:]) == int(regs[i][1:]) + 1:
                out.append((regs[i], regs[i + 1], off))
                i, off = i + 2, off + 16
            else:
                out.append((regs[i], None, off))
                i, off = i + 1, off + 8
        return out

    def leave(self):
        if not self.frame:
            return
        t = self.t
        self.o(".seh_startepilogue" if t.win else ".cfi_remember_state")
        if self.f.locals_size:
            self.o(f"add sp, sp, #{self.f.locals_size}")
            if t.win:
                self.o(f".seh_stackalloc {self.f.locals_size}")
        if not t.win:
            self.o(f".cfi_def_cfa sp, {self.area}")
        for r, r2, off in reversed(self.pairs()):
            self.o(f"ldp {r}, {r2}, [sp, #{off}]" if r2 else f"ldr {r}, [sp, #{off}]")
            if t.win:
                self.o(f".seh_save_regp {r}, {off}" if r2 else f".seh_save_reg {r}, {off}")
            else:
                self.o(f".cfi_restore {r}")
                if r2:
                    self.o(f".cfi_restore {r2}")
        self.o(f"ldp x29, x30, [sp], #{self.area}")
        if t.win:
            self.o(f".seh_save_fplr_x {self.area}")
            self.o(".seh_endepilogue")
        else:
            self.o(".cfi_restore x29")
            self.o(".cfi_restore x30")
            self.o(".cfi_def_cfa_offset 0")

    def left(self):
        if self.frame and not self.t.win:
            self.o(".cfi_restore_state")

    # ---- toán hạng
    def r(self, a, w=64):
        return sub(MAP[a.name if isinstance(a, Reg) else a], w)

    def movi(self, dst, v, w=64):
        v &= (1 << w) - 1
        d = sub(dst, w)
        parts = [(v >> s) & 0xFFFF for s in range(0, w, 16)]
        if v and logical_imm(v, w) and sum(p != 0 for p in parts) > 1:
            self.o(f"orr {d}, {'wzr' if w == 32 else 'xzr'}, #{v}")
            return
        inv = sum(p == 0xFFFF for p in parts) > sum(p == 0 for p in parts)
        skip = 0xFFFF if inv else 0
        todo = [(i, p) for i, p in enumerate(parts) if p != skip] or [(0, skip)]
        for k, (i, p) in enumerate(todo):
            if k:
                self.o(f"movk {d}, #{p}, lsl #{16 * i}")
            elif inv:
                self.o(f"movn {d}, #{p ^ 0xFFFF}, lsl #{16 * i}")
            else:
                self.o(f"movz {d}, #{p}, lsl #{16 * i}")

    def ro(self, a, w=64, scratch=SCR):
        """Toán hạng phải là thanh ghi; hằng 0 dùng xzr."""
        if isinstance(a, Reg):
            return self.r(a, w)
        if a.value & ((1 << w) - 1) == 0:
            return "wzr" if w == 32 else "xzr"
        self.movi(scratch, a.value, w)
        return sub(scratch, w)

    def mov(self, dst, src, w=64):
        if dst != src or w == 32:
            self.o(f"mov {sub(dst, w)}, {sub(src, w)}")

    def base(self, m):
        """(thanh ghi nền, độ dời) sau khi đổi biến cục bộ sang sp."""
        if m.local:
            return "sp", m.disp + self.f.locals[m.base][0]
        return MAP[m.base], m.disp

    def add_imm(self, dst, src, v):
        op, a = ("sub", -v) if v < 0 else ("add", v)
        if a < 4096:
            if a or dst != src:
                self.o(f"{op} {dst}, {src}, #{a}")
        elif a < 1 << 24:
            self.o(f"{op} {dst}, {src}, #{a >> 12}, lsl #12")
            if a & 4095:
                self.o(f"{op} {dst}, {dst}, #{a & 4095}")
        else:
            self.movi(SCR2, v)
            self.o(f"add {dst}, {src}, {SCR2}" + (", uxtx" if src == "sp" else ""))

    def addr(self, m, dst=ADDR):
        """Tính địa chỉ đầy đủ vào dst."""
        b, disp = self.base(m)
        if m.index:
            sh = {1: 0, 2: 1, 4: 2, 8: 3}[m.scale]
            ext = f"uxtx #{sh}" if b == "sp" else f"lsl #{sh}"
            self.o(f"add {ADDR}, {b}, {MAP[m.index]}, {ext}")
            b = ADDR
        self.add_imm(dst, b, disp)
        return dst

    def m(self, m, size):
        """Toán hạng địa chỉ hợp lệ cho một lần truy cập size byte."""
        b, disp = self.base(m)
        if m.index:
            if disp == 0 and m.scale in (1, size):
                sh = {1: 0, 2: 1, 4: 2, 8: 3}[m.scale]
                return f"[{b}, {MAP[m.index]}" + (f", lsl #{sh}]" if sh else "]")
            return f"[{self.addr(m)}]"
        if disp == 0:
            return f"[{b}]"
        if disp % size == 0 and 0 <= disp < 4096 * size or -256 <= disp < 256:
            return f"[{b}, #{disp}]"
        return f"[{self.addr(m)}]"

    # ---- số nguyên
    def i_mov(self, b):
        d, a = b.args
        if isinstance(a, Imm):
            self.movi(self.r(d), a.value, b.w)
        else:
            self.mov(self.r(d), self.r(a), b.w)

    def addsub(self, b, neg):
        d, x, y = b.args
        w = b.w
        if isinstance(y, Imm):
            v = y.value & ((1 << w) - 1)
            v = v - (1 << w) if v >> (w - 1) else v
            v = -v if neg else v
            op, a = ("sub", -v) if v < 0 else ("add", v)
            if a < 4096:
                self.o(f"{op} {self.r(d, w)}, {self.r(x, w)}, #{a}")
                return
            if a < 1 << 24 and a & 4095 == 0:
                self.o(f"{op} {self.r(d, w)}, {self.r(x, w)}, #{a >> 12}, lsl #12")
                return
        self.o(f"{'sub' if neg else 'add'} {self.r(d, w)}, {self.r(x, w)}, {self.ro(y, w)}")

    def i_add(self, b):
        self.addsub(b, False)

    def i_sub(self, b):
        self.addsub(b, True)

    def logic(self, op, b):
        d, x, y = b.args
        w = b.w
        if isinstance(y, Imm) and logical_imm(y.value, w):
            yo = f"#{y.value & ((1 << w) - 1)}"
        else:
            yo = self.ro(y, w)
        self.o(f"{op} {self.r(d, w)}, {self.r(x, w)}, {yo}")

    def i_and(self, b):
        self.logic("and", b)

    def i_or(self, b):
        self.logic("orr", b)

    def i_xor(self, b):
        self.logic("eor", b)

    def op3(self, op, b):
        d, x, y = b.args
        self.o(f"{op} {self.r(d, b.w)}, {self.r(x, b.w)}, {self.ro(y, b.w)}")

    def i_mul(self, b):
        self.op3("mul", b)

    def i_mulhi(self, b):
        self.op3("umulh" if b.mods[0] == "u" else "smulh", b)

    def shift(self, op, b):
        d, x, y = b.args
        yo = f"#{y.value}" if isinstance(y, Imm) else self.r(y, b.w)
        self.o(f"{op} {self.r(d, b.w)}, {self.r(x, b.w)}, {yo}")

    def i_shl(self, b):
        self.shift("lsl", b)

    def i_shr(self, b):
        self.shift("lsr", b)

    def i_sar(self, b):
        self.shift("asr", b)

    def i_ror(self, b):
        self.shift("ror", b)

    def i_div(self, b):
        self.op3("udiv" if b.mods[0] == "u" else "sdiv", b)

    def i_rem(self, b):
        d, x, y = b.args
        w, yo = b.w, self.ro(b.args[2], b.w)
        q = sub(SCR2, w)
        self.o(f"{'udiv' if b.mods[0] == 'u' else 'sdiv'} {q}, {self.r(x, w)}, {yo}")
        self.o(f"msub {self.r(d, w)}, {q}, {yo}, {self.r(x, w)}")

    def op2(self, op, b):
        self.o(f"{op} {self.r(b.args[0], b.w)}, {self.r(b.args[1], b.w)}")

    def i_neg(self, b):
        self.op2("neg", b)

    def i_not(self, b):
        self.op2("mvn", b)

    def i_bswap(self, b):
        self.op2("rev", b)

    def i_clz(self, b):
        self.op2("clz", b)

    def i_ctz(self, b):
        s = sub(SCR, b.w)
        self.o(f"rbit {s}, {self.r(b.args[1], b.w)}")
        self.o(f"clz {self.r(b.args[0], b.w)}, {s}")

    def i_popcnt(self, b):
        self.o(f"fmov {'s16' if b.w == 32 else 'd16'}, {self.r(b.args[1], b.w)}")
        self.o("cnt v16.8b, v16.8b")
        self.o("addv b16, v16.8b")
        self.o(f"fmov {self.r(b.args[0], 32)}, s16")

    def i_sext(self, b):
        self.o(f"sxt{ {'8': 'b', '16': 'h', '32': 'w'}[b.mods[0]] } {self.r(b.args[0])}, {self.r(b.args[1], 32)}")

    def i_zext(self, b):
        d, x = self.r(b.args[0], 32), self.r(b.args[1], 32)
        self.o(f"mov {d}, {x}" if b.mods[0] == "32" else f"uxt{'b' if b.mods[0] == '8' else 'h'} {d}, {x}")

    # ---- bộ nhớ
    def i_ld(self, b):
        d, m = b.args
        k = b.mods[0]
        size = {"8": 1, "16": 2, "32": 4, "64": 8}[k.lstrip("us")]
        op = {"64": "ldr", "u32": "ldr", "u16": "ldrh", "u8": "ldrb",
              "s32": "ldrsw", "s16": "ldrsh", "s8": "ldrsb"}[k]
        self.o(f"{op} {self.r(d, 32 if k[0] == 'u' else 64)}, {self.m(m, size)}")

    def i_st(self, b):
        m, v = b.args
        w = int(b.mods[0])
        if isinstance(v, Imm):
            v = Imm(v.value & ((1 << w) - 1))
        reg = self.ro(v, 64 if w == 64 else 32)
        self.o(f"{ {8: 'strb', 16: 'strh', 32: 'str', 64: 'str'}[w] } {reg}, {self.m(m, w // 8)}")

    def i_lea(self, b):
        d, x = b.args
        if not isinstance(x, Sym):
            self.addr(x, self.r(d))
            return
        s, r = self.t.sym(x.name), self.r(d)
        if self.t.mac:
            self.o(f"adrp {r}, {s}@PAGE")
            self.o(f"add {r}, {r}, {s}@PAGEOFF")
        else:
            self.o(f"adrp {r}, {s}")
            self.o(f"add {r}, {r}, :lo12:{s}")

    # ---- rẽ nhánh
    def cmp(self, x, y, w):
        if isinstance(y, Imm):
            v = y.value & ((1 << w) - 1)
            v = v - (1 << w) if v >> (w - 1) else v
            if 0 <= v < 4096:
                self.o(f"cmp {self.r(x, w)}, #{v}")
                return
            if -4096 < v < 0:
                self.o(f"cmn {self.r(x, w)}, #{-v}")
                return
        self.o(f"cmp {self.r(x, w)}, {self.ro(y, w)}")

    def i_br(self, b):
        x, y, l = b.args
        cc, lab = b.mods[0], self.t.lab(self.f.name, l.name)
        if y == Imm(0) and cc in ("eq", "ne"):
            self.o(f"cb{'z' if cc == 'eq' else 'nz'} {self.r(x, b.w)}, {lab}")
            return
        self.cmp(x, y, b.w)
        self.o(f"b.{CCA[cc]} {lab}")

    def i_jmp(self, b):
        self.o(f"b {self.t.lab(self.f.name, b.args[0].name)}")

    def i_set(self, b):
        d, x, y = b.args
        self.cmp(x, y, b.w)
        self.o(f"cset {self.r(d, 32)}, {CCA[b.mods[0]]}")

    def i_sel(self, b):
        d, x, y, p, q = b.args
        self.cmp(x, y, b.w)
        po, qo = self.ro(p, 64, SCR), self.ro(q, 64, SCR2)
        self.o(f"csel {self.r(d)}, {po}, {qo}, {CCA[b.mods[0]]}")

    # ---- gọi hàm
    def setup_call(self, target, args):
        if isinstance(target, Reg):
            self.mov(ADDR, self.r(target))
        elif isinstance(target, Mem):
            self.o(f"ldr {ADDR}, {self.m(target, 8)}")
        moves = {f"x{i}": self.r(a) for i, a in enumerate(args)
                 if isinstance(a, Reg) and self.r(a) != f"x{i}"}
        while moves:
            free = [d for d in moves if d not in moves.values()]
            if free:
                self.o(f"mov {free[0]}, {moves.pop(free[0])}")
            else:
                s = next(iter(moves.values()))
                self.o(f"mov {SCR}, {s}")
                moves = {k: (SCR if v == s else v) for k, v in moves.items()}
        for i, a in enumerate(args):
            if isinstance(a, Imm):
                self.movi(f"x{i}", a.value)
        return self.t.sym(target.name) if isinstance(target, Sym) else None

    def i_call(self, b):
        s = self.setup_call(b.args[1], b.args[2:])
        self.o(f"bl {s}" if s else f"blr {ADDR}")
        if b.args[0] is not None:
            self.mov(self.r(b.args[0]), "x0")

    def i_callf(self, b):
        s = self.setup_call(b.args[1], b.args[2:])
        self.o(f"bl {s}" if s else f"blr {ADDR}")
        if b.args[0] is not None and self.r(b.args[0]) != "d0":
            self.o(f"fmov {self.r(b.args[0])}, d0")

    def i_tail(self, b):
        s = self.setup_call(b.args[0], b.args[1:])
        self.leave()
        self.o(f"b {s}" if s else f"br {ADDR}")
        self.left()

    def i_ret(self, b):
        if b.args:
            if isinstance(b.args[0], Imm):
                self.movi("x0", b.args[0].value)
            else:
                self.mov("x0", self.r(b.args[0]))
        self.leave()
        self.o("ret")
        self.left()

    def i_fret(self, b):
        if self.r(b.args[0]) != "d0":
            self.o(f"fmov d0, {self.r(b.args[0])}")
        self.leave()
        self.o("ret")
        self.left()

    # ---- atomic: LL/SC vì mức cơ sở ARMv8.0 chưa có LSE
    def i_atomic(self, b):
        kind, _, order = b.mods
        w = b.w
        acq = order in ("acquire", "acqrel", "seqcst")
        rel = order in ("release", "acqrel", "seqcst")
        if kind == "ld":
            a = self.addr(b.args[1])
            self.o(f"{'ldar' if acq else 'ldr'} {self.r(b.args[0], w)}, [{a}]")
            return
        if kind == "st":
            v = self.ro(b.args[1], w)
            a = self.addr(b.args[0])
            self.o(f"{'stlr' if rel else 'str'} {v}, [{a}]")
            return
        ld, st = "ldaxr" if acq else "ldxr", "stlxr" if rel else "stxr"
        a = self.addr(b.args[1])
        old, new = sub("x14", w), sub("x13", w)
        again = self.fresh()
        if kind == "cas":
            exp, val = self.ro(b.args[2], w, "x16"), self.ro(b.args[3], w, "x13")
            fail, done = self.fresh(), self.fresh()
            self.raw(again + ":")
            self.o(f"{ld} {old}, [{a}]")
            self.o(f"cmp {old}, {exp}")
            self.o(f"b.ne {fail}")
            self.o(f"{st} w12, {val}, [{a}]")
            self.o(f"cbnz w12, {again}")
            self.o(f"b {done}")
            self.raw(fail + ":")
            self.o("clrex")
            self.raw(done + ":")
        else:
            v = self.ro(b.args[2], w, "x16")
            self.raw(again + ":")
            self.o(f"{ld} {old}, [{a}]")
            if kind == "add":
                self.o(f"add {new}, {old}, {v}")
                v = new
            self.o(f"{st} w12, {v}, [{a}]")
            self.o(f"cbnz w12, {again}")
        self.mov(self.r(b.args[0]), "x14")

    def i_fence(self, b):
        self.o("dmb ish")

    # ---- số thực
    def i_fld(self, b):
        self.o(f"ldr {self.r(b.args[0])}, {self.m(b.args[1], 8)}")

    def i_fst(self, b):
        self.o(f"str {self.r(b.args[1])}, {self.m(b.args[0], 8)}")

    def fop(self, op, b):
        self.o(f"{op} " + ", ".join(self.r(a) for a in b.args))

    def i_fmov(self, b):
        self.fop("fmov", b)

    def i_fsqrt(self, b):
        self.fop("fsqrt", b)

    def i_fadd(self, b):
        self.fop("fadd", b)

    def i_fsub(self, b):
        self.fop("fsub", b)

    def i_fmul(self, b):
        self.fop("fmul", b)

    def i_fdiv(self, b):
        self.fop("fdiv", b)

    def i_fbr(self, b):
        self.o(f"fcmp {self.r(b.args[0])}, {self.r(b.args[1])}")
        self.o(f"b.{FCCA[b.mods[0]]} {self.t.lab(self.f.name, b.args[2].name)}")

    def i_i2f(self, b):
        self.fop("scvtf", b)

    def i_f2i(self, b):
        self.fop("fcvtzs", b)

    def i_fbits(self, b):
        self.fop("fmov", b)

    def i_bitsf(self, b):
        self.fop("fmov", b)
