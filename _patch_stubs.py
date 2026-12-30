"""One-shot patch: make the Win32 stubs guest-memory aware."""
import io

PATH = r"compatibility\win_kernel32.py"

SUBS = [
    # ---- 1. import the guest context --------------------------------
    ("""from .winerror import""",
     """from .winerror import"""),

    # ---- 2. guest helpers -------------------------------------------
    ("""class PseudoHandle:""",
     """def _guest_emulator():
    \"\"\"Return the emulator whose guest code is calling us, if any.\"\"\"
    from .x86_runner import current_emulator
    return current_emulator()


def _guest_memory():
    \"\"\"Return the guest's memory object, or ``None`` outside a guest.\"\"\"
    emu = _guest_emulator()
    return emu.mem if emu is not None else None


def _guest_read(addr, length: int) -> bytes:
    \"\"\"Read ``length`` bytes from the guest address ``addr``.\"\"\"
    mem = _guest_memory()
    if mem is None or not isinstance(addr, int) or addr < 0:
        return b""
    if length < 0:
        length = 0
    try:
        return mem.read(addr, length)
    except Exception:                    # pragma: no cover - defensive
        return b""


def _guest_write(addr, data: bytes) -> int:
    \"\"\"Write ``data`` to the guest address ``addr``.

    Returns the number of bytes written, or ``0`` when there is no
    guest to write to.
    \"\"\"
    mem = _guest_memory()
    if mem is None or not isinstance(addr, int) or addr < 0:
        return 0
    try:
        mem.write(addr, data)
    except Exception:                    # pragma: no cover - defensive
        return 0
    return len(data)


def _guest_alloc(size: int) -> int:
    \"\"\"Allocate ``size`` bytes of guest memory and return the address.\"\"\"
    emu = _guest_emulator()
    if emu is None:
        return 0
    return emu.heap_alloc(size)


def _guest_string(text: str, wide: bool = False) -> int:
    \"\"\"Copy ``text`` into guest memory and return its address.\"\"\"
    blob = text.encode("utf-16-le") if wide else text.encode("utf-8")
    if wide:
        blob += b"\\x00\\x00"
    addr = _guest_alloc(len(blob))
    if not addr:
        return 0
    _guest_write(addr, blob)
    return addr


class PseudoHandle:"""),

    # ---- 3. HeapAlloc ------------------------------------------------
    ("""def HeapAlloc(heap: int, flags: int, size: int) -> int:
    return _store_handle(
        _new_handle("mem", f"<{size} bytes>", data=bytearray(size)),
    )""",
     """def HeapAlloc(heap: int, flags: int, size: int) -> int:
    \"\"\"Win32 ``HeapAlloc`` -- allocate from the guest heap.

    Inside a running guest the allocation has to be a real guest
    address, otherwise the caller would write into memory that the
    emulator knows nothing about.
    \"\"\"
    addr = _guest_alloc(size)
    if addr:
        return addr
    return _store_handle(
        _new_handle("mem", f"<{size} bytes>", data=bytearray(size)),
    )"""),

    # ---- 4. HeapFree -------------------------------------------------
    ("""def HeapFree(heap: int, flags: int, mem: int) -> bool:
    return _close_handle(mem)""",
     """def HeapFree(heap: int, flags: int, mem: int) -> bool:
    \"\"\"Win32 ``HeapFree`` -- release a guest heap block.\"\"\"
    emu = _guest_emulator()
    if emu is not None and emu.heap_block_size(mem):
        return emu.heap_free(mem)
    return _close_handle(mem)"""),

    # ---- 5. HeapSize -------------------------------------------------
    ("""def HeapSize(heap: int, flags: int, ptr: int) -> int:
    \"\"\"Win32 ``HeapSize`` -- return a fake size of 16 bytes.\"\"\"
    return 16""",
     """def HeapSize(heap: int, flags: int, ptr: int) -> int:
    \"\"\"Win32 ``HeapSize`` -- return the size of the guest block.\"\"\"
    emu = _guest_emulator()
    if emu is not None:
        size = emu.heap_block_size(ptr)
        if size:
            return size
    return 16"""),

    # ---- 6. HeapReAlloc ----------------------------------------------
    ("""def HeapReAlloc(heap: int, flags: int, ptr: int, size: int) -> int:
    \"\"\"Win32 ``HeapReAlloc`` -- return the original pointer (no-op).\"\"\"
    return ptr""",
     """def HeapReAlloc(heap: int, flags: int, ptr: int, size: int) -> int:
    \"\"\"Win32 ``HeapReAlloc`` -- grow/shrink a guest heap block.\"\"\"
    emu = _guest_emulator()
    if emu is not None:
        old_size = emu.heap_block_size(ptr)
        if old_size:
            new_ptr = emu.heap_alloc(size)
            if not new_ptr:
                return 0
            keep = min(old_size, size)
            emu.mem.write(new_ptr, emu.mem.read(ptr, keep))
            emu.heap_free(ptr)
            return new_ptr
    return ptr"""),

    # ---- 7. MultiByteToWideChar --------------------------------------
    ("""def MultiByteToWideChar(cp: int, flags: int, src: bytes,
                        src_len: int, dst: int = 0, dst_len: int = 0) -> int:
    \"\"\"Win32 ``MultiByteToWideChar`` -- return the number of wide chars.\"\"\"
    try:
        text = src[:src_len].decode("cp" + str(cp) if cp else "ascii",
                                       errors="replace")
    except (LookupError, UnicodeDecodeError):
        text = src[:src_len].decode("ascii", errors="replace")
    return len(text)""",
     """def MultiByteToWideChar(cp: int, flags: int, src,
                        src_len: int, dst: int = 0, dst_len: int = 0) -> int:
    \"\"\"Win32 ``MultiByteToWideChar`` -- convert a byte string to UTF-16.

    ``src`` is a guest address when a guest is running; ``dst`` is the
    guest buffer that receives the result.  With ``dst_len == 0`` the
    function only reports the required size, exactly like Win32.
    \"\"\"
    if isinstance(src, int):
        data = _guest_read(src, src_len)
    else:
        data = bytes(src)[:src_len]
    try:
        text = data.decode("cp" + str(cp) if cp else "ascii",
                           errors="replace")
    except (LookupError, UnicodeDecodeError):
        text = data.decode("ascii", errors="replace")
    if dst and dst_len:
        blob = text.encode("utf-16-le")[:dst_len * 2]
        _guest_write(dst, blob)
    return len(text)"""),

    # ---- 8. WideCharToMultiByte --------------------------------------
    ("""def WideCharToMultiByte(cp: int, flags: int, src: str,
                        src_len: int, dst: int = 0, dst_len: int = 0,
                        default_char: int = 0,
                        used_default: int = 0) -> int:""",
     """def WideCharToMultiByte(cp: int, flags: int, src,
                        src_len: int, dst: int = 0, dst_len: int = 0,
                        default_char: int = 0,
                        used_default: int = 0) -> int:"""),
]

src = io.open(PATH, encoding="utf-8").read()
for old, new in SUBS:
    if src.count(old) != 1:
        raise SystemExit(f"expected exactly one match, got {src.count(old)}"
                         f" for:\n{old[:90]}")
    src = src.replace(old, new)
io.open(PATH, "w", encoding="utf-8", newline="").write(src)
print("patched", len(SUBS), "sites")
