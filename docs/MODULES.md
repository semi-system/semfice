# Semfice — Đặc tả module core

Mỗi module ghi: **trách nhiệm**, **API chính** (rút gọn, tên đầy đủ trong `api/*.api`), **cấu trúc dữ liệu**, **tham chiếu LibreOffice**, **nghiệm thu**.
Đường dẫn LibreOffice tính từ gốc repo `LibreOffice/core`, đối chiếu với commit `31445f4fa9a5` (2026-12-21); chỉ kiểm tra file tồn tại, chưa đọc nội dung.

---

## L0 · `pal` — Platform Abstraction Layer (milestone M1)

**Trách nhiệm**: nơi **duy nhất** (cùng backend của gfx/ui) gọi hệ điều hành. Mỗi OS một hiện thực, cùng API; bảng ánh xạ các dịch vụ khác ở PLATFORMS.md §4.

| Nhóm | API | Windows | Linux / macOS |
|---|---|---|---|
| Bộ nhớ trang | `sc_pal_vm_reserve/commit/decommit/release/protect`, `sc_pal_vm_page_size` | `VirtualAlloc/Free/Protect` | `mmap`, `mprotect`, `madvise` |
| File | `sc_pal_file_open/read/write/seek/size/close/flush`, `sc_pal_file_map`, `sc_pal_file_replace` (ghi an toàn) | `CreateFileW`, `ReplaceFileW` | `open`, `pread`, `fsync` + `rename` |
| Thư mục | `sc_pal_dir_iter_*`, `sc_pal_path_*` (temp, config, app dir) | `FindFirstFileExW`, `SHGetKnownFolderPath` | `readdir`, XDG / `NSSearchPath…` |
| Luồng | `sc_pal_thread_create/join`, `sc_pal_tls_*` | `CreateThread`, `TlsAlloc` | pthread |
| Đồng bộ | `sc_pal_mutex_*`, `sc_pal_cond_*`, `sc_pal_event_*`, `sc_pal_once` | SRWLOCK, condition variable | futex / `os_unfair_lock`, pthread |
| Thời gian | `sc_pal_time_mono_ns`, `sc_pal_time_utc`, `sc_pal_time_local_offset` | `QueryPerformanceCounter` | `clock_gettime` |
| Tiến trình | `sc_pal_proc_exit`, `sc_pal_env_get`, `sc_pal_cmdline` | `GetCommandLineW` | `argv`, `getenv` |
| Thư viện động | `sc_pal_dl_open/sym/close` | `LoadLibraryExW` | `dlopen`, `dlsym` |
| CPU | `sc_pal_cpu_features`, `sc_pal_cpu_topology` | `cpuid`, `IsProcessorFeaturePresent` | `cpuid`, `getauxval` / `sysctlbyname` |
| Debug | `sc_pal_debug_break`, `sc_pal_debug_print`, `sc_pal_stacktrace` | `OutputDebugStringW`, `RtlCaptureStackBackTrace` | stderr, `backtrace` |

**Tham chiếu LO**: `sal/osl/w32/*`, `sal/osl/unx/*` (file, thread, time, module).
**Nghiệm thu**: test đa luồng (mutex/cond) chạy 10⁶ vòng không deadlock trên cả 6 target; đường dẫn Unicode, đường dẫn > 260 ký tự trên Windows; tên file dạng NFD trên macOS; tên file không phải UTF-8 hợp lệ trên Linux; đúng khi trang là 16 KB và 64 KB.

---

## L1 · `rt` — Runtime (M1)

### `rt/mem`
- `sc_mem_alloc(size) / sc_mem_calloc / sc_mem_realloc / sc_mem_free`, `sc_pool_*`, `sc_arena_*` (xem ARCHITECTURE §4).
- Size class: 16, 32, 48, 64, 96, 128, 192, 256, 384, 512, 768, 1024, 1536, 2048; > 2048 → chunk 64 KB hoặc cấp trực tiếp từ `pal`.
- Cache per-thread + trả về global bằng lock-free stack: index 32-bit + tag 32-bit trong một CAS 64-bit, chạy giống nhau trên x64 và arm64.

### `rt/str` — chuỗi
```
sc_str  (bất biến, refcount)
  +0  refcnt  u32 (atomic; bit 31 = static/literal, không giải phóng)
  +4  length  u32 (code unit UTF-16)
  +8  data    u16[length + 1]  (kết thúc 0 để gọi API hệ điều hành thuận tiện)
```
- `sc_str_new(u16*, len)`, `sc_str_from_utf8`, `sc_str_to_utf8`, `sc_str_acquire/release`, `sc_str_eq`, `sc_str_cmp` (theo code point), `sc_str_hash` (wyhash, có seed ngẫu nhiên theo tiến trình), `sc_str_find`, `sc_str_rfind`, `sc_str_sub`, `sc_str_concat`, `sc_str_replace_all`, `sc_str_trim`, `sc_str_split`.
- `sc_strbuf_*`: builder có thể thay đổi, tăng trưởng ×1.5.
- Literal tĩnh: `sasm` có chỉ thị `str_literal name, "text"` sinh `sc_str` với bit static.
- **Tham chiếu LO**: `sal/rtl/ustring.cxx`, `sal/rtl/strtmpl.hxx`, `sal/rtl/ustrbuf.cxx`, `include/rtl/ustring.h`.

### `rt/cont` — container
| Kiểu | API | Ghi chú |
|---|---|---|
| `sc_vec` | `init/push/pop/insert/erase/reserve/at/clear/free` | phần tử kích thước cố định (elem_size) |
| `sc_hmap` | `put/get/del/iter` | open addressing, dò theo nhóm 16 control byte (K06); bản riêng cho khoá u64 và `sc_str`, bản tổng quát dùng con trỏ hàm |
| `sc_btree` | `insert/find/lower_bound/erase/iter` | B+tree khoá u64 — dùng cho chỉ mục đoạn văn, chỉ mục hàng |
| `sc_bigarr` | `insert/erase/at` | mảng phân khối (giống `BigPtrArray` của Writer) cho 10⁶+ phần tử chèn giữa |
| `sc_bitset`, `sc_ringbuf`, `sc_heap` (priority queue) | | |

**Tham chiếu LO**: `sw/source/core/bastyp/bparr.cxx` (BigPtrArray), `o3tl/`.

### `rt/num` — số
- `sc_num_i64_to_str`, `sc_num_str_to_i64`, `sc_num_f64_to_str(value, mode, precision, decimal_sep)`, `sc_num_str_to_f64`.
- Thuật toán: **Ryu** (shortest round-trip) cho `f64→str`; **Eisel-Lemire** + fallback big-int cho `str→f64`.
- `sc_num_round(value, digits, mode)`, `sc_num_approx_eq` (khớp `rtl::math::approxEqual` của LO — quan trọng cho so sánh trong Calc).
- **Tham chiếu LO**: `sal/rtl/math.cxx` (`doubleToUString`, `stringToDouble`, `approxEqual`, `round`).

### `rt/misc`
- `sc_log(level, module, fmt, ...)` (ghi ring buffer + file + kênh debug của `pal`), `SC_ASSERT`, `sc_atomic_*`, `sc_rand_*` (xoshiro256**), `sc_sort` (pdqsort, ổn định: `sc_sort_stable` = merge sort), `sc_bsearch`, `sc_utf8_*` validate/decode, `sc_hash_*` (wyhash, FNV, CRC32 ở `io`).

**Nghiệm thu M1**: xem PLAN §4.

---

## L2 · `io` — Vào/ra (M2)

| Thành phần | API chính | Ghi chú | Tham chiếu LO |
|---|---|---|---|
| Stream | interface `sc_IStream { read, write, seek, tell, size, flush }`; hiện thực: file, memory, sub-range, buffered | mọi parser dùng `sc_IStream` | `tools/source/stream/stream.cxx` |
| CRC/Adler | `sc_io_crc32(seed, buf, len)` | kernel PCLMULQDQ / ARM CRC32 | — |
| Inflate | `sc_io_inflate_init/run/end` | RFC 1951, Huffman 2 tầng bảng tra | `package/source/zipapi/InflateZlib.cxx`. LO còn có `InflaterBytesZstd.cxx`; v1 báo lỗi rõ ràng khi gặp entry Zstd |
| Deflate | `sc_io_deflate_*` mức 1–9 | hash chain + lazy matching | |
| ZIP | `sc_io_zip_open(IStream)`, `entry_count`, `entry_find(name)`, `entry_open → IStream`, `sc_io_zipw_*` (ghi, STORED/DEFLATED, ZIP64) | ODF yêu cầu `mimetype` đầu tiên, STORED | `package/source/zipapi/ZipFile.cxx`, `ZipOutputStream.cxx` |
| XML SAX | `sc_io_xml_parse(IStream, handler*)`; handler: `start_element(ns_id, local_id, attrs)`, `end_element`, `characters` | hai pha: bitmap cấu trúc (K11) rồi duyệt; namespace + tên **được intern thành ID số** (giống FastParser token) để handler so sánh bằng số | `sax/source/fastparser/fastparser.cxx`, `oox/source/token/` |
| XML writer | `sc_io_xmlw_*` start/attr/text/end, escape, pretty optional | | `sax/source/tools/fastserializer.cxx` |
| Base64, URL, path | `sc_io_b64_*`, `sc_io_url_parse/to_path/from_path` | URL kiểu `file:///` như LO | `tools/source/fsys/urlobj.cxx` |

**Bảo mật parser**: giới hạn độ sâu XML, giới hạn tỷ lệ nén (zip bomb), không entity ngoài, kiểm tra mọi độ dài từ file.

---

## L3 · `i18n` — Quốc tế hoá (M3)

| Thành phần | Mô tả | Tham chiếu |
|---|---|---|
| `unicode` | Bảng property 2 tầng (stage1/stage2) sinh bởi `gen_unicode.py` từ UCD: General Category, Script, East Asian Width, Line_Break, Word_Break, Grapheme_Cluster_Break, Bidi_Class, case mapping, decomposition, combining class | `i18nutil/source/utility/unicode.cxx`, UCD |
| `normalize` | NFC/NFD (NFKC sau) | UAX #15 |
| `break` | `sc_i18n_brk_next/prev(kind, str, pos)` kind = grapheme/word/line/sentence | UAX #14, #29; `i18npool/source/breakiterator/` |
| `case` | upper/lower/title, fold, quy tắc riêng tiếng Việt không cần (dùng mặc định), Thổ Nhĩ Kỳ có | `i18npool/source/transliteration/` |
| `locale` | `sc_locale` (vi-VN, en-US trước): dấu thập phân, phân nhóm, tên tháng/thứ, định dạng ngày mặc định, tiền tệ, dấu ngoặc kép | Unicode CLDR → `gen_locale.py`; đối chiếu hành vi với `i18npool/source/localedata/` |
| `collate` | So sánh chuỗi theo locale (UCA rút gọn: bảng DUCET cắt gọn + tailoring vi) | `i18npool/source/collator/` (dùng ICU) |
| `numfmt` | Bộ định dạng số: parse format code (`#,##0.00`, `dd/mm/yyyy`, `[Red]`, `0%`, `0.00E+00`, phân số, điều kiện `[>100]`), format giá trị, **nhận dạng** chuỗi người dùng nhập → số/ngày | `svl/source/numbers/zforlist.cxx`, `zformat.cxx`, `zforscan.cxx`, `zforfind.cxx` |
| `date` | Lịch Gregorian, serial date kiểu spreadsheet (gốc 1899-12-30), tuần ISO | `tools/source/datetime/` |

**Nghiệm thu**: các file test chuẩn của Unicode; numfmt so với LO (PLAN §4 M3).

---

## L4 · `model` — Nhân mô hình tài liệu (M4)

| Thành phần | Mô tả | Tham chiếu LO |
|---|---|---|
| `obj` | Hiện thực COM-lite: `sc_obj_query/acquire/release`, macro tạo vtable, weak reference (`sc_weak_*`) | `cppuhelper` (rút gọn ý tưởng) |
| `props` (item set) | Thuộc tính định danh bằng **which-id** u16 (font, cỡ, màu, căn lề, …). `sc_props` = mảng thưa sắp theo id + con trỏ cha (kế thừa từ style). Item bất biến, được **pool & intern** để chia sẻ | `svl/source/items/itemset.cxx`, `itempool.cxx` |
| `props registry` | Bảng which-id → kiểu, giá trị mặc định, tên ODF (`fo:font-weight`) — dùng chung cho text/calc/odf | `include/editeng/eeitem.hxx`, `xmloff/source/text/txtprmap.cxx` |
| `broadcast` | `sc_bc_add_listener/remove/notify(hint)`; listener là interface; an toàn khi listener tự huỷ trong notify | `svl/source/notify/SfxBroadcaster.cxx`, `listener.cxx` |
| `undo` | `sc_undo_mgr`: action interface `{undo, redo, merge, describe}`, nhóm (list action), giới hạn số bước, đánh dấu "đã lưu" | `svl/source/undo/undo.cxx` |
| `style` | Style pool: family (para, char, page, cell, graphic), kế thừa cha, follow style, tên hiển thị vs tên nội bộ | `svl/source/items/style.cxx`, `sfx2/source/doc/` |
| `cmd` | Registry lệnh: id + tên (`.uno:Bold` kiểu Semfice `sc.Bold`), trạng thái (enabled/checked), dispatch đến handler đang active | `sfx2/source/control/dispatch.cxx`, `officecfg/registry/data/org/openoffice/Office/UI/GenericCommands.xcu` |

---

## L4 · `gfx` — Đồ hoạ (M5)

| Thành phần | Mô tả | Tham chiếu LO |
|---|---|---|
| `geom` | point/size/rect (i32 & f64), ma trận affine 2D, polygon/bezier, phép giao/hợp rect, clip | `basegfx/source/` |
| `color` | RGBA, chuyển sRGB↔linear, bảng màu chuẩn ODF | `tools/source/generic/color.cxx` |
| `units` | 1/100 mm ↔ twip ↔ pt ↔ px (theo DPI) | `tools/source/generic/` (MapMode), `include/o3tl/unit_conversion.hxx` |
| `IRenderTarget` | interface: `fill_rect, stroke_path, draw_glyph_run, draw_image, push_clip/pop_clip, set_transform`; ghi vào display list, raster theo tile | `drawinglayer/source/processor2d/` |
| raster | Rasterizer CPU: tile 256×256, antialias theo coverage, kernel K13–K15, raster tile song song | `vcl/skia/` (cách LO dùng raster/GPU) |
| present | Backend mỏng đưa tile lên màn hình: DXGI, `wl_shm`/XShm, `IOSurface` | `vcl/win/`, `vcl/unx/`, `vcl/osx/` |
| backend PDF | hiện thực ghi PDF (M11) | `vcl/source/pdf/pdfwriter_impl.cxx` |
| `font` | `sc_font_*`: tìm font (DirectWrite/fontconfig/CoreText), metrics, fallback; shaping HarfBuzz; raster FreeType; cache glyph. Sau interface `sc_IFontEngine` | `vcl/source/gdi/CommonSalLayout.cxx`, `vcl/source/font/` |
| `image` | PNG (dùng `inflate` của `io`); JPEG qua decoder của OS: WIC, ImageIO, `libjpeg-turbo` hệ thống trên Linux; cache | `vcl/source/filter/` |

Gọi COM (Windows) qua vtable offset và Objective-C (macOS) qua `objc_msgSend`; khai báo cần dùng nằm trong `api/platform/*.api` để sinh stub đúng ABI.

---

## L5 · `ui` — Giao diện (M5)

| Thành phần | Mô tả |
|---|---|
| `app loop` | `sc_ui_run`, `sc_ui_post`, timer, idle task (layout nền) — tương đương `Application::Execute`, `Idle` của VCL |
| `window` | `sc_IWindow`: tạo/huỷ, kích thước, scale theo màn hình, invalidate, cursor, capture; sự kiện qua `sc_IWindowHandler { paint, key, char, mouse, wheel, resize, focus, ime_* }`. Backend: Win32, Wayland, X11, AppKit |
| `ime` | Một interface chung cho composition string và vị trí candidate; hiện thực IMM32, `text-input-v3`/IBus/Fcitx5, `NSTextInputClient`. Kiểm thử với Unikey, ibus-unikey/fcitx5-unikey và bộ gõ tiếng Việt của macOS |
| `clipboard` | text, HTML, định dạng riêng `Semfice.Fragment` (ODF fragment); cung cấp dữ liệu trễ theo yêu cầu |
| `widgets` | Tự vẽ và dùng chung trên 3 OS: menu, toolbar, scrollbar, status bar, splitter, tab bar, dialog. Riêng thanh menu macOS và hộp thoại file dùng của OS. Phím tắt theo quy ước từng OS (Ctrl/⌘) |
| `l10n` | Bản dịch giao diện: chuỗi có ID, file `data/l10n/<lang>.txt`, sinh bảng nhị phân; v1 có tiếng Việt và tiếng Anh, đổi ngôn ngữ không cần khởi động lại |
| `a11y` | Cây accessibility chung; cầu nối UIA, AT-SPI2, NSAccessibility (M11). Vì widget tự vẽ, cây này phải có trong thiết kế từ M5 |

**Tham chiếu LO**: `vcl/win/window/salframe.cxx`, `vcl/unx/`, `vcl/osx/` (message và IME của từng OS), `vcl/source/window/`, `vcl/source/app/scheduler.cxx`.

---

## L5 · `text` — Engine văn bản dùng chung (M6)

Dùng cho: thân tài liệu Writer, ô Calc khi sửa / ô nhiều định dạng, header/footer, text box Impress.

### Mô hình
```
sc_text_doc
  paras   : sc_bigarr<sc_text_para*>
  pool    : props pool, style pool (từ model)
  undo    : sc_undo_mgr*
  listeners
sc_text_para
  text    : gap buffer UTF-16
  attrs   : vec<run{start u32, end u32, props*}>  (sắp, không chồng lấn cho char attrs)
  pprops  : props* (thuộc tính đoạn: căn lề, thụt, khoảng cách, tab stop, list level)
  fields  : vec<field{pos, kind, data}>  (số trang, ngày, công thức…) — ký tự giữ chỗ U+FFFC
  layout  : sc_text_para_layout* (cache, bị huỷ khi đoạn đổi)
```

### Thao tác
`insert_text`, `delete_range`, `split_para`, `join_para`, `set_char_attr(range, which, value)`, `set_para_attr`, `apply_style`, `insert_field`. Mỗi thao tác sinh undo action và hint cho listener.

### Layout
1. Itemize: chia run theo script (Unicode Script), bidi level (UAX #9 rút gọn), thuộc tính.
2. Shape từng run qua `gfx/font` → glyph + advance.
3. Ngắt dòng theo UAX #14 + độ rộng; hỗ trợ tab stop, căn trái/phải/giữa/đều, thụt dòng đầu, khoảng cách dòng (tỷ lệ/tối thiểu/cố định).
4. Kết quả: `line{start, end, ascent, descent, width, glyph_runs}`.
5. Layout có **giới hạn chiều rộng** do bên ngoài cấp (Writer: cột trang; Calc: độ rộng ô) — engine không biết về "trang"; phân trang là việc của Writer.

### Tương tác
Cursor (logical ↔ visual), selection, hit-test (điểm → vị trí), di chuyển theo grapheme/word/line, vẽ selection, caret blinking (qua ui timer).

**Tham chiếu LO**: `editeng/source/editeng/impedit*.cxx` (đặc biệt `impedit3.cxx` cho layout), `editeng/source/editeng/editdoc.cxx`, `sw/source/core/text/` (porTxt, itrform2 — cách Writer ngắt dòng), `i18nutil/source/utility/scripttypedetector.cxx`.

---

## L5 · `formula` — Engine công thức dùng chung (M7)

| Thành phần | Mô tả | Tham chiếu LO |
|---|---|---|
| `lexer` | Token: số, chuỗi, tham chiếu (A1, `$A$1`, `Sheet1.A1:B5`, `'Tên có space'.A1`), tên, hàm, toán tử, `;`/`,` theo locale | `formula/source/core/api/FormulaCompiler.cxx`, `sc/source/core/tool/compiler.cxx` |
| `parser` | Pratt parser → mảng token RPN; ưu tiên toán tử như LO (`^` > đơn ngôi `-` …, `&`, so sánh) | như trên |
| `opcodes` | Danh sách opcode + tên hàm EN/localized (tự lập theo chuẩn OpenFormula) | `formula/inc/core_resource.hrc`, `sc/inc/compiler.hxx` |
| `value` | `sc_fval`: double / string / error (`#DIV/0!`, `#VALUE!`, `#REF!`, `#NAME?`, `#N/A`, `Err:5xx`) / bool / empty / matrix | `sc/inc/formularesult.hxx`, `formula/source/core/api/token.cxx` |
| `interp` | Stack machine chạy RPN, mỗi phần tử stack là một giá trị hoặc một khối; nhóm công thức giống nhau chạy một lần cho cả khối; hàm builtin là bảng con trỏ `fn(ctx, argc) → status` | `sc/source/core/tool/interpr1.cxx … interpr8.cxx`, `sc/inc/kahan.hxx`, `sc/source/core/tool/arraysumSSE2.cxx` |
| `ICellProvider` | interface để engine **không biết Calc**: `get_block(range)` trả khối liền kèm validity bitmap (đường chính), `get_value(ref)` (ô đơn), `resolve_name(str)` | — |
| `deps` | Thu thập tham chiếu từ RPN để bên ngoài xây đồ thị phụ thuộc | `sc/source/core/data/formulacell.cxx` |
| `funcs` v1 (~80) | Toán: SUM, SUMIF(S), PRODUCT, ROUND*, INT, MOD, ABS, POWER, SQRT, MIN/MAX(IFS), AVERAGE(IF/IFS), COUNT(A/IF/IFS/BLANK); Logic: IF, IFS, AND, OR, NOT, IFERROR, IFNA, SWITCH; Tra cứu: VLOOKUP, HLOOKUP, INDEX, MATCH, XLOOKUP, CHOOSE; Chuỗi: LEN, LEFT, RIGHT, MID, CONCAT, TEXTJOIN, TRIM, UPPER, LOWER, FIND, SEARCH, SUBSTITUTE, TEXT, VALUE; Ngày: DATE, TODAY, NOW, YEAR, MONTH, DAY, WEEKDAY, EDATE, EOMONTH, DATEDIF, NETWORKDAYS; Thống kê: STDEV(P), VAR(P), MEDIAN, RANK, LARGE, SMALL; Tài chính: PMT, PV, FV, NPV, IRR, RATE | |

Writer dùng lại cho công thức trong bảng (`=<A1>+<B1>`) qua một `ICellProvider` riêng.

---

## L6 · `odf` — Lớp ODF chung (M8)

| Thành phần | Mô tả | Tham chiếu LO |
|---|---|---|
| `package` | Đọc: kiểm `mimetype`, đọc `META-INF/manifest.xml`, mở entry theo tên. Ghi: `mimetype` STORED đầu tiên, manifest, Thumbnails/thumbnail.png | `package/source/zippackage/ZipPackage.cxx` |
| `flat` | FODT/FODS: một file XML `office:document` | `filter/source/odfflatxml/` |
| `tokens` | Bảng namespace + tên phần tử/thuộc tính ODF → ID (sinh tự động) | `xmloff/source/token/tokens.txt` |
| `meta` | `meta.xml`: tiêu đề, tác giả, ngày, thống kê | `xmloff/source/meta/` |
| `settings` | `settings.xml` (đọc bỏ qua phần lạ, ghi tối thiểu) | |
| `styles` | Import/export `office:styles`, `office:automatic-styles`, `style:style`, `style:*-properties` ↔ `model/props` qua bảng ánh xạ property (which-id ↔ `fo:*`/`style:*`) | `xmloff/source/style/xmlprmap.cxx`, `xmlexppr.cxx`, `xmlimppr.cxx` |
| `fonts` | `office:font-face-decls` | `xmloff/source/style/XMLFontStylesContext.cxx` |
| `numstyles` | `number:*-style` ↔ format code `numfmt` | `xmloff/source/style/xmlnumfi.cxx`, `xmlnumfe.cxx` |
| `text-common` | `text:p`, `text:h`, `text:span`, `text:s`, `text:tab`, `text:line-break`, field cơ bản ↔ `text` engine — dùng chung cho Writer, ô Calc, Impress | `xmloff/source/text/txtparai.cxx`, `txtparae.cxx` |
| `IBodyHandler` | Ứng dụng đăng ký handler cho `office:text` / `office:spreadsheet` / `office:presentation` | `xmloff/source/core/xmlimp.cxx` |

**Nguyên tắc round-trip**: phần tử/thuộc tính không hiểu → giữ nguyên dạng cây XML thô gắn vào đối tượng gần nhất và ghi lại khi lưu (khi hợp lệ), để không làm mất dữ liệu của LibreOffice.

---

## L7 · `doc` — Framework tài liệu (M8)

| Thành phần | Mô tả | Tham chiếu LO |
|---|---|---|
| `IDocument` | load/save, modified flag, undo mgr, props, meta, danh sách view | `sfx2/source/doc/objxtor.cxx`, `objstor.cxx` (SfxObjectShell) |
| `IView` / `IController` | View gắn window, controller xử lý input → lệnh | `sfx2/source/view/viewsh.cxx`, `framework/` |
| `filter` | Registry: tên filter, đuôi, mime, flags (import/export/default), hàm `detect(stream) → confidence` | `filter/source/config/fragments/filters/*.xcu`, `types/*.xcu` |
| `typedetect` | Chọn filter: đuôi file → sniff nội dung → hỏi người dùng | `filter/source/config/cache/typedetection.cxx` |
| `app` | Đăng ký module ứng dụng (writer/calc/…) với core: factory tạo document, bộ lọc, lệnh, menu | `sfx2/source/appl/module.cxx` |
| `config` | Cấu hình người dùng: file UTF-8 đơn giản trong thư mục cấu hình của từng OS (PLATFORMS.md §4); schema + giá trị mặc định | `officecfg/` (đơn giản hoá rất nhiều) |
| `recent` | Danh sách file gần đây | |
| `recovery` | Autosave định kỳ (worker) ra thư mục backup; đánh dấu phiên; khôi phục khi khởi động sau crash | `svx/source/dialog/docrecovery.cxx`, `framework/source/services/autorecovery.cxx` |
| `print` | Phân trang do app cung cấp qua `IPrintable { page_count, page_size, render(page, IRenderTarget) }`; backend in theo PLATFORMS.md §4 | `vcl/source/gdi/print*.cxx` |
| `pdf` | Xuất PDF dùng cùng `IPrintable` + backend PDF | `filter/source/pdf/` |

---

## Ứng dụng (ngoài core) — để tham khảo phạm vi

### `app/writer` (M9) ~ `sw`
Mô hình: `text_doc` của core + **cấu trúc trang** (page style: khổ giấy, lề, header/footer), bảng (lưới ô, mỗi ô là một `text_doc` con), danh sách đánh số, ảnh neo. Layout trang: chảy dòng từ `text` layout vào frame trang (widow/orphan cơ bản, ngắt trang thủ công). Filter: ODT/FODT/TXT.
Tham chiếu: `sw/source/core/layout/` (SwRootFrame, SwPageFrame, SwTextFrame), `sw/source/core/doc/`, `sw/source/filter/xml/`.

### `app/calc` (M10) ~ `sc`
Mô hình: sheet → cột → **khối liên tiếp cùng kiểu** (số / chuỗi / công thức / trống), giống `mdds::multi_type_vector`. Đồ thị phụ thuộc: interval tree cho listener vùng + đánh dấu dirty + tính lại theo thứ tự topo, phát hiện vòng (`Err:522`). Grid view: vẽ theo viewport, cache độ rộng cột/chiều cao hàng dạng `sc_btree` (tổng tiền tố). Filter: ODS/FODS/CSV.
Tham chiếu: `sc/source/core/data/column*.cxx`, `table*.cxx`, `sc/source/core/data/bcaslot.cxx`, `sc/source/ui/view/gridwin*.cxx`, `sc/source/filter/xml/`.

### `app/impress` (M12+) ~ `sd`
Tái sử dụng `gfx`, `text`, `odf`, `doc`; thêm mô hình đối tượng vẽ (shape) — nên đưa phần shape chung vào core module mới `draw` (~ `svx/svdraw`) khi bắt đầu Impress, vì Writer/Calc cũng sẽ cần (ảnh, hình vẽ).
