"""Diagnostic 28: find where control leaves the PE image.

Records the last instructions executed before RIP moves outside the mapped
image, so the offending call/return can be identified.
"""
import collections
import sys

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

image_lo = int(pe.optional_header.image_base)
image_hi = image_lo + 0x20000
thunks = set(emu._thunks)

hist = collections.deque(maxlen=400)
escape = {"done": False}
_orig = emu.step


def traced():
    rip = emu.regs.get(REG_RIP)
    hist.append((emu.steps, rip, emu.regs.get(4), emu.regs.get(1),
                 emu.regs.get(2), emu.regs.get(3)))
    if (not escape["done"]
            and not (image_lo <= rip < image_hi)
            and rip not in thunks):
        escape["done"] = True
        escape["rip"] = rip
        escape["hist"] = list(hist)
        raise KeyboardInterrupt("escaped the image")
    return _orig()


emu.step = traced
try:
    emu.run(max_steps=STEPS, use_jit=False)
    print("run finished without escaping the image")
except KeyboardInterrupt as exc:
    print(f"*** {exc} at rip={escape['rip']:#x}")
except Exception as exc:
    print(f"*** {type(exc).__name__}: {exc} at rip={emu.regs.get(REG_RIP):#x}")
    escape["hist"] = list(hist)

print(f"steps={emu.steps} final_rip={emu.regs.get(REG_RIP):#x}")
print("\nlast instructions before the escape "
      "(step, rip, rsp, rcx, rdx, rbx):")
for row in hist:
    step, rip, rsp, rcx, rdx, rbx = row
    tag = ""
    if rip in thunks:
        tag = f"  <thunk {emu._thunks[rip][0]}>"
    print(f"  {step:8d} {rip:#014x} rsp={rsp:#x} rcx={rcx:#x} "
          f"rdx={rdx:#x} rbx={rbx:#x}{tag}")

if escape.get("done"):
    bad = escape["rip"]
    print(f"\nbytes at the escape target {bad:#x}:")
    try:
        print(" ", emu.mem.read(bad, 48).hex(" "))
    except Exception as exc:
        print("  (unreadable)", exc)
