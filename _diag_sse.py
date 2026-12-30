"""Diagnostic 27: which SSE/MMX instructions does the CRT actually execute?

Records every executed instruction's address and length, then classifies the
ones that decode to a two-byte (0F) opcode together with their legacy
prefixes.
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

seen = collections.Counter()
sites = collections.defaultdict(set)
_orig = emu.step


def traced():
    rip = emu.regs.get(REG_RIP)
    ln = emu._instruction_length(rip)
    if ln:
        seen[(rip, ln)] += 1
    return _orig()


emu.step = traced
error = None
try:
    rc = emu.run(max_steps=STEPS, use_jit=False)
    print(f"rc={rc} steps={emu.steps} final_rip={emu.regs.get(REG_RIP):#x}")
except Exception as exc:
    error = exc
    print(f"*** {type(exc).__name__}: {exc}  at rip={emu.regs.get(REG_RIP):#x}")

print(f"distinct instructions executed: {len(seen)}")

# Classify the two-byte opcodes together with their legacy prefixes.
twobyte = collections.Counter()
for (rip, ln), count in seen.items():
    raw = emu.mem.read(rip, ln)
    i = 0
    pfx = ""
    while i < len(raw) and raw[i] in (0x66, 0xF2, 0xF3, 0xF0, 0x2E, 0x36,
                                      0x3E, 0x26, 0x64, 0x65):
        pfx += f"{raw[i]:02x} "
        i += 1
    if i < len(raw) and raw[i] == 0x0F and i + 1 < len(raw):
        key = f"{pfx}0F {raw[i + 1]:02X}"
        twobyte[key] += count
        sites[key].add(rip)

print("\ntwo-byte opcodes executed (prefix + 0F xx):")
for key, count in twobyte.most_common():
    addrs = sorted(sites[key])
    print(f"  {key:16s} x{count:<8d} sites: "
          + ", ".join(f"{a:#x}" for a in addrs[:4])
          + (" ..." if len(addrs) > 4 else ""))

# Also: one-byte opcodes that are SSE-only (0x60-0x6F arithmetic).
onebyte = collections.Counter()
for (rip, ln), count in seen.items():
    raw = emu.mem.read(rip, ln)
    if raw and 0x60 <= raw[0] <= 0x6F:
        onebyte[f"{raw[0]:02X}"] += count
if onebyte:
    print("\nMMX one-byte opcodes executed:")
    for key, count in onebyte.most_common():
        print(f"  {key}  x{count}")
