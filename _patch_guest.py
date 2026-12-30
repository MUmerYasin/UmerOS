"""One-shot patch: guest-memory channel + guest heap in x86_runner."""
import io

PATH = r"compatibility\x86_runner.py"

SUBS = [
    # ---- 1. import threading ----------------------------------------
    ("""import logging
import struct
from dataclasses import dataclass, field""",
     """import logging
import struct
import threading
from dataclasses import dataclass, field"""),

    # ---- 2. guest context -------------------------------------------
    ("""#: VEX map numbers (the low five bits of the first VEX byte).
VEX_MAP_0F = 1""",
     """class _GuestContext(threading.local):
    \"\"\"Thread-local holder for the emulator that is currently running
    guest code.

    Win32 stubs are ordinary Python functions whose arguments arrive in
    registers.  A number of them also have to touch the *guest's* own
    memory -- reading a string buffer, filling an output array,
    allocating from the guest heap -- and the only way to reach that
    memory is through the emulator that is currently executing.
    \"\"\"

    emulator: Optional[\"Emulator\"] = None


_GUEST_CONTEXT = _GuestContext()


def current_emulator() -> Optional[\"Emulator\"]:
    \"\"\"Return the emulator whose guest code is calling a Win32 stub.

    Returns ``None`` when the stub is invoked outside of any guest
    execution -- for example straight from a unit test.
    \"\"\"
    return _GUEST_CONTEXT.emulator


#: VEX map numbers (the low five bits of the first VEX byte).
VEX_MAP_0F = 1"""),

    # ---- 3. Emulator.__init__: heap parameters ----------------------
    ("""    def __init__(self, *, code: bytes = b"",
                 base: int = 0x400000,
                 stack_top: int = 0x7FFF_0000,
                 stack_size: int = 0x40000) -> None:""",
     """    def __init__(self, *, code: bytes = b"",
                 base: int = 0x400000,
                 stack_top: int = 0x7FFF_0000,
                 stack_size: int = 0x40000,
                 heap_base: int = 0x1000_0000,
                 heap_size: int = 0x0400_0000) -> None:"""),

    # ---- 4. Emulator.__init__: heap state ---------------------------
    ("""        # Model of the time-stamp counter (RDTSC).
        self._tsc = 0""",
     """        # Model of the time-stamp counter (RDTSC).
        self._tsc = 0
        # Guest heap.  ``HeapAlloc`` hands out addresses from this
        # region so that the guest can actually read and write the
        # memory it asked for.
        self.heap_base = heap_base
        self.heap_size = heap_size
        self._heap_next = heap_base
        self._heap_blocks: Dict[int, int] = {}

    # ------------------------------------------------------------------
    # Guest heap
    # ------------------------------------------------------------------

    def heap_alloc(self, size: int) -> int:
        \"\"\"Allocate ``size`` bytes of guest memory.

        Returns the guest address of the block, or ``0`` when the heap
        is exhausted.  Blocks are 16-byte aligned and are never reused;
        that is enough for a compatibility layer and keeps the
        bookkeeping trivial.
        \"\"\"
        if size < 0:
            return 0
        size = (size + 15) & ~15
        if size == 0:
            size = 16
        if self._heap_next + size > self.heap_base + self.heap_size:
            log.debug(\"guest heap exhausted (%d bytes)\", self.heap_size)
            return 0
        addr = self._heap_next
        self._heap_next += size
        self._heap_blocks[addr] = size
        return addr

    def heap_free(self, addr: int) -> bool:
        \"\"\"Release a block obtained from :meth:`heap_alloc`.\"\"\"
        return self._heap_blocks.pop(addr, None) is not None

    def heap_block_size(self, addr: int) -> int:
        \"\"\"Return the size of a heap block, or ``0`` if unknown.\"\"\"
        return self._heap_blocks.get(addr, 0)"""),

    # ---- 5. _invoke_thunk: publish the guest context ---------------
    ("""        if sig is None:
            result = callable_()
        else:
            params = list(sig.parameters.values())
            n_params = len(params)
            if n_params == 0:
                result = callable_()
            elif (n_params == 1
                  and params[0].name in ("emu", "emulator")
                  and params[0].kind is not _inspect.Parameter.VAR_POSITIONAL):
                # The stub explicitly asks for the emulator object (for
                # example ``_install_missing_stub``).  Only such stubs
                # receive it -- every other stub is a Win32-style
                # function whose arguments live in the registers.
                result = callable_(self)
            elif (n_params == 1
                  and params[0].kind is _inspect.Parameter.VAR_POSITIONAL):
                # ``*args`` style stub: hand over every integer register.
                result = callable_(rcx, rdx, r8, r9)
            else:
                # Win32-style stub: forward the caller-supplied
                # registers.  A single-argument API such as
                # ``ExitProcess(code)`` must see RCX, not the emulator.
                args = (rcx, rdx, r8, r9)[:n_params]
                result = callable_(*args)""",
     """        # Publish the emulator so that a stub which needs to read or
        # write guest memory can find it through
        # ``x86_runner.current_emulator()``.
        previous_emulator = _GUEST_CONTEXT.emulator
        _GUEST_CONTEXT.emulator = self
        try:
            if sig is None:
                result = callable_()
            else:
                params = list(sig.parameters.values())
                n_params = len(params)
                if n_params == 0:
                    result = callable_()
                elif (n_params == 1
                      and params[0].name in ("emu", "emulator")
                      and params[0].kind
                      is not _inspect.Parameter.VAR_POSITIONAL):
                    # The stub explicitly asks for the emulator object
                    # (for example ``_install_missing_stub``).  Only such
                    # stubs receive it -- every other stub is a
                    # Win32-style function whose arguments live in the
                    # registers.
                    result = callable_(self)
                elif (n_params == 1
                      and params[0].kind
                      is _inspect.Parameter.VAR_POSITIONAL):
                    # ``*args`` style stub: hand over every integer
                    # register.
                    result = callable_(rcx, rdx, r8, r9)
                else:
                    # Win32-style stub: forward the caller-supplied
                    # registers.  A single-argument API such as
                    # ``ExitProcess(code)`` must see RCX, not the
                    # emulator.
                    args = (rcx, rdx, r8, r9)[:n_params]
                    result = callable_(*args)
        finally:
            _GUEST_CONTEXT.emulator = previous_emulator"""),
]

src = io.open(PATH, encoding="utf-8").read()
for old, new in SUBS:
    if src.count(old) != 1:
        raise SystemExit(f"expected exactly one match, got {src.count(old)}"
                         f" for:\n{old[:90]}")
    src = src.replace(old, new)
io.open(PATH, "w", encoding="utf-8", newline="").write(src)
print("patched", len(SUBS), "sites")
