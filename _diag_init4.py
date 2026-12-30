"""Diagnostic 4: does the _initterm table get walked, JIT vs interpreter?"""
from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

TARGET_INIT = 0x14000A408
LIMIT_RVA = 0x1B630
TABLE_RVA = 0x1B638
TABLE_LO, TABLE_HI = 0x10290, 0x102C0


def run(use_jit: bool, max_steps: int = 400_000):
    pe = PeFile.from_file(PATH)
    base = int(pe.optional_header.image_base)
    runner = Win32Runner(image_base=base, imports=None)
    runner.load_pe(pe, raw_image=pe.raw)
    emu = runner.emulator

    hits = []
    reads = []
    inner = emu.mem

    real_read_u64 = inner.read_u64

    def read_u64(addr):
        if base + TABLE_LO <= addr < base + TABLE_HI:
            reads.append((addr - base, emu.regs.get(15)))
        return real_read_u64(addr)

    inner.read_u64 = read_u64

    _orig = emu.step

    def traced():
        rip = emu.regs.get(15)
        if rip == TARGET_INIT:
            hits.append(emu.steps)
        return _orig()

    emu.step = traced
    emu.regs.set(15, base + pe.optional_header.address_of_entry_point)
    try:
        rc = emu.run(max_steps=max_steps, use_jit=use_jit)
    except Exception as exc:
        rc = f"EXC {exc!r}"
    limit = inner.read_u32(base + LIMIT_RVA)
    table = inner.read_u64(base + TABLE_RVA)
    print(f"\n### use_jit={use_jit}: rc={rc} steps={emu.steps}")
    print(f"    initializer hits      : {len(hits)} {hits[:5]}")
    print(f"    _initterm table reads : {len(reads)} "
          f"{[(hex(a), hex(r)) for a, r in reads[:8]]}")
    print(f"    limit   RVA 0x{LIMIT_RVA:05x} = {limit}")
    print(f"    table   RVA 0x{TABLE_RVA:05x} = {table:#x}")
    print(f"    final rip              = {emu.regs.get(15):#x}")
    return emu


if __name__ == "__main__":
    run(use_jit=False)
    run(use_jit=True)
