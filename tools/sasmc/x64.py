"""Backend x86-64 (mức v2). r11 và xmm5 dành riêng cho trình dịch."""
from .common import Emitter
from .ir import Imm, Ins, LabelDef, Mem, Reg, Sym

WIN = dict(a0="rcx", a1="rdx", a2="r8", a3="r9")
SYSV = dict(a0="rdi", a1="rsi", a2="rdx", a3="rcx")
COMMON = dict(t0="rax", t1="r10", s0="rbx", s1="rbp", s2="r12", s3="r13", s4="r14", s5="r15",
              v0="xmm0", v1="xmm1", v2="xmm2", v3="xmm3", v4="xmm4")
R32 = {"rax": "eax", "rbx": "ebx", "rcx": "ecx", "rdx": "edx", "rsi": "esi", "rdi": "edi", "rbp": "ebp"}
CCX = dict(eq="e", ne="ne", ltu="b", leu="be", gtu="a", geu="ae", lt="l", le="le", gt="g", ge="ge")
NEG = dict(eq="ne", ne="eq", ltu="geu", leu="gtu", gtu="leu", geu="ltu", lt="ge", le="gt", gt="le", ge="lt")
SIZE = {8: "byte", 16: "word", 32: "dword", 64: "qword"}
SCR = "r11"


def sub(r, w):
    if w == 64:
        return r
    if r in R32:
        e = R32[r]
        if w == 32:
            return e
        if w == 16:
            return e[1:]
        return e[1] + "l" if e[2] == "x" else e[1:] + "l"
    return r + {32: "d", 16: "w", 8: "b"}[w]


def needs_slots(ins):
    """Lệnh phải mượn rax/rcx/rdx nên cần chỗ cất trên stack."""
    return ins.op in ("div", "rem", "mulhi") or ins.op == "atomic" and ins.mods[0] == "cas" or \
        ins.op in ("shl", "shr", "sar", "ror") and isinstance(ins.args[2], Reg)


class X64(Emitter):
    def __init__(self, target, unit):
        super().__init__(target, unit)
        self.map = dict(COMMON, **(WIN if target.win else SYSV))

    def generate(self):
        self.raw(".intel_syntax noprefix")
        for f in self.unit.funcs:
            self.func(f)
        return self.finish()

    # ---- frame
    def func(self, f):
        t, self.f = self.t, f
        ins = [b for b in f.body if isinstance(b, Ins)]
        calls = any(b.op in ("call", "callf") for b in ins)
        slots = 16 if any(needs_slots(b) for b in ins) else 0
        shadow = 32 if t.win and calls else 0
        self.slot = shadow                              # [rsp+slot], [rsp+slot+8]
        self.locals_at = shadow + slots
        size = self.locals_at + f.locals_size
        self.push = [self.map[s] for s in f.saves]
        if size or calls or self.push:                  # rsp chia 16 dư 8 lúc vào hàm
            if (size + 8 * len(self.push)) % 16 != 8:
                size += 8
        self.size = size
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
        for r in self.push:
            self.o(f"push {r}")
            self.o(f".seh_pushreg {r}" if t.win else ".cfi_adjust_cfa_offset 8")
            if not t.win:
                self.o(f".cfi_rel_offset {r}, 0")
        if size:
            self.o(f"sub rsp, {size}")
            self.o(f".seh_stackalloc {size}" if t.win else f".cfi_adjust_cfa_offset {size}")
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

    def leave(self):
        cfi = not self.t.win
        if cfi and (self.size or self.push):
            self.o(".cfi_remember_state")
        # Dùng độ lệch tuyệt đối: clang 14 không khôi phục độ lệch sau .cfi_restore_state
        # nên .cfi_adjust_cfa_offset sai từ điểm ret thứ hai.
        cfa = 8 + 8 * len(self.push)
        if self.size:
            self.o(f"add rsp, {self.size}")
            if cfi:
                self.o(f".cfi_def_cfa_offset {cfa}")
        for r in reversed(self.push):
            self.o(f"pop {r}")
            if cfi:
                cfa -= 8
                self.o(f".cfi_def_cfa_offset {cfa}")
                self.o(f".cfi_restore {r}")

    def left(self):
        if not self.t.win and (self.size or self.push):
            self.o(".cfi_restore_state")

    # ---- toán hạng
    def r(self, a, w=64):
        return sub(self.map[a.name if isinstance(a, Reg) else a], w)

    def m(self, a, w=None):
        if a.local:
            s, disp = "rsp", a.disp + self.locals_at + self.f.locals[a.base][0]
        else:
            s, disp = self.map[a.base], a.disp
        if a.index:
            s += f" + {self.map[a.index]}*{a.scale}"
        if disp:
            s += f" + {disp}" if disp > 0 else f" - {-disp}"
        return (SIZE[w] + " ptr " if w else "") + f"[{s}]"

    @staticmethod
    def norm(v, w):
        if w == 32:
            v &= 0xFFFFFFFF
            return v - (1 << 32) if v >> 31 else v
        return v

    def movi(self, dst, v, flags_free=True):
        """Nạp hằng vào thanh ghi 64-bit. xor nhanh hơn nhưng phá cờ."""
        v &= (1 << 64) - 1
        if v == 0 and flags_free:
            self.o(f"xor {sub(dst, 32)}, {sub(dst, 32)}")
        elif v < 1 << 32:
            self.o(f"mov {sub(dst, 32)}, {v}")
        elif v >= (1 << 64) - (1 << 31):
            self.o(f"mov {dst}, {v - (1 << 64)}")
        else:
            self.o(f"movabs {dst}, {v}")

    def mov(self, dst, src, w=64):
        if dst != src or w == 32:                       # mov 32-bit còn xoá nửa cao
            self.o(f"mov {sub(dst, w)}, {sub(src, w)}")

    def ri(self, a, w=64, scratch=SCR):
        """Toán hạng dạng thanh ghi hoặc imm32; hằng lớn nạp vào scratch."""
        if isinstance(a, Reg):
            return self.r(a, w)
        v = self.norm(a.value, w)
        if -(1 << 31) <= v < 1 << 31:
            return str(v)
        self.movi(scratch, v)
        return scratch

    def load_any(self, dst, a, w=64):
        if isinstance(a, Imm):
            self.movi(dst, a.value & 0xFFFFFFFF if w == 32 else a.value)
        else:
            self.mov(dst, self.r(a), w)

    # ---- số nguyên
    def i_mov(self, b):
        d, a = b.args
        self.load_any(self.r(d), a, b.w)

    def alu(self, op, b, commutes):
        d, x, y = b.args
        w, dr, xr = b.w, self.r(b.args[0]), self.r(b.args[1])
        if isinstance(y, Reg) and self.r(y) == dr and xr != dr:
            if commutes:
                self.o(f"{op} {sub(dr, w)}, {sub(xr, w)}")
            else:
                self.mov(SCR, dr)
                self.mov(dr, xr, w)
                self.o(f"{op} {sub(dr, w)}, {sub(SCR, w)}")
            return
        yo = self.ri(y, w)
        if xr != dr:
            self.mov(dr, xr, w)
        self.o(f"{op} {sub(dr, w)}, {yo}")

    def i_add(self, b):
        d, x, y = b.args
        if d != x and d != y:                           # lea khỏi cần mov
            if isinstance(y, Reg):
                self.o(f"lea {self.r(d, b.w)}, [{self.r(x)} + {self.r(y)}]")
                return
            v = self.norm(y.value, b.w)
            if -(1 << 31) <= v < 1 << 31:
                self.o(f"lea {self.r(d, b.w)}, [{self.r(x)} {'-' if v < 0 else '+'} {abs(v)}]")
                return
        self.alu("add", b, True)

    def i_sub(self, b):
        self.alu("sub", b, False)

    def i_and(self, b):
        self.alu("and", b, True)

    def i_or(self, b):
        self.alu("or", b, True)

    def i_xor(self, b):
        self.alu("xor", b, True)

    def i_mul(self, b):
        d, x, y = b.args
        if isinstance(y, Imm) and -(1 << 31) <= self.norm(y.value, b.w) < 1 << 31:
            self.o(f"imul {self.r(d, b.w)}, {self.r(x, b.w)}, {self.norm(y.value, b.w)}")
        else:
            self.alu("imul", b, True)

    def save(self, reg, i):
        self.o(f"mov [rsp + {self.slot + 8 * i}], {reg}")

    def restore(self, reg, i):
        self.o(f"mov {reg}, [rsp + {self.slot + 8 * i}]")

    def shift(self, op, b):
        d, x, y = b.args
        w, dr = b.w, self.r(d)
        if isinstance(y, Imm):
            if dr != self.r(x) or w == 32:
                self.mov(dr, self.r(x), w)
            if y.value:
                self.o(f"{op} {sub(dr, w)}, {y.value}")
            return
        self.mov(SCR, self.r(x), w)
        if self.r(y) == "rcx":
            self.o(f"{op} {sub(SCR, w)}, cl")
        else:
            self.save("rcx", 0)
            self.mov("rcx", self.r(y))
            self.o(f"{op} {sub(SCR, w)}, cl")
            self.restore("rcx", 0)
        self.mov(dr, SCR)

    def i_shl(self, b):
        self.shift("shl", b)

    def i_shr(self, b):
        self.shift("shr", b)

    def i_sar(self, b):
        self.shift("sar", b)

    def i_ror(self, b):
        self.shift("ror", b)

    def unary(self, op, b):
        d, x = b.args
        self.mov(self.r(d), self.r(x), b.w)
        self.o(f"{op} {self.r(d, b.w)}")

    def i_neg(self, b):
        self.unary("neg", b)

    def i_not(self, b):
        self.unary("not", b)

    def i_bswap(self, b):
        self.unary("bswap", b)

    def i_popcnt(self, b):
        self.o(f"popcnt {self.r(b.args[0], b.w)}, {self.r(b.args[1], b.w)}")

    def i_ctz(self, b):                                 # định nghĩa: ctz(0) = độ rộng
        d, x = (self.r(a, b.w) for a in b.args)
        done, zero = self.fresh(), self.fresh()
        self.o(f"test {x}, {x}")
        self.o(f"jz {zero}")
        self.o(f"bsf {d}, {x}")
        self.o(f"jmp {done}")
        self.raw(zero + ":")
        self.o(f"mov {sub(self.r(b.args[0]), 32)}, {b.w}")
        self.raw(done + ":")

    def i_clz(self, b):
        d, x = (self.r(a, b.w) for a in b.args)
        done, zero = self.fresh(), self.fresh()
        self.o(f"test {x}, {x}")
        self.o(f"jz {zero}")
        self.o(f"bsr {d}, {x}")
        self.o(f"xor {sub(self.r(b.args[0]), 32)}, {b.w - 1}")
        self.o(f"jmp {done}")
        self.raw(zero + ":")
        self.o(f"mov {sub(self.r(b.args[0]), 32)}, {b.w}")
        self.raw(done + ":")

    def i_sext(self, b):
        w, (d, x) = int(b.mods[0]), b.args
        self.o(f"{'movsxd' if w == 32 else 'movsx'} {self.r(d)}, {self.r(x, w)}")

    def i_zext(self, b):
        w, (d, x) = int(b.mods[0]), b.args
        if w == 32:
            self.o(f"mov {self.r(d, 32)}, {self.r(x, 32)}")
        else:
            self.o(f"movzx {self.r(d, 32)}, {self.r(x, w)}")

    def divide(self, b, want_rem):
        d, x, y = b.args
        w, dr = b.w, self.r(d)
        self.load_any(SCR, y, w)                        # trước khi phá rax, rdx
        for i, reg in enumerate(("rax", "rdx")):
            if dr != reg:
                self.save(reg, i)
        self.mov("rax", self.r(x), w)
        ax, dx, sc = sub("rax", w), sub("rdx", w), sub(SCR, w)
        res = "rdx" if want_rem else "rax"
        done = self.fresh()
        if b.mods[0] == "s":                            # MIN / -1 gây trap trên x86
            normal = self.fresh()
            self.o(f"cmp {sc}, -1")
            self.o(f"jne {normal}")
            self.o(f"neg {ax}")
            self.o("xor edx, edx")
            self.o(f"jmp {done}")
            self.raw(normal + ":")
            self.o("cqo" if w == 64 else "cdq")
            self.o(f"idiv {sc}")
        else:
            self.o("xor edx, edx")
            self.o(f"div {sc}")
        self.raw(done + ":")
        self.mov(SCR, res)
        for i, reg in enumerate(("rax", "rdx")):
            if dr != reg:
                self.restore(reg, i)
        self.mov(dr, SCR)

    def i_div(self, b):
        self.divide(b, False)

    def i_rem(self, b):
        self.divide(b, True)

    def i_mulhi(self, b):
        d, x, y = b.args
        dr = self.r(d)
        self.load_any(SCR, y)
        for i, reg in enumerate(("rax", "rdx")):
            if dr != reg:
                self.save(reg, i)
        self.mov("rax", self.r(x))
        self.o(("mul " if b.mods[0] == "u" else "imul ") + SCR)
        self.mov(SCR, "rdx")
        for i, reg in enumerate(("rax", "rdx")):
            if dr != reg:
                self.restore(reg, i)
        self.mov(dr, SCR)

    # ---- bộ nhớ
    def i_ld(self, b):
        d, m = b.args
        k = b.mods[0]
        if k == "64":
            self.o(f"mov {self.r(d)}, {self.m(m)}")
        elif k == "u32":
            self.o(f"mov {self.r(d, 32)}, {self.m(m)}")
        elif k[0] == "u":
            self.o(f"movzx {self.r(d, 32)}, {self.m(m, int(k[1:]))}")
        else:
            w = int(k[1:])
            self.o(f"{'movsxd' if w == 32 else 'movsx'} {self.r(d)}, {self.m(m, w)}")

    def store(self, m, v, w):
        if isinstance(v, Reg):
            self.o(f"mov {self.m(m, w)}, {self.r(v, w)}")
            return
        x = v.value & ((1 << w) - 1)
        if w == 64 and not -(1 << 31) <= v.value < 1 << 31:
            self.movi(SCR, v.value)
            self.o(f"mov {self.m(m, w)}, {SCR}")
        else:
            self.o(f"mov {self.m(m, w)}, {v.value if w == 64 else x}")

    def i_st(self, b):
        self.store(b.args[0], b.args[1], int(b.mods[0]))

    def i_lea(self, b):
        d, x = b.args
        if isinstance(x, Sym):
            self.o(f"lea {self.r(d)}, [rip + {self.t.sym(x.name)}]")
        else:
            self.o(f"lea {self.r(d)}, {self.m(x)}")

    # ---- rẽ nhánh
    def cmp(self, x, y, w, cc=None):
        if y == Imm(0) and cc in ("eq", "ne", "lt", "ge"):
            self.o(f"test {self.r(x, w)}, {self.r(x, w)}")
        else:
            self.o(f"cmp {self.r(x, w)}, {self.ri(y, w)}")

    def i_br(self, b):
        x, y, l = b.args
        cc = b.mods[0]
        self.cmp(x, y, b.w, cc)
        self.o(f"j{CCX[cc]} {self.t.lab(self.f.name, l.name)}")

    def i_jmp(self, b):
        self.o(f"jmp {self.t.lab(self.f.name, b.args[0].name)}")

    def i_set(self, b):
        d, x, y = b.args
        self.cmp(x, y, b.w, b.mods[0])
        self.o(f"set{CCX[b.mods[0]]} {self.r(d, 8)}")
        self.o(f"movzx {self.r(d, 32)}, {self.r(d, 8)}")

    def i_sel(self, b):
        d, x, y, p, q = b.args                          # d = (x cc y) ? p : q
        cc, dr = b.mods[0], self.r(d)
        self.cmp(x, y, b.w, cc)
        if isinstance(p, Imm):
            p, q, cc = q, p, NEG[cc]
        if isinstance(p, Imm):                          # hai hằng; mov không phá cờ
            self.movi(SCR, p.value, False)
            self.movi(dr, q.value, False)
            self.o(f"cmov{CCX[cc]} {dr}, {SCR}")
            return
        if isinstance(q, Imm):
            self.movi(SCR, q.value, False)
        elif self.r(q) == dr:
            self.o(f"cmov{CCX[cc]} {dr}, {self.r(p)}")
            return
        else:
            self.mov(SCR, self.r(q))
        self.o(f"cmov{CCX[cc]} {SCR}, {self.r(p)}")
        self.mov(dr, SCR)

    # ---- gọi hàm
    def setup_call(self, target, args):
        if isinstance(target, Reg):
            self.mov(SCR, self.r(target))
        elif isinstance(target, Mem):
            self.o(f"mov {SCR}, {self.m(target)}")
        moves = {}
        for i, a in enumerate(args):
            dst = self.map[f"a{i}"]
            if isinstance(a, Reg) and self.r(a) != dst:
                moves[dst] = self.r(a)
        while moves:                                    # gán song song
            free = [d for d in moves if d not in moves.values()]
            if free:
                self.o(f"mov {free[0]}, {moves.pop(free[0])}")
            else:                                       # còn lại toàn vòng kín
                d, s = next(iter(moves.items()))
                self.o(f"xchg {d}, {s}")
                del moves[d]
                # giá trị cũ của d giờ nằm ở s
                moves = {k: (s if v == d else v) for k, v in moves.items()}
                moves = {k: v for k, v in moves.items() if k != v}
        for i, a in enumerate(args):
            if isinstance(a, Imm):
                self.movi(self.map[f"a{i}"], a.value)
        if isinstance(target, Sym):
            s = self.t.sym(target.name)
            return s + "@PLT" if self.t.elf and target.name in self.unit.externs else s
        return SCR

    def i_call(self, b):
        self.o(f"call {self.setup_call(b.args[1], b.args[2:])}")
        if b.args[0] is not None:
            self.mov(self.r(b.args[0]), "rax")

    def i_callf(self, b):
        self.o(f"call {self.setup_call(b.args[1], b.args[2:])}")
        if b.args[0] is not None and self.r(b.args[0]) != "xmm0":
            self.o(f"movapd {self.r(b.args[0])}, xmm0")

    def i_tail(self, b):
        t = self.setup_call(b.args[0], b.args[1:])
        self.leave()
        self.o(f"{'rex64 ' if t == SCR and self.t.win and (self.size or self.push) else ''}jmp {t}")
        self.left()

    def i_ret(self, b):
        if b.args:
            self.load_any("rax", b.args[0])
        self.leave()
        self.o("ret")
        self.left()

    def i_fret(self, b):
        if self.r(b.args[0]) != "xmm0":
            self.o(f"movapd xmm0, {self.r(b.args[0])}")
        self.leave()
        self.o("ret")
        self.left()

    # ---- atomic. x86 là TSO: ld/st thường đã là acquire/release
    def i_atomic(self, b):
        kind, _, order = b.mods
        w = b.w
        if kind == "ld":
            self.o(f"mov {self.r(b.args[0], w)}, {self.m(b.args[1])}")
        elif kind == "st":
            if order == "seqcst":
                self.load_any(SCR, b.args[1], w)
                self.o(f"xchg {self.m(b.args[0], w)}, {sub(SCR, w)}")
            else:
                self.store(b.args[0], b.args[1], w)
        elif kind in ("add", "xchg"):
            d, m, v = b.args
            self.load_any(SCR, v, w)
            self.o(f"{'lock xadd' if kind == 'add' else 'xchg'} {self.m(m, w)}, {sub(SCR, w)}")
            self.mov(self.r(d), SCR)
        else:
            d, m, exp, new = b.args
            er = self.r(exp) if isinstance(exp, Reg) else None
            nr = self.r(new) if isinstance(new, Reg) else None
            self.o(f"lea {SCR}, {self.m(m)}")
            self.save("rax", 0)
            borrowed = None
            if nr is None or nr == "rax":               # rax phải chứa giá trị kỳ vọng
                borrowed = next(r for r in ("rdx", "rcx", "r8") if r != er)
                self.save(borrowed, 1)
                self.load_any(borrowed, new, w)
                nr = borrowed
            self.load_any("rax", exp, w)
            self.o(f"lock cmpxchg {SIZE[w]} ptr [{SCR}], {sub(nr, w)}")
            self.mov(SCR, "rax", w)
            self.restore("rax", 0)
            if borrowed:
                self.restore(borrowed, 1)
            self.mov(self.r(d), SCR)

    def i_fence(self, b):
        self.o("mfence")

    # ---- số thực
    def i_fld(self, b):
        self.o(f"movsd {self.r(b.args[0])}, {self.m(b.args[1], 64)}")

    def i_fst(self, b):
        self.o(f"movsd {self.m(b.args[0], 64)}, {self.r(b.args[1])}")

    def i_fmov(self, b):
        if b.args[0] != b.args[1]:
            self.o(f"movapd {self.r(b.args[0])}, {self.r(b.args[1])}")

    def i_fsqrt(self, b):
        self.o(f"sqrtsd {self.r(b.args[0])}, {self.r(b.args[1])}")

    def falu(self, op, b):
        d, x, y = (self.r(a) for a in b.args)
        if d == y and d != x:
            self.o(f"movapd xmm5, {y}")
            y = "xmm5"
        if d != x:
            self.o(f"movapd {d}, {x}")
        self.o(f"{op} {d}, {y}")

    def i_fadd(self, b):
        self.falu("addsd", b)

    def i_fsub(self, b):
        self.falu("subsd", b)

    def i_fmul(self, b):
        self.falu("mulsd", b)

    def i_fdiv(self, b):
        self.falu("divsd", b)

    def i_fbr(self, b):
        x, y = self.r(b.args[0]), self.r(b.args[1])
        l, cc = self.t.lab(self.f.name, b.args[2].name), b.mods[0]
        if cc in ("lt", "le"):                          # đảo để NaN cho kết quả sai
            x, y, cc = y, x, {"lt": "gt", "le": "ge"}[cc]
        self.o(f"ucomisd {x}, {y}")
        if cc == "eq":
            skip = self.fresh()
            self.o(f"jp {skip}")
            self.o(f"je {l}")
            self.raw(skip + ":")
        elif cc == "ne":
            self.o(f"jp {l}")
            self.o(f"jne {l}")
        else:
            self.o({"gt": "ja", "ge": "jae", "un": "jp", "ord": "jnp"}[cc] + " " + l)

    def i_i2f(self, b):
        d = self.r(b.args[0])
        self.o(f"xorps {d}, {d}")                       # cắt phụ thuộc giả
        self.o(f"cvtsi2sd {d}, {self.r(b.args[1])}")

    def i_f2i(self, b):                                 # cắt phần lẻ, bão hoà, NaN → 0
        d, x = self.r(b.args[0]), self.r(b.args[1])
        ok, num = self.fresh(), self.fresh()
        self.o(f"cvttsd2si {SCR}, {x}")
        self.o(f"cmp {SCR}, 1")                         # tràn chỉ khi bằng INT64_MIN
        self.o(f"jno {ok}")
        self.o(f"ucomisd {x}, {x}")
        self.o(f"jnp {num}")
        self.o(f"xor r11d, r11d")
        self.o(f"jmp {ok}")
        self.raw(num + ":")
        self.o("xorps xmm5, xmm5")
        self.o(f"ucomisd {x}, xmm5")
        self.o(f"jbe {ok}")
        self.o(f"movabs {SCR}, {(1 << 63) - 1}")
        self.raw(ok + ":")
        self.mov(d, SCR)

    def i_fbits(self, b):
        self.o(f"movq {self.r(b.args[0])}, {self.r(b.args[1])}")

    def i_bitsf(self, b):
        self.o(f"movq {self.r(b.args[0])}, {self.r(b.args[1])}")
