"""Sinh chương trình sasm ngẫu nhiên kèm kết quả đúng do interp.py tính.

    python3 gen.py <thư mục ra> <số chương trình> <hạt giống>

Ra: random.sasm và random_expect.h. Cùng hạt giống thì cùng nội dung trên mọi máy,
nên x64 và ARM64 được so với cùng một đáp án.
"""
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from interp import Interp  # noqa: E402
from sasmc.check import check  # noqa: E402
from sasmc.ir import CC, FCC, ORDERS, V, Parser  # noqa: E402

GPR = ["a0", "a1", "a2", "a3", "t0", "t1", "s0", "s1", "s2", "s3", "s4"]   # s5 giữ con trỏ buffer
BUF = 512       # 0..87 đầu vào nguyên, 88..127 đầu vào thực, 128..255 vùng nhớ, 256.. kết quả
EDGE = [0, 1, 2, 3, 7, 8, 31, 32, 33, 63, 64, 0x7F, 0x80, 0xFF, 0x100, 0x7FFF, 0x8000, 0xFFFF,
        0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, 0x100000000, 1 << 62, (1 << 63) - 1, 1 << 63,
        (1 << 64) - 1, (1 << 64) - 2, 0xAAAAAAAAAAAAAAAA, 0x5555555555555555, 0x00FF00FF00FF00FF,
        0xFFFFFFFF80000000, 0xFFFFFFFF7FFFFFFF]
FEDGE = [0.0, -0.0, 1.0, -1.0, 0.5, 1.5, -2.5, 1e300, -1e300, 1e-300, 9.3e18, -9.3e18, 9223372036854775807.0,
         -9223372036854775808.0, 4503599627370497.5, float("inf"), float("-inf"), float("nan"), 5e-324, 123456.789]


def helper(a, b, c, d):
    return (a * 3 + (b ^ 0x1234) - c * 5 + (d >> 7 | d << 57)) & ((1 << 64) - 1)


class Gen:
    def __init__(self, rng, name):
        self.r, self.out, self.n = rng, [], 0
        self.name = name

    def o(self, s):
        self.out.append("    " + s)

    def reg(self):
        return self.r.choice(GPR)

    def fr(self):
        return self.r.choice(V)

    def num(self, w=64):
        k = self.r.random()
        v = self.r.choice(EDGE) if k < .5 else self.r.getrandbits(self.r.choice([4, 12, 13, 16, 24, 32, 64]))
        if self.r.random() < .3:
            v = -v
        if w == 32:
            v = (v + (1 << 31)) % (1 << 32) - (1 << 31)
        elif not -(1 << 63) <= v < 1 << 64:
            v &= (1 << 64) - 1
        return str(v)

    def ri(self, w=64, p=.4):
        return self.num(w) if self.r.random() < p else self.reg()

    def lab(self):
        self.n += 1
        return f".l{self.n}"

    def mem(self, size):
        """Địa chỉ luôn nằm trong vùng nhớ 128..255 hoặc trong biến cục bộ."""
        k = self.r.randrange(4)
        slot = self.r.randrange(128 // size) * size
        if k == 0:
            return f"[s5 + {128 + slot}]"
        if k == 1:
            return f"[tmp + {self.r.randrange(64 // size) * size}]"
        i = self.r.choice(GPR)
        self.o(f"mov {i}, {self.r.randrange(64 // size)}")
        if k == 2:
            return f"[s5 + {i}*{size} + {128 + self.r.randrange(64 // size) * size}]"
        return f"[tmp + {i}*{size}]"

    def step(self, depth=0):
        r = self.r
        k = r.randrange(100)
        w, sfx = r.choice([(64, ""), (32, ".32")])
        if k < 24:
            self.o(f"{r.choice(['add', 'sub', 'and', 'or', 'xor', 'mul'])}{sfx} {self.reg()}, {self.reg()}, {self.ri(w)}")
        elif k < 32:
            c = str(r.randrange(w)) if r.random() < .5 else self.reg()
            self.o(f"{r.choice(['shl', 'shr', 'sar', 'ror'])}{sfx} {self.reg()}, {self.reg()}, {c}")
        elif k < 38:
            self.o(f"{r.choice(['neg', 'not', 'clz', 'ctz', 'popcnt', 'bswap', 'mov'])}{sfx} {self.reg()}, {self.reg()}")
        elif k < 41:
            self.o(f"{r.choice(['sext', 'zext'])}.{r.choice(['8', '16', '32'])} {self.reg()}, {self.reg()}")
        elif k < 47:
            y = self.reg()                          # mẫu số khác 0 ở cả 32 bit thấp
            if r.random() < .3:
                y = r.choice(["1", "-1", "3", "7", "10", "-10", "65536"])
            else:
                self.o(f"or {y}, {y}, 1")
                if r.random() < .2:
                    self.o(f"mov {y}, -1")
            self.o(f"{r.choice(['div', 'rem'])}.{r.choice('us')}{sfx} {self.reg()}, {self.reg()}, {y}")
        elif k < 50:
            self.o(f"mulhi.{r.choice('us')} {self.reg()}, {self.reg()}, {self.ri()}")
        elif k < 57:
            t, n = r.choice([("u8", 1), ("u16", 2), ("u32", 4), ("s8", 1), ("s16", 2), ("s32", 4), ("64", 8)])
            m = self.mem(n)
            self.o(f"ld.{t} {self.reg()}, {m}")
        elif k < 63:
            n = r.choice([1, 2, 4, 8])
            m = self.mem(n)
            self.o(f"st.{8 * n} {m}, {self.ri()}")
        elif k < 67:
            self.o(f"set.{r.choice(CC)}{sfx} {self.reg()}, {self.reg()}, {self.ri(w)}")
        elif k < 73:
            self.o(f"sel.{r.choice(CC)}{sfx} {self.reg()}, {self.reg()}, {self.ri(w)}, {self.ri()}, {self.ri()}")
        elif k < 79 and depth < 3:
            l = self.lab()
            if r.random() < .3:
                self.o(f"fbr.{r.choice(FCC)} {self.fr()}, {self.fr()}, {l}")
            else:
                self.o(f"br.{r.choice(CC)}{sfx} {self.reg()}, {self.ri(w)}, {l}")
            for _ in range(r.randrange(1, 4)):
                self.step(depth + 1)
            self.out.append(l + ":")
        elif k < 84:
            t = r.choice(["add", "xchg", "cas", "ld", "st"])
            bad = {"ld": ("release", "acqrel"), "st": ("acquire", "acqrel")}.get(t, ())
            order = r.choice([x for x in ORDERS if x not in bad])
            m = self.mem(w // 8)
            pre = f"atomic.{t}.{w}.{order}"
            if t == "ld":
                self.o(f"{pre} {self.reg()}, {m}")
            elif t == "st":
                self.o(f"{pre} {m}, {self.ri()}")
            elif t == "cas":
                e = self.reg()
                if r.random() < .7 and e not in m:  # để cas có lúc thành công
                    self.o(f"ld.{'u32' if w == 32 else '64'} {e}, {m}")
                self.o(f"{pre} {self.reg()}, {m}, {e if r.random() < .8 else self.num()}, {self.ri()}")
            else:
                self.o(f"{pre} {self.reg()}, {m}, {self.ri()}")
        elif k < 91:
            op = r.choice(["fadd", "fsub", "fmul", "fdiv"])
            self.o(f"{op} {self.fr()}, {self.fr()}, {self.fr()}")
        elif k < 93:
            self.o(f"{r.choice(['fsqrt', 'fmov'])} {self.fr()}, {self.fr()}")
        elif k < 95:
            self.o(f"i2f {self.fr()}, {self.reg()}")
        elif k < 97:
            self.o(f"f2i {self.reg()}, {self.fr()}")
        elif k < 98:
            self.o(f"fst [s5 + {128 + 8 * r.randrange(16)}], {self.canon(self.fr())}")
        else:
            args = [self.ri() for _ in range(4)]
            self.o(", ".join([f"call {r.choice(GPR + ['_'])}", "sasm_helper"] + args))
            for x in ("a0", "a1", "a2", "a3", "t0", "t1"):
                self.o(f"ld.64 {x}, [s5 + {8 * r.randrange(11)}]")
            for x in V:
                self.o(f"fld {x}, [s5 + {88 + 8 * r.randrange(5)}]")

    def canon(self, v):
        """NaN khác bit giữa x86 và ARM: đưa về 0 trước khi thành số nguyên."""
        l = self.lab()
        self.o(f"fbr.ord {v}, {v}, {l}")
        self.o(f"i2f {v}, s5")
        self.o(f"fsub {v}, {v}, {v}")
        self.out.append(l + ":")
        return v

    def program(self, steps):
        self.out = [f"pub func {self.name} args=1 saves=s0,s1,s2,s3,s4,s5", "    local pad, 24", "    local tmp, 128"]
        self.o("mov s5, a0")
        for i in range(0, 128, 8):
            self.o(f"st.64 [tmp + {i}], {i * 0x0101010101 + 7}")
        for i, x in enumerate(GPR):
            self.o(f"ld.64 {x}, [s5 + {8 * i}]")
        for i, x in enumerate(V):
            self.o(f"fld {x}, [s5 + {88 + 8 * i}]")
        for _ in range(steps):
            self.step()
        for i, x in enumerate(GPR):
            self.o(f"st.64 [s5 + {256 + 8 * i}], {x}")
        for i, x in enumerate(V):
            self.canon(x)
            self.o(f"fbits t0, {x}")
            self.o(f"st.64 [s5 + {344 + 8 * i}], t0")
        for i in range(0, 128, 8):
            self.o(f"ld.64 t1, [tmp + {i}]")
            self.o(f"st.64 [s5 + {384 + i}], t1")
        self.o(f"ret {self.ri()}" if self.r.random() < .5 else "ret s2")
        self.out.append("end")
        # ret có thể đọc a*/t* nào cũng được vì tất cả đều đã gán
        return "\n".join(self.out)


def inputs(rng):
    import struct
    b = b""
    for _ in range(11):
        v = rng.choice(EDGE) if rng.random() < .5 else rng.getrandbits(64)
        b += struct.pack("<Q", v)
    for _ in range(5):
        v = rng.choice(FEDGE) if rng.random() < .6 else rng.uniform(-1e6, 1e6)
        b += struct.pack("<d", v)
    b += bytes(rng.getrandbits(8) for _ in range(128))
    return b + bytes(BUF - len(b))


def fnv(data):
    h = 0xCBF29CE484222325
    for i in range(0, len(data), 8):
        h = (h ^ int.from_bytes(data[i:i + 8], "little")) * 0x100000001B3 & ((1 << 64) - 1)
    return h


VECTORS = 8


def main():
    out, count, seed = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    text = "extern sasm_helper\n" + "\n".join(
        Gen(random.Random(f"{seed}/{i}"), f"sasm_rand_{i}").program(12 + i % 40) for i in range(count))
    unit = Parser("random.sasm", text, "x64", "linux").unit
    check(unit)
    vec = [inputs(random.Random(f"{seed}/in/{i}")) for i in range(VECTORS)]
    h = [f"#define SASM_PROGRAMS {count}", f"#define SASM_VECTORS {VECTORS}", f"#define SASM_BUF {BUF}"]
    h += [f"uint64_t sasm_rand_{i}(void *);" for i in range(count)]
    h.append("static uint64_t (*const sasm_fn[])(void *) = {" + ",".join(f"sasm_rand_{i}" for i in range(count)) + "};")
    h.append("static const uint8_t sasm_in[SASM_VECTORS][SASM_BUF] = {" +
             ",\n".join("{" + ",".join(map(str, v)) + "}" for v in vec) + "};")
    rows = []
    for f in unit.funcs:
        row = []
        for v in vec:
            it = Interp(f, v, helper)
            row.append((it.run(), fnv(it.buf)))
        rows.append("{" + ",".join(f"{{0x{a:x}u,0x{b:x}u}}" for a, b in row) + "}")
    h.append("static const uint64_t sasm_want[SASM_PROGRAMS][SASM_VECTORS][2] = {" + ",\n".join(rows) + "};")
    with open(os.path.join(out, "random.sasm"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text + "\n")
    with open(os.path.join(out, "random_expect.h"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(h) + "\n")


if __name__ == "__main__":
    main()
