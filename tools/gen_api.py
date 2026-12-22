"""Sinh header C, hằng cho asm, bảng hàm và danh sách export từ api/*.api.

    python3 tools/gen_api.py -o thư_mục_ra api/*.api

Cú pháp và danh sách đầu ra: docs/ABI.md §5."""
import argparse
import os
import re
import sys
from dataclasses import dataclass, field

BASE = {  # tên → (kiểu C, cỡ)
    "u8": ("uint8_t", 1), "u16": ("uint16_t", 2), "u32": ("uint32_t", 4), "u64": ("uint64_t", 8),
    "i8": ("int8_t", 1), "i16": ("int16_t", 2), "i32": ("int32_t", 4), "i64": ("int64_t", 8),
    "f32": ("float", 4), "f64": ("double", 8), "status": ("sc_status", 4), "void": ("void", 0),
}
TABLE_HEAD = ["cb_size", "major", "minor", "reserved"]


class ApiError(Exception):
    def __init__(self, path, line, msg):
        super().__init__(msg)
        self.path, self.line = path, line


@dataclass
class Item:
    kind: str                                   # enum | struct | interface | fn | opaque
    name: str
    path: str
    line: int
    doc: list
    members: list = field(default_factory=list)
    parent: str = None
    ret: str = None
    since: tuple = None
    errors: list = field(default_factory=list)
    size: int = 0
    align: int = 1


@dataclass
class Member:
    name: str
    type: str = None
    value: int = None                           # giá trị enum, độ dài mảng hoặc offset
    count: int = 0                              # 0: không phải mảng
    doc: str = ""


class Api:
    def __init__(self, sources):
        self.items, self.names = [], {}
        self.version = None
        for path, text in sources:
            self.parse(path, text)
        if not self.version:
            raise ApiError(sources[0][0], 1, "chưa khai version")
        self.resolve()

    # ---- phân tích
    def parse(self, path, text):
        cur, doc, module = None, [], None       # cur: khối { } đang mở
        for n, raw in enumerate(text.split("\n"), 1):
            def bad(msg):
                raise ApiError(path, n, msg)
            code, _, note = raw.partition("#")
            s, note = code.strip(), note.strip()
            if "*/" in note or "/*" in note:
                bad("chú thích không được chứa /* hay */")
            if not s:
                doc = doc + [note] if note else []
                continue
            if cur:
                if s == "}":
                    if not cur.members:
                        bad(f"{cur.name} rỗng")
                    cur = None
                elif cur.kind == "enum":
                    m = re.fullmatch(r"(SC_[A-Z0-9_]+)\s*=\s*(-?\w+)", s) or bad("cần: SC_TÊN = số")
                    try:
                        v = int(m[2], 0)
                    except ValueError:
                        bad(f"không phải số: {m[2]}")
                    if not -(1 << 31) <= v < 1 << 31:
                        bad("giá trị enum phải vừa i32")
                    self.define(path, n, m[1])
                    cur.members.append(Member(m[1], value=v, doc=note or " ".join(doc)))
                elif cur.kind == "struct":
                    m = re.fullmatch(r"(\w[\w ]*?\**)\s+(\w+)(?:\[(\d+)\])?", s) or bad("cần: kiểu tên")
                    cur.members.append(Member(m[2], self.norm(m[1]), count=int(m[3] or 0), doc=note or " ".join(doc)))
                    if m[3] and int(m[3]) == 0:
                        bad("mảng rỗng")
                else:
                    f = self.function(path, n, s, doc)
                    if len(f.members) > 3:
                        bad("phương thức nhận tối đa 3 tham số ngoài self")
                    cur.members.append(f)
                if cur and len({m.name for m in cur.members}) != len(cur.members):
                    bad(f"tên trùng trong {cur.name}")
                doc = []
                continue
            m = re.fullmatch(r"(errors|since)\s*:\s*(.+)", s)
            if m:
                f = self.items[-1] if self.items else None
                if not f or f.kind != "fn" or not raw[0].isspace():
                    bad(f"{m[1]}: phải thụt vào ngay sau một fn")
                if m[1] == "errors":
                    f.errors = [e.strip() for e in m[2].split(",")]
                else:
                    f.since = self.ver(m[2]) or bad("since: cần dạng 1.0")
                continue
            if m := re.fullmatch(r"module\s+(\w+)", s):
                module, doc = m[1], []
                continue
            if not module:
                bad("file phải bắt đầu bằng module <tên>")
            if m := re.fullmatch(r"version\s+(\S+)", s):
                if self.version:
                    bad("version khai hai lần")
                self.version = self.ver(m[1]) or bad("version cần dạng 1.0")
                doc = []
                continue
            if m := re.fullmatch(r"(enum|struct|interface)\s+(\w+)(?:\s*:\s*(\w+))?\s*\{", s):
                if m[3] and m[1] != "interface":
                    bad("chỉ interface được kế thừa")
                cur = item = Item(m[1], m[2], path, n, doc, parent=m[3])
            elif m := re.fullmatch(r"opaque\s+(\w+)", s):
                item = Item("opaque", m[1], path, n, doc)
            elif s.startswith("fn"):
                item = self.function(path, n, s, doc)
                if len(item.members) > 4:
                    bad("tối đa 4 tham số; nhiều hơn thì dùng struct *_params")
            else:
                bad(f"không hiểu dòng này: {s}")
            pat = r"sc_I[A-Z]\w*" if item.kind == "interface" else r"sc_[a-z0-9]\w*"
            if not re.fullmatch(pat, item.name) and (item.kind, item.name) != ("enum", "status"):
                bad(f"tên {item.name} sai quy ước (docs/ABI.md §4)")
            self.define(path, n, item.name)
            self.items.append(item)
            doc = []
        if cur:
            raise ApiError(path, cur.line, f"{cur.name} thiếu '}}'")

    def define(self, path, n, name):
        if name in self.names or name in BASE and name != "status" or name == "sc_api":
            raise ApiError(path, n, f"tên {name} đã được định nghĩa")
        self.names[name] = n

    @staticmethod
    def ver(s):
        m = re.fullmatch(r"(\d+)\.(\d+)", s.strip())
        return m and (int(m[1]), int(m[2]))

    @staticmethod
    def norm(t):
        return re.sub(r"\s*\*", "*", " ".join(t.split()))

    def function(self, path, n, s, doc):
        m = re.fullmatch(r"fn\s+(\w+)\s*\((.*)\)\s*->\s*(\w[\w ]*\**)", s)
        if not m:
            raise ApiError(path, n, "cần: fn tên(a: kiểu, ...) -> kiểu")
        f = Item("fn", m[1], path, n, doc, ret=self.norm(m[3]))
        for a in filter(None, (x.strip() for x in m[2].split(","))):
            p = re.fullmatch(r"(\w+)\s*:\s*(\w[\w ]*?\s*\**)", a)
            if not p:
                raise ApiError(path, n, f"tham số viết dạng tên: kiểu, không phải '{a}'")
            f.members.append(Member(p[1], self.norm(p[2])))
        if len({p.name for p in f.members}) != len(f.members):
            raise ApiError(path, n, "tham số trùng tên")
        return f

    # ---- kiểm tra kiểu, tính bố cục
    def resolve(self):
        by = self.by = {i.name: i for i in self.items}
        errs = {m.name for i in self.items if i.name == "status" for m in i.members if m.value < 0}

        def layout(t, i, stack):
            """(cỡ, căn) của kiểu t khi nằm trong struct hoặc truyền theo giá trị."""
            const, base, stars = re.fullmatch(r"(const )?(\w+)(\**)", t).groups() if \
                re.fullmatch(r"(const )?(\w+)(\**)", t) else (None, "?", "")
            if base not in BASE and base not in by and base != "sc_api" or base in by and by[base].kind == "fn":
                raise ApiError(i.path, i.line, f"{i.name}: không biết kiểu '{t}'")
            if stars:
                return 8, 8
            if const:
                raise ApiError(i.path, i.line, f"{i.name}: const chỉ dùng với con trỏ")
            if base in BASE and base != "void":
                return BASE[base][1], BASE[base][1]
            d = by.get(base)
            if d and d.kind == "enum":
                return 4, 4
            if d and d.kind == "struct" and stack is not None:
                if base in stack:
                    raise ApiError(i.path, i.line, f"{i.name}: struct chứa chính nó")
                place(d, stack + [base])
                return d.size, d.align
            raise ApiError(i.path, i.line, f"{i.name}: '{t}' phải dùng qua con trỏ")

        def place(d, stack):
            if d.size:
                return
            off = 0
            for m in d.members:
                size, al = layout(m.type, d, stack)
                if off % al:
                    raise ApiError(d.path, d.line, f"{d.name}: trước {m.name} thiếu {-off % al} byte; "
                                                   "khai padding tường minh")
                m.value, d.align = off, max(d.align, al)
                off += size * (m.count or 1)
            if off % d.align:
                raise ApiError(d.path, d.line, f"{d.name}: cuối struct thiếu {-off % d.align} byte padding")
            d.size = off

        def signature(f, where):
            for p in f.members:
                layout(p.type, where, None)
                if p.type in ("f32", "f64"):
                    raise ApiError(f.path, f.line, f"{p.name}: truyền số thực qua con trỏ (docs/ABI.md §2.5)")
            if f.ret != "void":
                layout(f.ret, where, None)

        for i in self.items:
            if i.kind == "struct":
                place(i, [i.name])
            elif i.kind == "fn":
                signature(i, i)
                if not i.since or i.since > self.version:
                    raise ApiError(i.path, i.line, f"{i.name}: cần since: không lớn hơn version")
                for e in i.errors:
                    if e not in errs:
                        raise ApiError(i.path, i.line, f"{i.name}: không có mã lỗi {e}")
                if i.errors and i.ret != "status":
                    raise ApiError(i.path, i.line, f"{i.name}: có errors: thì phải trả status")
            elif i.kind == "interface":
                for f in i.members:
                    signature(f, i)
                self.methods(i, [])
        # Hàm mới có since lớn hơn nên luôn nối vào cuối bảng.
        self.fns = sorted((i for i in self.items if i.kind == "fn"), key=lambda f: f.since)

    def methods(self, i, seen):
        """Mọi phương thức theo thứ tự slot, của interface cha trước."""
        if not i.parent:
            if i.name != "sc_IObject":
                raise ApiError(i.path, i.line, f"{i.name} phải kế thừa sc_IObject hoặc con của nó")
            return list(i.members)
        up = self.by.get(i.parent)
        if not up or up.kind != "interface" or i.name in seen:
            raise ApiError(i.path, i.line, f"{i.name}: interface cha không hợp lệ: {i.parent}")
        all_ = self.methods(up, seen + [i.name]) + i.members
        if len({m.name for m in all_}) != len(all_):
            raise ApiError(i.path, i.line, f"{i.name}: phương thức trùng tên với interface cha")
        return all_

    # ---- sinh mã
    def ctype(self, t):
        base = re.search(r"(\w+)\**$", t)[1]
        c = BASE[base][0] if base in BASE else "int32_t" if self.by.get(base, Item("", "", "", 0, [])).kind == "enum" else base
        stars = t[len(t.rstrip("*")):]
        return ("const " if t.startswith("const ") else "") + c + (" " + stars if stars else "")

    def decl(self, t, name):
        c = self.ctype(t)
        return c + ("" if c.endswith("*") else " ") + name

    def proto(self, f, name, self_type=None):
        ps = ([f"{self_type} *self"] if self_type else []) + [self.decl(p.type, p.name) for p in f.members]
        return self.decl(f.ret, name) + "(" + (", ".join(ps) or "void") + ")"

    @staticmethod
    def comment(lines, pad=""):
        if not lines:
            return []
        return [f"{pad}/* " + ("\n" + pad + "   ").join(lines) + " */"]

    def constants(self):
        """(tên, giá trị) cho sasm và kernel. Offset: <struct>__<trường>."""
        yield "SC_VERSION_MAJOR", self.version[0]
        yield "SC_VERSION_MINOR", self.version[1]
        for i in self.items:
            if i.kind == "enum":
                yield from ((m.name, m.value) for m in i.members)
            elif i.kind == "struct":
                yield from ((f"{i.name}__{m.name}", m.value) for m in i.members)
                yield f"{i.name}__sizeof", i.size
            elif i.kind == "interface":
                yield iid_name(i.name), iid(i.name)
                yield from ((f"{i.name}__{m.name}", 8 * k) for k, m in enumerate(self.methods(i, [])))

    def header(self):
        o = ["/* Sinh từ thư mục api bởi tools/gen_api.py. Không sửa tay. */", "#ifndef SEMCORE_H", "#define SEMCORE_H",
             "#include <stdint.h>", "#ifdef __cplusplus", 'extern "C" {', "#endif", "",
             f"#define SC_VERSION_MAJOR {self.version[0]}", f"#define SC_VERSION_MINOR {self.version[1]}", "",
             "typedef int32_t sc_status;", "typedef struct sc_api sc_api;"]
        o += [f"typedef struct {i.name} {i.name};" for i in self.items if i.kind in ("struct", "interface", "opaque")]
        for i in self.items:
            if i.kind == "enum":
                o += ["", *self.comment(i.doc), "enum {"]
                o += [f"    {m.name} = {m.value}," + (f" /* {m.doc} */" if m.doc else "") for m in i.members]
                o += ["};"]
        done = set()

        def struct(i):                          # struct lồng nhau phải đứng trước
            if i.name in done:
                return
            done.add(i.name)
            for m in i.members:
                if m.type in self.by and self.by[m.type].kind == "struct":
                    struct(self.by[m.type])
            o.extend(["", *self.comment(i.doc), f"struct {i.name} {{"])
            for m in i.members:
                o.append(f"    {self.decl(m.type, m.name)}" + (f"[{m.count}]" if m.count else "") + ";" +
                         (f" /* {m.doc} */" if m.doc else ""))
            o.append("};")
        for i in self.items:
            if i.kind == "struct":
                struct(i)
            elif i.kind == "interface":
                o += ["", *self.comment(i.doc), f"#define {iid_name(i.name)} UINT64_C(0x{iid(i.name):016X})",
                      f"typedef struct {i.name}_vtbl {{"]
                for m in self.methods(i, []):
                    o += self.comment(m.doc, "    ") + [f"    {self.proto(m, f'(*{m.name})', i.name)};"]
                o += [f"}} {i.name}_vtbl;", f"struct {i.name} {{ const {i.name}_vtbl *vtbl; }};"]
        for f in self.fns:
            o += ["", *self.comment(f.doc + ([f"Lỗi: {', '.join(f.errors)}."] if f.errors else [])),
                  self.proto(f, f.name) + ";"]
        o += ["", "/* Bảng hàm do sc_core_open trả về. Hàm mới chỉ nối thêm ở cuối. */", "struct sc_api {",
              f"    uint32_t {', '.join(TABLE_HEAD)};"]
        o += [f"    {self.proto(f, f'(*{f.name[3:]})')};" for f in self.fns]
        return o + ["};", "", "#ifdef __cplusplus", "}", "#endif", "#endif"]

    def outputs(self):
        note = "Sinh từ thư mục api bởi tools/gen_api.py. Không sửa tay."
        cs = list(self.constants())
        names = [f.name for f in self.fns]
        size = 4 * len(TABLE_HEAD) + 8 * len(names)
        asserts = [f"/* {note} */", '#include "semcore.h"', "#include <stddef.h>"]
        for i in self.items:
            if i.kind == "struct":
                asserts += [f'_Static_assert(offsetof({i.name}, {m.name}) == {m.value}, "{i.name}.{m.name}");'
                            for m in i.members]
                asserts.append(f'_Static_assert(sizeof({i.name}) == {i.size}, "{i.name}");')
            elif i.kind == "interface":
                asserts += [f'_Static_assert(offsetof({i.name}_vtbl, {m.name}) == {8 * k}, "{i.name}.{m.name}");'
                            for k, m in enumerate(self.methods(i, []))]
        asserts += [f'_Static_assert(offsetof(sc_api, {n[3:]}) == {4 * len(TABLE_HEAD) + 8 * k}, "sc_api.{n}");'
                    for k, n in enumerate(names)]
        asserts.append(f'_Static_assert(sizeof(sc_api) == {size}, "sc_api");')
        return {
            "semcore.h": self.header(),
            "semcore.sinc": [f";; {note}"] + [f"const {k} = {v}" for k, v in cs] +
                            [f"extern {f.name} args={len(f.members)}" for f in self.fns],
            "semcore.inc.S": [f"// {note}"] + [f"#define {k} {v}" for k, v in cs],
            "semcore.def": ["LIBRARY semcore", "EXPORTS"] + ["    " + n for n in names],
            "semcore.map": [f"SEMCORE_{self.version[0]} {{", "global:"] + [f"    {n};" for n in names] +
                           ["local:", "    *;", "};"],
            "semcore.exp": ["_" + n for n in names],
            "abi_asserts.c": asserts,
            "api_table.sasm": [f";; {note}", 'include "semcore.sinc"', "rodata _core_api_table",
                               f"    u32 {size}, {self.version[0]}, {self.version[1]}, 0"] +
                              [f"    ptr {n}" for n in names] + ["end"],
        }


def iid_name(name):
    return "SC_IID_" + name[3:].upper()


def iid(name):
    h = 0xCBF29CE484222325
    for b in name.encode():
        h = (h ^ b) * 0x100000001B3 & (1 << 64) - 1
    return h


def main():
    p = argparse.ArgumentParser()
    p.add_argument("-o", dest="out", required=True)
    p.add_argument("api", nargs="+")
    a = p.parse_args()
    sources = []
    for f in a.api:
        with open(f, encoding="utf-8") as h:
            sources.append((f.replace("\\", "/"), h.read()))
    try:
        files = Api(sources).outputs()
    except ApiError as e:
        sys.stderr.reconfigure(encoding="utf-8")
        gh = f"::error file={e.path},line={e.line}::" if os.environ.get("GITHUB_ACTIONS") else ""
        print(f"{gh}{e.path}:{e.line}: lỗi: {e}", file=sys.stderr)
        return 1
    os.makedirs(a.out, exist_ok=True)
    for name, lines in files.items():
        with open(os.path.join(a.out, name), "w", encoding="utf-8", newline="\n") as h:
            h.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
