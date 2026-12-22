# Semfice — Kiến trúc

## 1. Tổng quan phân tầng

```
┌────────────────────────────────────────────────────────────────────┐
│  Ứng dụng:   semwriter       semcalc       semimpress (sau)        │  app/*
├────────────────────────────────────────────────────────────────────┤
│  L7  doc      Document/View/Controller, filter registry, config    │  ~ sfx2, desktop, framework
│  L6  odf      ODF package, import/export style & nội dung chung    │  ~ package, xmloff
├────────────────────────────────────────────────────────────────────┤
│  L5  text     engine văn bản dùng chung (sửa + layout + vẽ)        │  ~ editeng
│  L5  formula  engine công thức dùng chung                          │  ~ formula, sc/.../interpr*
│  L5  ui       cửa sổ, sự kiện, widget, IME, clipboard              │  ~ vcl (phần window)
├────────────────────────────────────────────────────────────────────┤
│  L4  gfx      hình học, màu, render backend, font/shaping          │  ~ basegfx, drawinglayer, vcl (outdev)
│  L4  model    object model, property set, broadcaster, undo, style │  ~ svl, comphelper
├────────────────────────────────────────────────────────────────────┤
│  L3  i18n     Unicode, break iterator, locale, collation, numfmt   │  ~ i18npool, i18nutil, unotools, svl/numbers
│  L2  io       stream, zip, xml, crc, base64, url                   │  ~ tools/stream, package/zipapi, sax
│  L1  rt       chuỗi, container, số, log, assert                    │  ~ sal/rtl, o3tl, tools
│  L0  pal      bộ nhớ OS, file, thread, time, dll, cpuid            │  ~ sal/osl
└────────────────────────────────────────────────────────────────────┘
        Windows / Linux / macOS (chỉ pal và backend của gfx, ui được gọi)
```

Tất cả L0–L7 nằm trong thư viện **`semcore`** (`.dll`/`.so`/`.dylib`). Ứng dụng là file thực thi mỏng, kèm thư viện riêng tuỳ chọn để chia sẻ với plugin/test.

## 2. Quy tắc phụ thuộc (bắt buộc, CI kiểm tra)

1. Một module chỉ được gọi module ở **tầng thấp hơn**, trừ ngoại lệ khai trong `layers.toml`. Không vòng phụ thuộc.
2. Trong cùng tầng: `text` và `formula` **không** gọi nhau; `ui` không gọi `text`/`formula`. `model` và `gfx` độc lập.
3. **Chỉ** `pal`, `gfx/backend`, `ui/backend` được gọi API hệ điều hành. Mọi module khác dùng `pal`. HarfBuzz/FreeType chỉ gọi trong `gfx/font`.
4. Gọi ngược lên tầng trên **chỉ qua interface/callback** (listener, vtable), không gọi symbol trực tiếp.
5. Kiểm tra: `tools/check_deps.py` đọc khai báo `%depends` ở đầu mỗi file nguồn + bảng symbol ngoài, so với ma trận cho phép trong `tools/layers.toml`.

## 3. Cấu trúc repo

```
Semfice/
├─ api/                    # ĐẶC TẢ API (nguồn sự thật duy nhất)
│  ├─ core.api             #   phiên bản, khởi tạo, bảng hàm
│  ├─ rt.api, io.api, i18n.api, model.api, gfx.api, ui.api,
│  └─ text.api, formula.api, odf.api, doc.api
├─ include/
│  ├─ asm/                 # viết tay
│  │  ├─ kernel_x64.inc.S  #   macro kernel x86-64 (KFUNC/ENDFUNC)
│  │  ├─ kernel_a64.inc.S  #   macro kernel AArch64
│  │  ├─ assert.sinc       #   ASSERT, TRACE (chỉ bản debug)
│  │  └─ obj.sinc          #   header đối tượng, vtable, query
│  └─ gen/                 # SINH TỰ ĐỘNG — không sửa tay
│     ├─ semcore.h         #   header C (test, app viết C nếu có)
│     ├─ semcore.sinc      #   offset, hằng cho sasm (và .inc.S cho kernel)
│     └─ semcore.{def,map,exp}  # export cho 3 OS
├─ core/
│  ├─ pal/{win,linux,macos}/   rt/   io/   i18n/   model/
│  ├─ gfx/   ui/{win32,wayland,x11,appkit}/
│  ├─ text/  formula/  odf/  doc/
│  └─ core_init.sasm       # sc_core_open, dispatch CPU, bảng hàm
├─ app/
│  ├─ shared/              # khung ứng dụng chung (startup, crash handler)
│  ├─ writer/   calc/   impress/
├─ data/
│  ├─ ucd/                 # Unicode Character Database (input)
│  ├─ locale/              # locale data (từ Unicode CLDR)
│  └─ gen/                 # bảng nhị phân sinh ra (object chỉ đọc)
├─ tools/
│  ├─ sasmc/               # trình dịch sasm → .S (Python)
│  ├─ gen_api.py   gen_unicode.py   gen_locale.py   check_deps.py
│  ├─ check_unwind.py      lo_oracle.py (gọi soffice --headless)
│  └─ layers.toml
├─ tests/
│  ├─ harness/             # mini test framework C
│  ├─ unit/<module>/       # test C cho từng module
│  ├─ fuzz/                # target libFuzzer (clang)
│  ├─ golden/              # file mẫu + kết quả mong đợi
│  └─ bench/
├─ third_party/            # harfbuzz, freetype, LICENSES
├─ docs/
└─ build.sh
```

Quy ước file: `core/<module>/<module>_<chủđề>.sasm` (vd `core/rt/rt_str.sasm`); phần nóng viết tay có hậu tố mức ISA, vd `rt_str_v2.S`, `rt_str_v3.S`, `rt_str_v4.S`, `rt_str_neon.S`. Mỗi file ≤ ~1500 dòng.

## 4. Mô hình bộ nhớ

| Allocator | Dùng cho | Ghi chú |
|---|---|---|
| `sc_mem_alloc/free/realloc` | Mặc định | Size-class (16…2048 B) slab per-thread + large alloc qua `pal`. Căn 16 B |
| `sc_pool_*` | Đối tượng cùng kích thước số lượng lớn (node cây, cell) | Free-list, không thread-safe, thuộc một document |
| `sc_arena_*` | Dữ liệu tạm sống theo phiên (parse XML, layout một trang) | Bump allocator, giải phóng cả khối |
| Debug allocator (build `debug`) | Thay thế mặc định | Guard page sau mỗi block lớn, canary 16 B đầu/cuối, poison `0xDD` khi free, quarantine, báo leak khi `sc_core_close` kèm call-stack |

**Quy tắc sở hữu** (ghi trong spec API mỗi hàm bằng chú thích `@owns`, `@borrows`, `@returns_new`):
- Đối tượng có refcount: `*_acquire` / `*_release`. Hàm trả về đối tượng mới → người gọi sở hữu 1 tham chiếu.
- Chuỗi `sc_str*` bất biến, refcount, chia sẻ được giữa luồng.
- Buffer thô: người cấp phát chịu trách nhiệm giải phóng; không bao giờ giải phóng chéo allocator.

## 5. Mô hình đối tượng (COM-lite)

Thay UNO bằng mô hình interface tối thiểu, đủ để ứng dụng/plugin mở rộng core mà không vỡ ABI.

```
Đối tượng trong bộ nhớ:
  +0   vtbl*        ; trỏ tới vtable của interface chính
  +8   refcnt  (u32, atomic)
  +12  type_id (u32)        ; định danh kiểu cụ thể (debug, assert)
  +16  ... dữ liệu riêng

vtable (mọi interface đều bắt đầu bằng 3 slot):
  [0] query (self, iid:u64, out**) -> status
  [1] acquire (self) -> u32
  [2] release (self) -> u32
  [3..] phương thức riêng của interface
```

- Interface ID: hằng 64-bit sinh từ hash tên (`FNV-1a("sc.text.IParagraphs")`), định nghĩa trong spec `.api`.
- Kế thừa interface: vtable con chứa nguyên vtable cha ở đầu.
- Đối tượng hiện thực nhiều interface: các vtbl phụ đặt ở offset cố định, `query` trả con trỏ điều chỉnh (giống COM).
- **Không** dùng cho mọi thứ: hàm tiện ích, container, chuỗi là hàm C-ABI thường; interface chỉ dùng ở biên mở rộng (document, view, filter, listener, cell provider, render target, …).

## 6. Mô hình luồng

| Luồng | Trách nhiệm | Được chạm vào |
|---|---|---|
| UI (main) | Vòng lặp sự kiện, sửa model, layout, vẽ | Toàn bộ model của document |
| Worker pool (`sc_task_*`) | Load/save nền, tính công thức song song, layout trang ngoài màn hình, autosave | Chỉ dữ liệu được "mượn" read-only hoặc snapshot |
| I/O | Đọc file lớn, ghi recovery | Buffer riêng |

- Model **không thread-safe**; chỉ luồng UI ghi. Worker nhận snapshot hoặc khoá document read-lock (`sc_doc_lock_read`).
- Refcount atomic: tăng `relaxed`, giảm `release`, và `acquire` trước khi huỷ. Trên ARM sai thứ tự này gây lỗi thật. Các cấu trúc còn lại không atomic.
- Gửi kết quả về UI qua `sc_ui_post(callback, data)`: hàng đợi chung, backend đánh thức vòng lặp (`PostMessageW`, `eventfd`, `CFRunLoopSource`).

## 7. Mô hình lỗi

- Hàm có thể thất bại trả `sc_status` (i32): `0` = OK, `>0` = OK kèm thông tin (vd `SC_FALSE = 1`), `<0` = lỗi.
- Nhóm lỗi: `-1xx` chung (NOMEM, INVALID_ARG, NOT_IMPL), `-2xx` I/O, `-3xx` định dạng/parse, `-4xx` model, …, định nghĩa trong `api/core.api`.
- Chi tiết lỗi (vị trí parse, tên file) lưu thread-local: `sc_err_last(&info)`.
- Vi phạm hợp đồng (null không cho phép, index ngoài phạm vi) → `ASSERT` ở debug (dừng + log), **không** kiểm tra ở release trừ API ở biên ngoài (filter đọc file không tin cậy luôn kiểm tra).
- Crash thật: handler trong `app/shared` ghi dump (minidump trên Windows, signal handler trên Linux/macOS). File recovery do autosave ghi từ trước, không ghi trong handler.

## 8. Luồng dữ liệu mẫu: mở một file ODT

```
app/writer  ──► doc: sc_doc_load(url)
                 ├─ doc/filter: type detection (đuôi file + sniff "mimetype" trong zip)
                 ├─ odf/package: mở zip, đọc manifest.xml
                 ├─ io/xml: SAX parse styles.xml  ──► odf/styles  ──► model/stylepool
                 ├─ io/xml: SAX parse content.xml ──► IImportHandler của writer (callback lên app qua interface)
                 │                                     └─► text: tạo đoạn, run thuộc tính
                 └─ doc: tạo View ──► text/layout ──► gfx: vẽ lên render target của ui window
```

Điểm mấu chốt: `odf` biết cấu trúc ODF chung (style, font-face, meta, settings), còn phần nội dung riêng (`office:text`, `office:spreadsheet`) do ứng dụng đăng ký handler — giống cách `xmloff` uỷ quyền cho `sw`/`sc`.

## 9. Core phục vụ từng ứng dụng thế nào

| Nhu cầu | Writer | Calc | Impress (sau) | Module core |
|---|---|---|---|---|
| Văn bản có định dạng | Thân tài liệu | Nội dung ô, header/footer | Text box | `text` |
| Công thức | Field/bảng tính trong bảng | Trọng tâm | — | `formula` |
| Định dạng số/ngày | Field | Ô | — | `i18n/numfmt` |
| Style | Đoạn/ký tự/trang | Ô | Trang trình chiếu | `model/style` |
| Undo | ✓ | ✓ | ✓ | `model/undo` |
| Vẽ hình | Khung, ảnh | Biểu đồ (sau) | Trọng tâm | `gfx` |
| ODF | ODT | ODS | ODP | `odf` + handler của app |
| Tài liệu/cửa sổ/lệnh | ✓ | ✓ | ✓ | `doc`, `ui` |
