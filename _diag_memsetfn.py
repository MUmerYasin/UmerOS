"""Diagnostic 15: find the memset entry point and its callers."""
import struct

from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner
from _xdis import Disassembler

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)
runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator
dis = Disassembler(emu)

TEXT = next(s for s in pe.sections if s.name.startswith(".text"))
text_va = base + TEXT.virtual_address
blob = emu.mem.read(text_va, TEXT.raw_size)

LOOP = 0x14000EA30
off = LOOP - text_va
i = off
while i > 0 and blob[i - 1] in (0xCC, 0x90):
    i -= 1
print(f"nearest CC/90 boundary before the loop: {text_va + i:#x}")

# The function entry is a bit further back; look for the standard
# prologue (push rbx / sub rsp) within the preceding 0x120 bytes.
print("\n--- candidates ---")
for start in range(text_va + i - 0x120, LOOP, 0x10):
    raw = emu.mem.read(start, 8)
    if raw[:1] in (0x55, 0x53, 0x56, 0x57) and raw[1:2] == b"\x48":
        print(f"  possible entry {start:#x}: {raw.hex(' ')}")

print("\n--- disassembly from 0x14000e9c0 ---")
for addr, size, text in dis.disasm(0x14000E9C0, 0x70):
    raw = emu.mem.read(addr, size)
    print(f"  {addr:#x}: {raw.hex(' '):<26} {text}")
