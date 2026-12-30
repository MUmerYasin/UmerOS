"""Diagnostic 29: inspect the stack at the entry of the function that
returns to zero, and find its call sites.
"""
import struct
import sys

from compatibility.pe_loader import PeFile
from compatibility.wine_shim import WineShim, _missing_import_stub
from compatibility.win32_runner import Win32Runner
from compatibility.x86_runner import REG_RIP

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

FUNC = 0x1400072EC

shim = WineShim()
pe = PeFile.from_file(PATH)
loaded = shim.loader.resolve(pe)

resolved = {}
for entry in loaded.resolved_imports:
    key = (entry.dll.upper(),
           f"ordinal_{entry.ordinal}" if entry.name is None else entry.name)
    resolved[key] = entry.target

import_table = {}
for desc in loaded.imports:
    lib_map = {}
    for sym in desc.symbols:
        name = (f"ordinal_{sym.ordinal}" if sym.is_ordinal_only else sym.name)
        target = resolved.get((desc.name.upper(), name))
        if target is None:
            target = _missing_import_stub(f"{desc.name}!{name}")
        lib_map[name] = target
    import_table[desc.name.upper()] = lib_map

runner = Win32Runner(image_base=int(pe.optional_header.image_base),
                     imports=import_table)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator
entry_va = (int(pe.optional_header.image_base)
            + pe.optional_header.address_of_entry_point)
emu.regs.set(REG_RIP, entry_va)

base = int(pe.optional_header.image_base)
TEXT = next(s for s in pe.sections if s.name.startswith(".text"))
text_va = base + TEXT.virtual_address
blob = emu.mem.read(text_va, TEXT.raw_size)

print("direct call sites of 0x1400072ec:")
for i in range(len(blob) - 5):
    if blob[i] == 0xE8:
        disp = struct.unpack_from("<i", blob, i + 1)[0]
        if text_va + i + 5 + disp == FUNC:
            print(f"  {text_va + i:#x}")

hits = []
_orig = emu.step


def traced():
    rip = emu.regs.get(REG_RIP)
    if rip == FUNC:
        rsp = emu.regs.get(4)
        hits.append((emu.steps, rsp, emu.mem.read_u64(rsp),
                     emu.mem.read(rsp - 0x48, 0x60)))
    return _orig()


emu.step = traced
try:
    emu.run(max_steps=3_000_000, use_jit=False)
except Exception as exc:
    print(f"*** {type(exc).__name__}: {exc}")

for step, rsp, ret, frame in hits[:3]:
    print(f"\nentry at step {step}: rsp={rsp:#x} [rsp]={ret:#x}")
    print("  frame [-0x48 .. +0x18]:")
    for off in range(0, len(frame), 8):
        print(f"    [rsp{off - 0x48:+#06x}] = {int.from_bytes(frame[off:off + 8], 'little'):#018x}")
