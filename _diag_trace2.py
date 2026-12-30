"""Diagnostic: locate the dispatch code + trace the tail of execution.

1. Locate the jump-table dispatcher byte pattern in .text.
2. Run the binary and record the last N instructions (rip + regs).
"""
import sys

from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner
from compatibility.x86_runner import EmulatorHalt, EmulatorError

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

raw = open(PATH, "rb").read()
pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)

# --- 1. find the dispatcher pattern in the file -----------------------
PATTERN = bytes.fromhex("4d8d481f4983e1e04d8bd949c1eb05")
hits = []
for sec in pe.sections:
    blob = raw[sec.raw_offset:sec.raw_offset + sec.raw_size]
    idx = 0
    while True:
        i = blob.find(PATTERN, idx)
        if i < 0:
            break
        hits.append((sec.virtual_address + i, sec.name))
        idx = i + 1
print("dispatcher pattern hits (RVA, section):")
for rva, name in hits:
    print(f"   RVA {rva:#x} -> VA {base + rva:#x}  [{name}]")

# --- 2. trace the tail -----------------------------------------------
runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator
emu.regs.set(15, base + pe.optional_header.address_of_entry_point)

TRACE = []
_orig_step = emu.step


def traced_step():
    rip = emu.regs.get(15)
    TRACE.append((rip, emu.regs.get(0), emu.regs.get(1), emu.regs.get(2),
                  emu.regs.get(10)))
    if len(TRACE) > 400:
        del TRACE[0]
    return _orig_step()


emu.step = traced_step

try:
    rc = emu.run(max_steps=200_000)
    print(f"run() returned {rc} steps={emu.steps}")
except EmulatorHalt as h:
    print(f"EmulatorHalt code={h.code} steps={emu.steps}")
except EmulatorError as e:
    print(f"EmulatorError {e} steps={emu.steps}")

print(f"\nfinal rip = {emu.regs.get(15):#x}")
print("\nlast 120 instructions (rip, rax, rcx, rdx, r10):")
for rip, rax, rcx, rdx, r10 in TRACE[-120:]:
    print(f"  {rip:#x}  rax={rax:#x} rcx={rcx:#x} rdx={rdx:#x} r10={r10:#x}")

# unique rip histogram of the trace tail
from collections import Counter
cnt = Counter(t[0] for t in TRACE)
print("\ntop rip in trace tail:")
for rip, n in cnt.most_common(12):
    print(f"  {rip:#x}  x{n}")
