"""Diagnostic 18: dump the memset jump table and its target blocks."""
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

TABLE_RVA = 0x17A80
print("=== jump table at RVA 0x17a80 ===")
for i in range(10):
    off = TABLE_RVA + i * 4
    val = struct.unpack_from("<i", emu.mem.read(base + off, 4))[0]
    print(f"  [{i}] RVA 0x{off:05x} -> offset 0x{val & 0xFFFFFFFF:08x} "
          f"= VA 0x{base + val:#x}")

print("\n=== block at each table entry ===")
for i in range(10):
    off = TABLE_RVA + i * 4
    val = struct.unpack_from("<i", emu.mem.read(base + off, 4))[0]
    target = base + val
    print(f"\n  --- entry[{i}] -> {target:#x} ---")
    for addr, size, text in dis.disasm(target, 0x40):
        raw = emu.mem.read(addr, size)
        print(f"    {addr:#x}: {raw.hex(' '):<24} {text}")
