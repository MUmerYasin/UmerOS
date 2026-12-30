"""Diagnostic 23: disassemble the trampoline and its caller; find the IAT target."""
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
mem = emu.mem

import _xdis

d = _xdis.Disassembler(emu)


def show(start, length, title):
    print(f"\n=== {title}  ({start:#x} .. {start + length:#x}) ===")
    for addr, ln, text in d.disasm(start, length):
        print(f"  {addr:#014x}  {ln:2d}  {text}")


print("sections:")
for s in pe.sections:
    print(f"  {s.name!r:12} va={s.virtual_address:#x} vsz={s.virtual_size:#x} "
          f"raw={s.raw_size:#x} rawptr={s.raw_offset:#x}")

show(0x140008F80, 0xE0, "outer function around 0x140008FC0")
show(0x140007EC0, 0x90, "trampoline 0x140007EC0")

# What is at 0x14000900d?
raw = mem.read(0x140009000, 0x60)
print("\nbytes at 0x140009000:")
print(raw.hex(" "))
print("ascii:", "".join(chr(b) if 32 <= b < 127 else "." for b in raw))

# The trampoline ends in jmp [rip+disp]; find the IAT slot and resolve it.
print("\nIAT resolution:")
try:
    resolved = runner.loader.resolve(pe)
    for rva, sym in sorted(resolved.resolved_imports.items()):
        pass
except Exception as exc:  # pragma: no cover - diagnostics only
    print("  resolve failed:", exc)
