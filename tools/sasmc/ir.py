"""Cú pháp, kiểu toán hạng và bộ phân tích của sasm. Đặc tả: docs/ABI.md §2."""
import ast
import re
from dataclasses import dataclass, field

A = ["a0", "a1", "a2", "a3"]
T = ["t0", "t1"]
S = ["s0", "s1", "s2", "s3", "s4", "s5"]
V = ["v0", "v1", "v2", "v3", "v4"]
INT = A + T + S
VOLATILE = set(A + T + V)

CC = ["eq", "ne", "ltu", "leu", "gtu", "geu", "lt", "le", "gt", "ge"]
FCC = ["eq", "ne", "lt", "le", "gt", "ge", "un", "ord"]
ORDERS = ["relaxed", "acquire", "release", "acqrel", "seqcst"]
M64 = (1 << 64) - 1


class SasmError(Exception):
    def __init__(self, line, msg):
        super().__init__(msg)
        self.line = line


@dataclass(frozen=True)
class Reg:
    name: str


@dataclass(frozen=True)
class Imm:
    value: int      # luôn ở dạng 64-bit có dấu


@dataclass(frozen=True)
class Mem:
    base: str       # thanh ghi, hoặc tên biến cục bộ nếu local
    index: str = None
    scale: int = 1
    disp: int = 0
    local: bool = False


@dataclass(frozen=True)
class Label:
    name: str


@dataclass(frozen=True)
class Sym:
    name: str


@dataclass
class Ins:
    line: int
    op: str                                 # tên gốc, vd "ld"
    mods: list                              # vd ["u16"]
    args: list
    w: int = 64                             # độ rộng phép tính


@dataclass
class Func:
    line: int
    name: str
    pub: bool
    leaf: bool
    nargs: int
    saves: list
    body: list = field(default_factory=list)    # Ins hoặc Label (có .line riêng)
    locals: dict = field(default_factory=dict)  # tên → (offset, size)
    locals_size: int = 0


@dataclass
class Data:
    line: int
    name: str
    pub: bool
    kind: str                               # rodata | data | bss
    items: list                             # (kiểu, giá trị)
    size: int = 0


@dataclass
class Unit:
    path: str
    funcs: list
    datas: list
    externs: dict                           # tên → số tham số, None nếu không khai


@dataclass
class LabelDef:
    line: int
    name: str


# Chữ ký toán hạng: d/D ghi thanh ghi nguyên/thực, r/F đọc, i đọc thanh ghi
# hoặc hằng, m bộ nhớ, l nhãn, x mem hoặc symbol.
def signature(ins):
    """Trả chữ ký của lệnh và đặt ins.w; ném ValueError nếu lệnh không tồn tại."""
    op, m = ins.op, list(ins.mods)

    def width():
        if m and m[-1] == "32":
            m.pop()
            ins.w = 32

    def one(options):
        if len(m) != 1 or m[0] not in options:
            raise ValueError("cần một trong: " + " ".join(options))

    if op in ("add", "sub", "and", "or", "xor", "mul", "shl", "shr", "sar", "ror"):
        width(); sig = "dri"
    elif op == "mov":
        width(); sig = "di"
    elif op in ("neg", "not", "clz", "ctz", "popcnt", "bswap"):
        width(); sig = "dr"
    elif op in ("sext", "zext"):
        one(["8", "16", "32"]); return "dr"
    elif op in ("div", "rem"):
        width(); one(["u", "s"]); return "dri"
    elif op == "mulhi":
        one(["u", "s"]); return "dri"
    elif op == "ld":
        one(["u8", "u16", "u32", "s8", "s16", "s32", "64"]); return "dm"
    elif op == "st":
        one(["8", "16", "32", "64"]); return "mi"
    elif op == "lea":
        sig = "dx"
    elif op == "br":
        width(); one(CC); return "ril"
    elif op == "set":
        width(); one(CC); return "dri"
    elif op == "sel":
        width(); one(CC); return "driii"
    elif op == "jmp":
        sig = "l"
    elif op == "atomic":
        kinds = {"add": "dmi", "xchg": "dmi", "ld": "dm", "st": "mi", "cas": "dmii"}
        if len(m) != 3 or m[0] not in kinds or m[1] not in ("32", "64") or m[2] not in ORDERS:
            raise ValueError("cú pháp: atomic.<add|xchg|cas|ld|st>.<32|64>.<thứ tự>")
        if m[0] == "ld" and m[2] in ("release", "acqrel") or \
           m[0] == "st" and m[2] in ("acquire", "acqrel"):
            raise ValueError(f"atomic.{m[0]} không dùng được thứ tự {m[2]}")
        ins.w = int(m[1])
        return kinds[m[0]]
    elif op == "fence":
        sig = ""
    elif op == "fld":
        sig = "Dm"
    elif op == "fst":
        sig = "mF"
    elif op in ("fmov", "fsqrt"):
        sig = "DF"
    elif op in ("fadd", "fsub", "fmul", "fdiv"):
        sig = "DFF"
    elif op == "fbr":
        one(FCC); return "FFl"
    elif op == "i2f" or op == "bitsf":
        sig = "Dr"
    elif op == "f2i" or op == "fbits":
        sig = "dF"
    else:
        raise ValueError("lệnh không tồn tại")
    if m:
        raise ValueError(f"hậu tố lạ: .{'.'.join(m)}")
    return sig


def accesses(ins):
    """(tập đọc, tập ghi, có phải call)."""
    rd, wr = set(), set()

    def use(a):
        if isinstance(a, Reg):
            rd.add(a.name)
        elif isinstance(a, Mem):
            if not a.local:
                rd.add(a.base)
            if a.index:
                rd.add(a.index)

    if ins.op in ("call", "callf"):
        dst, *rest = ins.args
        for a in rest:
            use(a)
        if dst is not None:
            wr.add(dst.name)
        return rd, wr, True
    if ins.op in ("tail", "ret", "fret"):
        for a in ins.args:
            use(a)
        return rd, wr, False
    for c, a in zip(signature(ins), ins.args):
        if c in "dD":
            wr.add(a.name)
        else:
            use(a)
    return rd, wr, False


class Parser:
    def __init__(self, path, text, arch, os_name, allow_arch_if=False, reader=None):
        self.path, self.arch, self.os = path, arch, os_name
        self.allow_if, self.reader = allow_arch_if, reader
        self.consts = {}
        self.unit = Unit(path, [], [], {})
        self.names = {}
        self.fn = self.data = None
        self.conds = []
        self.feed(text)
        end = text.count("\n") + 1
        if self.fn:
            raise SasmError(self.fn.line, f"hàm {self.fn.name} thiếu 'end'")
        if self.data:
            raise SasmError(self.data.line, f"dữ liệu {self.data.name} thiếu 'end'")
        if self.conds:
            raise SasmError(end, "thiếu %endif")

    # ---- công cụ
    def expr(self, line, s):
        def ev(n):
            if isinstance(n, ast.Expression):
                return ev(n.body)
            if isinstance(n, ast.Constant) and type(n.value) is int:
                return n.value
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and len(n.value) == 1:
                return ord(n.value)                     # hằng ký tự 'x'
            if isinstance(n, ast.Name):
                if n.id in self.consts:
                    return self.consts[n.id]
                raise SasmError(line, f"không biết tên '{n.id}'")
            if isinstance(n, ast.UnaryOp):
                v = ev(n.operand)
                if isinstance(n.op, ast.USub):
                    return -v
                if isinstance(n.op, ast.Invert):
                    return ~v
            if isinstance(n, ast.BinOp):
                a, b = ev(n.left), ev(n.right)
                f = {ast.Add: lambda: a + b, ast.Sub: lambda: a - b, ast.Mult: lambda: a * b,
                     ast.FloorDiv: lambda: a // b, ast.LShift: lambda: a << b,
                     ast.RShift: lambda: a >> b, ast.BitOr: lambda: a | b,
                     ast.BitAnd: lambda: a & b, ast.BitXor: lambda: a ^ b}.get(type(n.op))
                if f:
                    if isinstance(n.op, ast.LShift) and not 0 <= b < 64 or \
                       isinstance(n.op, ast.FloorDiv) and b == 0:
                        raise SasmError(line, f"biểu thức không hợp lệ: {s}")
                    return f()
            raise SasmError(line, f"biểu thức không hợp lệ: {s}")
        try:
            return ev(ast.parse(s.strip(), mode="eval"))
        except (SyntaxError, ValueError):
            raise SasmError(line, f"biểu thức không hợp lệ: {s}") from None

    def imm(self, line, s):
        v = self.expr(line, s)
        if not -(1 << 63) <= v <= M64:
            raise SasmError(line, f"hằng vượt 64 bit: {s}")
        return Imm(v - (1 << 64) if v >= 1 << 63 else v)

    def mem(self, line, s):
        base = index = None
        scale, disp, local = 1, 0, False
        depth, part, parts, sign = 0, "", [], "+"
        for ch in s + "+":
            if ch in "+-" and depth == 0 and part.strip() and not part.rstrip().endswith(("*", "<<", ">>")):
                parts.append((sign, part.strip()))
                part, sign = "", ch
            else:
                depth += (ch == "(") - (ch == ")")
                if ch == "-" and not part.strip():
                    sign = "-" if sign == "+" else "+"
                else:
                    part += ch
        for sign, p in parts:
            m = re.fullmatch(r"(\w+)\s*\*\s*(\w+)", p)
            if m and m.group(1) in INT:
                if index or sign == "-":
                    raise SasmError(line, "địa chỉ chỉ được có một index, và index phải cộng")
                index, scale = m.group(1), self.expr(line, m.group(2))
                if scale not in (1, 2, 4, 8):
                    raise SasmError(line, "hệ số index phải là 1, 2, 4 hoặc 8")
            elif p in INT or (self.fn and p in self.fn.locals):
                if sign == "-":
                    raise SasmError(line, "không trừ thanh ghi trong địa chỉ được")
                if base is None:
                    base, local = p, p not in INT
                elif index is None and p in INT:
                    index = p
                else:
                    raise SasmError(line, "địa chỉ có quá nhiều thanh ghi")
            else:
                v = self.expr(line, p)
                disp += v if sign == "+" else -v
        if base is None:
            raise SasmError(line, "địa chỉ cần một thanh ghi nền hoặc biến cục bộ")
        if not -(1 << 31) <= disp < 1 << 31:
            raise SasmError(line, "độ dời vượt 32 bit")
        if local:
            size = self.fn.locals[base][1]
            if index is None and not 0 <= disp < size:
                raise SasmError(line, f"truy cập ngoài biến cục bộ {base} ({size} byte)")
        return Mem(base, index, scale, disp, local)

    def operand(self, line, s):
        if s in INT or s in V:
            return Reg(s)
        if s.startswith("["):
            if not s.endswith("]"):
                raise SasmError(line, f"thiếu ']': {s}")
            return self.mem(line, s[1:-1])
        if re.fullmatch(r"\.\w+", s):
            return Label(s[1:])
        if re.fullmatch(r"[A-Za-z_]\w*", s) and s not in self.consts:
            return Sym(s)
        return self.imm(line, s)

    @staticmethod
    def split(s):
        out, cur, depth, q = [], "", 0, None
        for ch in s:
            if ch in "\"'" and q in (None, ch):
                q = None if q else ch
            if not q:
                depth += (ch in "[(") - (ch in "])")
                if ch == "," and depth == 0:
                    out.append(cur.strip())
                    cur = ""
                    continue
            cur += ch
        if cur.strip() or out:
            out.append(cur.strip())
        return out

    @staticmethod
    def strip_comment(s):
        q = None
        for i, ch in enumerate(s):
            if ch in "\"'" and q in (None, ch):
                q = None if q else ch
            elif ch == ";" and not q:
                return s[:i]
        return s

    # ---- dòng
    def feed(self, text):
        for n, raw in enumerate(text.split("\n"), 1):
            s = self.strip_comment(raw).strip()
            if not s:
                continue
            if s.startswith("%"):
                self.cond(n, s)
            elif all(c for c, _ in self.conds):
                self.statement(n, s)

    def cond(self, n, s):
        m = re.fullmatch(r"%if\s+(!?)\s*(arch|os)\((\w+)\)", s)
        if m:
            if not self.allow_if:
                raise SasmError(n, "%if chỉ được dùng trong core/pal")
            neg, what, val = m.groups()
            if val not in (("x64", "a64") if what == "arch" else ("win", "linux", "macos")):
                raise SasmError(n, f"không biết {what}({val})")
            self.conds.append(((val == (self.arch if what == "arch" else self.os)) != bool(neg), False))
        elif s == "%else" and self.conds and not self.conds[-1][1]:
            self.conds[-1] = (not self.conds[-1][0], True)
        elif s == "%endif" and self.conds:
            self.conds.pop()
        else:
            raise SasmError(n, f"chỉ thị không hợp lệ: {s}")

    def define(self, n, name):
        if not re.fullmatch(r"[A-Za-z_]\w*", name) or name in INT or name in V:
            raise SasmError(n, f"tên không hợp lệ: {name}")
        if name in self.names or name in self.consts:
            raise SasmError(n, f"tên {name} đã được định nghĩa")
        self.names[name] = n

    def statement(self, n, s):
        if self.data:
            return self.data_line(n, s)
        if self.fn:
            return self.func_line(n, s)
        m = re.fullmatch(r"const\s+(\w+)\s*=\s*(.+)", s)
        if m:
            v = self.imm(n, m.group(2)).value
            self.define(n, m.group(1))
            self.consts[m.group(1)] = v
            return
        m = re.fullmatch(r'include\s+"([\w./]+)"', s)
        if m:
            inc = self.reader(n, m.group(1))
            sub = Parser(m.group(1), inc, self.arch, self.os, self.allow_if, self.reader)
            if sub.unit.funcs or sub.unit.datas:
                raise SasmError(n, "file include chỉ được chứa const và extern")
            for k, v in sub.consts.items():
                self.define(n, k)
                self.consts[k] = v
            self.unit.externs.update(sub.unit.externs)
            return
        m = re.fullmatch(r"extern\s+(\w+)(?:\s+args=([0-4]))?", s)
        if m:
            self.unit.externs[m.group(1)] = int(m.group(2)) if m.group(2) else None
            return
        m = re.fullmatch(r'(pub\s+)?str_literal\s+(\w+)\s*,\s*"(.*)"', s)
        if m:
            self.define(n, m.group(2))
            u = m.group(3).replace("\\n", "\n").encode("utf-16-le")
            units = [int.from_bytes(u[i:i + 2], "little") for i in range(0, len(u), 2)]
            # bố cục sc_str: refcnt (bit 31 = tĩnh), length, data kết thúc 0
            items = [("u32", 0x80000000), ("u32", len(units))] + [("u16", x) for x in units + [0]]
            self.unit.datas.append(Data(n, m.group(2), bool(m.group(1)), "rodata", items))
            return
        m = re.fullmatch(r"(pub\s+)?bss\s+(\w+)\s*,\s*(.+)", s)
        if m:
            self.define(n, m.group(2))
            size = self.expr(n, m.group(3))
            if size <= 0:
                raise SasmError(n, "kích thước bss phải dương")
            self.unit.datas.append(Data(n, m.group(2), bool(m.group(1)), "bss", [], size))
            return
        m = re.fullmatch(r"(pub\s+)?(rodata|data)\s+(\w+)", s)
        if m:
            self.define(n, m.group(3))
            self.data = Data(n, m.group(3), bool(m.group(1)), m.group(2), [])
            return
        m = re.fullmatch(r"(pub\s+)?(func|leaf)\s+(\w+)(.*)", s)
        if m:
            self.define(n, m.group(3))
            f = Func(n, m.group(3), bool(m.group(1)), m.group(2) == "leaf", 0, [])
            seen = set()
            for k, v in re.findall(r"(\w+)=([\w,]+)(?=\s|$)", m.group(4)):
                if k in seen:
                    raise SasmError(n, f"{k}= xuất hiện hai lần")
                seen.add(k)
                if k == "args" and v in "01234" and len(v) == 1:
                    f.nargs = int(v)
                elif k == "saves":
                    f.saves = v.split(",")
                    if any(x not in S for x in f.saves) or len(set(f.saves)) != len(f.saves):
                        raise SasmError(n, "saves= chỉ nhận s0..s5, không lặp")
                else:
                    raise SasmError(n, f"thuộc tính không hợp lệ: {k}={v}")
            if re.sub(r"(\w+)=([\w,]+)(?=\s|$)", "", m.group(4)).strip():
                raise SasmError(n, "thuộc tính hàm viết dạng: args=2 saves=s0,s1")
            self.fn = f
            return
        raise SasmError(n, f"không hiểu dòng này: {s}")

    def data_line(self, n, s):
        if s == "end":
            if not self.data.items:
                raise SasmError(n, "dữ liệu rỗng")
            self.unit.datas.append(self.data)
            self.data = None
            return
        kind, _, rest = s.partition(" ")
        if kind not in ("u8", "u16", "u32", "u64", "f64", "ptr") or not rest:
            raise SasmError(n, "dữ liệu cần u8, u16, u32, u64, f64 hoặc ptr")
        for v in self.split(rest):
            if kind == "ptr":
                self.data.items.append((kind, v))
            elif kind == "f64":
                import struct
                try:
                    self.data.items.append(("u64", struct.unpack("<Q", struct.pack("<d", float(v)))[0]))
                except ValueError:
                    raise SasmError(n, f"số thực không hợp lệ: {v}") from None
            else:
                bits, x = int(kind[1:]), self.expr(n, v)
                if not -(1 << (bits - 1)) <= x < 1 << bits:
                    raise SasmError(n, f"{v} không vừa {kind}")
                self.data.items.append((kind, x & ((1 << bits) - 1)))

    def func_line(self, n, s):
        f = self.fn
        if s == "end":
            self.unit.funcs.append(f)
            self.fn = None
            return
        m = re.fullmatch(r"\.(\w+):", s)
        if m:
            if any(isinstance(b, LabelDef) and b.name == m.group(1) for b in f.body):
                raise SasmError(n, f"nhãn .{m.group(1)} đã có")
            f.body.append(LabelDef(n, m.group(1)))
            return
        op, _, rest = s.partition(" ")
        args = self.split(rest)
        if op == "local":
            if f.body or len(args) != 2 or args[0] in f.locals or args[0] in INT or args[0] in V:
                raise SasmError(n, "local viết ở đầu hàm, dạng: local tên, kích_thước")
            size = self.expr(n, args[1])
            if size <= 0:
                raise SasmError(n, "kích thước biến cục bộ phải dương")
            f.locals[args[0]] = (f.locals_size, size)
            f.locals_size += (size + 15) & ~15
            if f.locals_size > 3072:
                raise SasmError(n, "biến cục bộ vượt 3072 byte; hãy dùng arena")
            return
        name, *mods = op.split(".")
        ins = Ins(n, name, mods, [])
        if name in ("call", "callf", "tail"):
            if mods:
                raise SasmError(n, f"{name} không có hậu tố")
            ops = list(args)
            if name != "tail":
                if len(ops) < 2:
                    raise SasmError(n, f"cú pháp: {name} <đích hoặc _>, <hàm>, <tham số...>")
                d = ops.pop(0)
                good = INT if name == "call" else V
                if d != "_" and d not in good:
                    raise SasmError(n, f"đích của {name} phải là thanh ghi hoặc _")
                ins.args.append(None if d == "_" else Reg(d))
            if not ops or len(ops) > 5:
                raise SasmError(n, "gọi hàm nhận tối đa 4 tham số")
            t = self.operand(n, ops[0])
            if isinstance(t, (Imm, Label)) or isinstance(t, Reg) and t.name in V:
                raise SasmError(n, "hàm được gọi phải là tên, thanh ghi hoặc [địa chỉ]")
            ins.args.append(t)
            for a in ops[1:]:
                v = self.operand(n, a)
                if not (isinstance(v, Imm) or isinstance(v, Reg) and v.name in INT):
                    raise SasmError(n, f"tham số phải là thanh ghi nguyên hoặc hằng: {a}")
                ins.args.append(v)
        elif name in ("ret", "fret"):
            if mods or len(args) > 1 or name == "fret" and len(args) != 1:
                raise SasmError(n, f"cú pháp: {name} <giá trị>")
            ins.args = [self.operand(n, a) for a in args]
            for a in ins.args:
                ok = isinstance(a, Reg) and (a.name in V) == (name == "fret")
                if not ok and not (name == "ret" and isinstance(a, Imm)):
                    raise SasmError(n, f"giá trị trả về không hợp lệ cho {name}")
        else:
            try:
                sig = signature(ins)
            except ValueError as e:
                raise SasmError(n, f"{op}: {e}") from None
            if len(args) != len(sig):
                raise SasmError(n, f"{op} cần {len(sig)} toán hạng, có {len(args)}")
            for c, a in zip(sig, args):
                v = self.operand(n, a)
                ok = {"d": isinstance(v, Reg) and v.name in INT,
                      "r": isinstance(v, Reg) and v.name in INT,
                      "D": isinstance(v, Reg) and v.name in V,
                      "F": isinstance(v, Reg) and v.name in V,
                      "i": isinstance(v, Imm) or isinstance(v, Reg) and v.name in INT,
                      "m": isinstance(v, Mem),
                      "l": isinstance(v, Label),
                      "x": isinstance(v, (Mem, Sym))}[c]
                if not ok:
                    raise SasmError(n, f"{op}: toán hạng '{a}' sai loại")
                ins.args.append(v)
            if ins.op in ("shl", "shr", "sar", "ror") and isinstance(ins.args[2], Imm) and \
                    not 0 <= ins.args[2].value < ins.w:
                raise SasmError(n, f"số bit dịch phải từ 0 tới {ins.w - 1}")
            if ins.op in ("div", "rem") and ins.args[2] == Imm(0):
                raise SasmError(n, "chia cho 0")
            if ins.w == 32 and ins.op != "atomic":
                for a in ins.args[:3]:
                    if isinstance(a, Imm) and not -(1 << 31) <= a.value < 1 << 32:
                        raise SasmError(n, f"hằng {a.value} không vừa 32 bit")
        f.body.append(ins)
