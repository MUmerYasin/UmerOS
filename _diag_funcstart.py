"""Diagnostic 20: find the function entry and callers for an address."""
import struct
import sys

from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")
ADDR = int(sys.argv[1], 16)

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)
runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator

TEXT = next(s for s in pe.sections if s.name.startswith(".text"))
text_va = base + TEXT.virtual_address
blob = emu.mem.read(text_va, TEXT.raw_size)

off = ADDR - text_va
i = off
while i > 0 and blob[i - 1] in (0xCC, 0x90):
    i -= 1
entry = text_va + i
print(f"address       : {ADDR:#x}")
print(f"entry (cc run): {entry:#x}")

calls = []
for k in range(len(blob) - 5):
    if blob[k] != 0xE8:
        continue
    disp = struct.unpack_from("<i", blob, k + 1)[0]
    if text_va + k + 5 + disp == entry:
        calls.append(text_va + k)
print(f"call sites    : {[hex(c) for c in calls[:10]]}")
for c in calls[:6]:
    fs = text_va
    j = c - text_va
    while j > 0 and blob[j - 1] in (0xCC, 0x90):
        j -= 1
    fs = text_va + j
    print(f"   caller at {c:#x} (func {fs:#x})")
