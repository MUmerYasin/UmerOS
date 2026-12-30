"""Diagnostic: dump the spin-loop code + find the caller path."""
import sys

from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner
from compatibility.x86_runner import EmulatorHalt, EmulatorError

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)
runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator

for va, n, label in ((0x14000CC80, 0xC0, "spin loop region"),
                     (0x14000CD10, 0x40, "after the loop")):
    print(f"\n=== {label} @ {va:#x} ===")
    blob = emu.mem.read(va, n)
    for i in range(0, n, 16):
        ch = blob[i:i + 16]
        print(f"  {va + i:#010x}: " + " ".join(f"{b:02x}" for b in ch))

# Trace backwards: where did we come from before entering the spin loop?
emu.regs.set(15, base + pe.optional_header.address_of_entry_point)
LOOP = 0x14000CCB3
hist = []
_orig = emu.step


def traced():
    rip = emu.regs.get(15)
    hist.append(rip)
    if len(hist) > 120:
        hist.pop(0)
    return _orig()


emu.step = traced
try:
    rc = emu.run(max_steps=300_000)
    print(f"\nrun() returned {rc} steps={emu.steps}")
except EmulatorHalt as h:
    print(f"\n*** EmulatorHalt {h.code!r} steps={emu.steps}")
except EmulatorError as e:
    print(f"\n*** EmulatorError {e!r} steps={emu.steps}")

print("\nlast 120 rips (unique, in order):")
seen = set()
uniq = []
for r in hist:
    if r not in seen:
        seen.add(r)
        uniq.append(r)
for r in uniq:
    print(f"   {r:#x}")
