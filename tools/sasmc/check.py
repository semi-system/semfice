"""Kiểm tra luồng dữ liệu: thanh ghi chưa gán, giá trị mất qua call, thiếu ret."""
from .ir import INT, S, V, VOLATILE, Ins, Label, LabelDef, SasmError, Sym, accesses

ALWAYS_LEAVES = ("jmp", "ret", "fret", "tail")


def check(unit):
    names = {f.name for f in unit.funcs} | {d.name for d in unit.datas} | set(unit.externs)
    funcs = dict(unit.externs)
    for f in unit.funcs:
        if funcs.get(f.name) not in (None, f.nargs):
            raise SasmError(f.line, f"{f.name} khai {f.nargs} tham số, extern ghi {funcs[f.name]}")
        funcs[f.name] = f.nargs
    for d in unit.datas:
        for kind, v in d.items:
            if kind == "ptr" and v not in names:
                raise SasmError(d.line, f"{d.name}: không biết symbol {v}; thiếu 'extern {v}'?")
    for f in unit.funcs:
        check_func(f, names, funcs)


def check_func(f, names, funcs):
    labels = {b.name: i for i, b in enumerate(f.body) if isinstance(b, LabelDef)}
    n = len(f.body)
    if f.leaf and (f.saves or f.locals):
        raise SasmError(f.line, "leaf không có saves= hay local; dùng func")
    written, used = set(), set()
    succ = []
    for i, b in enumerate(f.body):
        nxt = [i + 1]
        if isinstance(b, Ins):
            for a in b.args:
                if isinstance(a, Label):
                    if a.name not in labels:
                        raise SasmError(b.line, f"không có nhãn .{a.name}")
                    used.add(a.name)
                if isinstance(a, Sym) and a.name not in names:
                    raise SasmError(b.line, f"không biết symbol {a.name}; thiếu 'extern {a.name}'?")
            if b.op in ("call", "callf", "tail"):
                target, *given = b.args[b.op != "tail":]
                want = funcs.get(target.name) if isinstance(target, Sym) else None
                if want is not None and len(given) != want:
                    raise SasmError(b.line, f"{target.name} cần {want} tham số, đang truyền {len(given)}")
            rd, wr, is_call = accesses(b)
            written |= wr
            if is_call and f.leaf:
                raise SasmError(b.line, "leaf không được gọi hàm; dùng func")
            for r in sorted(wr):
                if r in S and r not in f.saves:
                    raise SasmError(b.line, f"ghi {r} nhưng saves= không có {r}")
            tgt = [labels[a.name] for a in b.args if isinstance(a, Label)]
            nxt = tgt if b.op in ALWAYS_LEAVES else nxt + tgt
        succ.append(nxt)
    for s in f.saves:
        if s not in written:
            raise SasmError(f.line, f"saves={s} nhưng hàm không ghi {s}")

    # state[i] = tập thanh ghi chắc chắn đã gán khi tới i; lost = mất vì call
    state, lost = [None] * (n + 1), [frozenset()] * (n + 1)
    if n == 0:
        raise SasmError(f.line, f"hàm {f.name} rỗng")
    state[0] = frozenset(INT[:f.nargs])
    work = [0]
    while work:
        i = work.pop()
        if i == n:
            continue
        b, cur, dead = f.body[i], state[i], lost[i]
        if isinstance(b, Ins):
            _, wr, is_call = accesses(b)
            if is_call:
                dead = dead | (cur & VOLATILE)
                cur = cur - VOLATILE
            cur, dead = cur | wr, dead - wr
        for j in succ[i]:
            new = cur if state[j] is None else state[j] & cur
            nd = lost[j] | dead
            if new != state[j] or nd != lost[j]:
                state[j], lost[j] = new, nd
                work.append(j)
    for i, b in enumerate(f.body):
        if state[i] is None:
            if isinstance(b, LabelDef):
                raise SasmError(b.line, f"nhãn .{b.name} không bao giờ được tới")
            raise SasmError(b.line, "lệnh không bao giờ được chạy")
        if isinstance(b, LabelDef):
            if b.name not in used:
                raise SasmError(b.line, f"nhãn .{b.name} không được dùng")
            continue
        for r in sorted(accesses(b)[0] - state[i]):
            if r in lost[i]:
                raise SasmError(b.line, f"{r} mất giá trị sau call; giữ trong thanh ghi s*")
            raise SasmError(b.line, f"đọc {r} khi chưa chắc đã gán")
    if state[n] is not None:
        raise SasmError(f.body[-1].line, f"hàm {f.name} chạy quá 'end' mà không có ret")
