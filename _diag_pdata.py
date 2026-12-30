"""Diagnostic 26: anchor on .pdata to find the real instruction alignment.

``0F C1`` with a memory operand is not a valid CRT instruction, so the
decoder is probably starting mid-instruction.  The ``.pdata`` section holds
RUNTIME_FUNCTION entries, which give exact function boundaries -- a reliable
alignment anchor.
"""
import struct
import sys

from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

TARGET = int(sys.argv[1], 0) if len(sys.argv) > 1 else 0x140007977

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)
runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator
mem = emu.mem

pdata = next(s for s in pe.sections if s.name.startswith(".pdata"))
blob = mem.read(base + pdata.virtual_address, pdata.raw_size)

entries = []
for off in range(0, len(blob) - 11, 12):
    begin, end, unwind = struct.unpack_from("<III", blob, off)
    entries.append((begin, end, unwind))
print(f".pdata entries: {len(entries)}")

target_rva = TARGET - base
owner = None
for begin, end, unwind in entries:
    if begin <= target_rva < end:
        owner = (begin, end, unwind)
        break
if owner is None:
    print(f"no .pdata entry covers RVA {target_rva:#x}")
    # nearest anyway
    owner = min(entries, key=lambda e: abs(e[0] - target_rva))

begin, end, unwind = owner
print(f"function: {base + begin:#x} .. {base + end:#x} "
      f"(unwind {base + unwind:#x})")

start = base + begin
size = min(end - begin, 0x200)
raw = mem.read(start, size)
print(f"\nraw bytes from {start:#x}:")
for i in range(0, len(raw), 16):
    chunk = raw[i:i + 16]
    print(f"  {start + i:#014x}  {chunk.hex(' ')}")

import _xdis

d = _xdis.Disassembler(emu)
print(f"\ndisassembly from the function entry {start:#x}:")
for addr, ln, text in d.disasm(start, size):
    mark = "  <<<" if addr <= TARGET < addr + ln else ""
    print(f"  {addr:#014x}  {ln:2d}  {text}{mark}")
    if addr > TARGET + 0x20:
        break
