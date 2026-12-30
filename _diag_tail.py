"""Diagnostic 25: capture the tail of execution to find the current stall.

Replicates the exact import table ``wine_shim.execute()`` builds (real host
stubs), then records the last N instruction addresses so the hot loop can be
identified.
"""
import collections
import sys
import time

from compatibility.pe_loader import PeFile
from compatibility.wine_shim import WineShim, _missing_import_stub
from compatibility.win32_runner import Win32Runner
from compatibility.x86_runner import REG_RIP

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

STEPS = int(sys.argv[1]) if len(sys.argv) > 1 else 3_000_000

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

TAIL = collections.deque(maxlen=6000)
_orig = emu.step


def traced():
    TAIL.append((emu.regs.get(REG_RIP), emu.regs.get(4), emu.regs.get(1),
                 emu.regs.get(9), emu.regs.get(15)))
    return _orig()


emu.step = traced
t0 = time.time()
rc = emu.run(max_steps=STEPS, use_jit=False)
print(f"rc={rc} steps={emu.steps} final_rip={emu.regs.get(REG_RIP):#x} "
      f"elapsed={time.time() - t0:.1f}s")

print("\nlast 40 distinct addresses (execution tail):")
seen = []
for rip, _rsp, _rcx, _r9, _r15 in reversed(TAIL):
    if rip not in seen:
        seen.append(rip)
    if len(seen) >= 40:
        break
for rip in reversed(seen):
    print(f"  {rip:#014x}")

print("\nlast 30 instructions (rip, rsp, rcx, r9, r15):")
for rip, rsp, rcx, r9, r15 in list(TAIL)[-30:]:
    print(f"  {rip:#014x}  rsp={rsp:#x} rcx={rcx:#x} r9={r9:#x} r15={r15:#x}")

counts = collections.Counter(rip for rip, *_ in TAIL)
print("\nmost frequent addresses in the tail:")
for rip, n in counts.most_common(10):
    print(f"  {rip:#014x}  x{n}")
