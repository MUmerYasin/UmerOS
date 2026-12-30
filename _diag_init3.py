"""Diagnostic 3: the .rdata pointer table around RVA 0x102b0, whether it is
read at runtime, and the instruction trace of the callee at 0x14000A240."""
import struct

from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)
runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator

# ---------------------------------------------------------------- 1. table
print("=== section table ===")
for s in pe.sections:
    print(f"  {s.name.strip():<10} rva=0x{s.virtual_address:06x} "
          f"vsize=0x{s.virtual_size:06x} raw=0x{s.raw_size:06x}")

RDATA = next(s for s in pe.sections if s.name.startswith(".rdata"))
print("\n=== .rdata qwords 0x10260..0x10300 ===")
for off in range(0x10260, 0x10300, 8):
    val = struct.unpack_from("<Q", emu.mem.read(base + off, 8))[0]
    tag = ""
    if base + 0x1000 <= val < base + 0x200000:
        tag = "  <-- code ptr"
    elif 0x140000000 <= val < 0x150000000:
        tag = "  <-- code ptr?"
    print(f"  RVA 0x{off:06x}: 0x{val:016x}{tag}")

# ------------------------------------------------- 2. is the table read?
WATCH_LO, WATCH_HI = base + 0x10240, base + 0x10320
reads = []


class WatchMem:
    """Transparent proxy that records reads inside the watch window."""

    def __init__(self, inner):
        self._inner = inner

    def read(self, addr, n):
        data = self._inner.read(addr, n)
        if addr < WATCH_HI and addr + n > WATCH_LO:
            reads.append((addr, n, data))
        return data

    def read_u8(self, addr):
        return self._inner.read_u8(addr)

    def read_u32(self, addr):
        v = self._inner.read_u32(addr)
        if WATCH_LO <= addr < WATCH_HI:
            reads.append((addr, 4, v.to_bytes(4, "little")))
        return v

    def read_u64(self, addr):
        v = self._inner.read_u64(addr)
        if WATCH_LO <= addr < WATCH_HI:
            reads.append((addr, 8, v.to_bytes(8, "little")))
        return v

    def write(self, *a):
        return self._inner.write(*a)

    def write_u8(self, *a):
        return self._inner.write_u8(*a)

    def write_u32(self, *a):
        return self._inner.write_u32(*a)

    def write_u64(self, *a):
        return self._inner.write_u64(*a)


inner_mem = emu.mem
emu.mem = WatchMem(inner_mem)

# --------------------------------------------------------- 3. trace callee
CALLEE = 0x14000A240
trace = []
_in_callee = [False]
_orig = emu.step


def traced():
    rip = emu.regs.get(15)
    before = rip
    _orig()
    after = emu.regs.get(15)
    if before == CALLEE:
        _in_callee[0] = True
    if _in_callee[0]:
        trace.append((before, after))
        if after < CALLEE or after > CALLEE + 0x400:
            _in_callee[0] = False


emu.step = traced
emu.regs.set(15, base + pe.optional_header.address_of_entry_point)
rc = emu.run(max_steps=400_000)
emu.mem = inner_mem

print(f"\n=== run rc={rc} steps={emu.steps} ===")
print(f"reads inside .rdata watch window: {len(reads)}")
for addr, n, data in reads[:20]:
    print(f"  {addr:#x} n={n} {data.hex(' ')}")

print(f"\n=== trace from {CALLEE:#x} ({len(trace)} steps) ===")
for i, (before, after) in enumerate(trace[:120]):
    if 0 < after - before <= 15:
        length = after - before
        kind = "seq"
    else:
        length = None
        kind = f"br->{after:#x}"
    raw = emu.mem.read(before, min(length or 8, 15))
    print(f"  {i:3d} {before:#x}: {raw.hex(' '):<24} {kind}")
    if after < before and after != before + length:
        break
