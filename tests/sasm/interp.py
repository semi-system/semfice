"""Ngữ nghĩa tham chiếu của sasm. Viết độc lập với hai backend: khi asm chạy ra
kết quả khác ở đây thì một trong hai sai, và đặc tả ở docs/ABI.md §2 phân xử."""
import math
import struct

from sasmc.ir import Imm, Label, LabelDef, Reg

M64 = (1 << 64) - 1


def bits(x):
    return struct.unpack("<Q", struct.pack("<d", x))[0]


def dbl(b):
    return struct.unpack("<d", struct.pack("<Q", b))[0]


def signed(v, w):
    v &= (1 << w) - 1
    return v - (1 << w) if v >> (w - 1) else v


def compare(cc, x, y, w):
    if cc not in ("eq", "ne") and not cc.endswith("u"):
        x, y = signed(x, w), signed(y, w)
    else:
        x, y = x & ((1 << w) - 1), y & ((1 << w) - 1)
    return {"eq": x == y, "ne": x != y, "lt": x < y, "le": x <= y, "gt": x > y, "ge": x >= y}[cc.rstrip("u")]


def fcompare(cc, x, y):
    un = x != x or y != y
    if cc in ("un", "ord"):
        return un == (cc == "un")
    if un:
        return cc == "ne"
    return {"eq": x == y, "ne": x != y, "lt": x < y, "le": x <= y, "gt": x > y, "ge": x >= y}[cc]


def fdiv(x, y):
    if x != x or y != y or (x == 0 and y == 0) or (math.isinf(x) and math.isinf(y)):
        return math.nan
    neg = math.copysign(1, x) * math.copysign(1, y)
    if y == 0:
        return neg * math.inf
    return x / y


def fmul(x, y):
    return x * y        # Python theo IEEE cho nhân, cộng, trừ (tràn ra inf)


def trunc_div(x, y):
    q = abs(x) // abs(y)
    return q if (x < 0) == (y < 0) else -q


class Interp:
    """Bộ nhớ: buffer (địa chỉ BUF) và biến cục bộ (địa chỉ LOC)."""
    BUF, LOC = 1 << 40, 1 << 41

    def __init__(self, func, buf, helper):
        self.f, self.buf, self.helper = func, bytearray(buf), helper
        self.loc = bytearray(func.locals_size)
        self.g = {"a0": self.BUF}
        self.v = {}

    def addr(self, m):
        a = self.LOC + self.f.locals[m.base][0] if m.local else self.g[m.base]
        return (a + (self.g[m.index] * m.scale if m.index else 0) + m.disp) & M64

    def at(self, a, n):
        mem, o = (self.loc, a - self.LOC) if a >= self.LOC else (self.buf, a - self.BUF)
        assert 0 <= o and o + n <= len(mem), "test tự truy cập ngoài vùng nhớ"
        return mem, o

    def rd(self, a, n):
        mem, o = self.at(a, n)
        return int.from_bytes(mem[o:o + n], "little")

    def wr(self, a, n, v):
        mem, o = self.at(a, n)
        mem[o:o + n] = (v & ((1 << 8 * n) - 1)).to_bytes(n, "little")

    def run(self):
        body = self.f.body
        labels = {b.name: i for i, b in enumerate(body) if isinstance(b, LabelDef)}
        pc = 0
        for _ in range(100000):
            b = body[pc]
            pc += 1
            if isinstance(b, LabelDef):
                continue
            r = self.step(b)
            if r is True:
                pc = labels[next(a.name for a in b.args if isinstance(a, Label))]
            elif r is not None:
                return r[0]
        raise AssertionError("chương trình không dừng")

    def step(self, b):
        g, v, w, op, m = self.g, self.v, b.w, b.op, b.mods
        mask = (1 << w) - 1
        x = b.args

        def val(a):
            return a.value & M64 if isinstance(a, Imm) else g[a.name]

        def put(a, value):
            g[a.name] = value & M64

        if op in ("add", "sub", "and", "or", "xor", "mul", "shl", "shr", "sar", "ror"):
            p, q = val(x[1]) & mask, val(x[2]) & mask
            s = q % w
            put(x[0], {"add": lambda: p + q, "sub": lambda: p - q, "and": lambda: p & q,
                       "or": lambda: p | q, "xor": lambda: p ^ q, "mul": lambda: p * q,
                       "shl": lambda: p << s, "shr": lambda: p >> s,
                       "sar": lambda: signed(p, w) >> s,
                       "ror": lambda: p >> s | p << (w - s)}[op]() & mask)
        elif op == "mov":
            put(x[0], val(x[1]) & mask)
        elif op in ("neg", "not", "clz", "ctz", "popcnt", "bswap"):
            p = val(x[1]) & mask
            put(x[0], {"neg": lambda: -p, "not": lambda: ~p, "clz": lambda: w - p.bit_length(),
                       "ctz": lambda: (p & -p).bit_length() - 1 if p else w,
                       "popcnt": lambda: bin(p).count("1"),
                       "bswap": lambda: int.from_bytes(p.to_bytes(w // 8, "little"), "big")}[op]() & mask)
        elif op == "sext":
            put(x[0], signed(val(x[1]), int(m[0])))
        elif op == "zext":
            put(x[0], val(x[1]) & ((1 << int(m[0])) - 1))
        elif op in ("div", "rem"):
            p, q = val(x[1]) & mask, val(x[2]) & mask
            if m[0] == "s":
                p, q = signed(p, w), signed(q, w)
            d = trunc_div(p, q)
            put(x[0], (d if op == "div" else p - d * q) & mask)
        elif op == "mulhi":
            p, q = val(x[1]), val(x[2])
            if m[0] == "s":
                p, q = signed(p, 64), signed(q, 64)
            put(x[0], (p * q) >> 64)
        elif op == "ld":
            n = int(m[0].lstrip("us"))
            r = self.rd(self.addr(x[1]), n // 8)
            put(x[0], signed(r, n) if m[0][0] == "s" else r)
        elif op == "st":
            self.wr(self.addr(x[0]), int(m[0]) // 8, val(x[1]))
        elif op == "lea":
            put(x[0], self.addr(x[1]))
        elif op == "br":
            return compare(m[0], val(x[0]), val(x[1]), w) or None
        elif op == "set":
            put(x[0], int(compare(m[0], val(x[1]), val(x[2]), w)))
        elif op == "sel":
            put(x[0], val(x[3]) if compare(m[0], val(x[1]), val(x[2]), w) else val(x[4]))
        elif op == "jmp":
            return True
        elif op == "call":
            r = self.helper(*[val(a) for a in x[2:]])
            for k in ("a0", "a1", "a2", "a3", "t0", "t1"):
                g.pop(k, None)
            v.clear()
            if x[0] is not None:
                put(x[0], r)
        elif op == "ret":
            return (val(x[0]) if x else 0,)
        elif op == "atomic":
            n = w // 8
            if m[0] == "st":
                self.wr(self.addr(x[0]), n, val(x[1]))
            else:
                a = self.addr(x[1])
                old = self.rd(a, n)
                if m[0] == "add":
                    self.wr(a, n, old + val(x[2]))
                elif m[0] == "xchg":
                    self.wr(a, n, val(x[2]))
                elif m[0] == "cas" and old == val(x[2]) & mask:
                    self.wr(a, n, val(x[3]))
                put(x[0], old)
        elif op == "fence":
            pass
        elif op == "fld":
            v[x[0].name] = dbl(self.rd(self.addr(x[1]), 8))
        elif op == "fst":
            self.wr(self.addr(x[0]), 8, bits(v[x[1].name]))
        elif op == "fmov":
            v[x[0].name] = v[x[1].name]
        elif op == "fsqrt":
            p = v[x[1].name]
            v[x[0].name] = math.sqrt(p) if p >= 0 else math.nan
        elif op in ("fadd", "fsub", "fmul", "fdiv"):
            p, q = v[x[1].name], v[x[2].name]
            v[x[0].name] = {"fadd": lambda: p + q, "fsub": lambda: p - q,
                            "fmul": lambda: fmul(p, q), "fdiv": lambda: fdiv(p, q)}[op]()
        elif op == "fbr":
            return fcompare(m[0], v[x[0].name], v[x[1].name]) or None
        elif op == "i2f":
            v[x[0].name] = float(signed(g[x[1].name], 64))
        elif op == "f2i":
            p = v[x[1].name]
            if p != p:
                r = 0
            elif p >= 2.0 ** 63:
                r = (1 << 63) - 1
            elif p < -2.0 ** 63:
                r = -(1 << 63)
            else:
                r = int(p)
            put(x[0], r)
        elif op == "fbits":
            put(x[0], bits(v[x[1].name]))
        elif op == "bitsf":
            v[x[0].name] = dbl(g[x[1].name])
        else:
            raise AssertionError(f"thông dịch thiếu lệnh {op}")
        assert not isinstance(x[0] if x else None, Reg) or x[0].name in g or x[0].name in v
        return None
