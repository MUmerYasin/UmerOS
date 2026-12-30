"""Diagnostic 9: disassemble the CRT startup region."""
import sys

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

REGIONS = [
    (0x1400011B0, 0x180, "__scrt_common_main_seh"),
    (0x1400013A0, 0x090, "caller of isa_available_init"),
    (0x1400018F0, 0x0A0, "__isa_available_init"),
]

if len(sys.argv) > 1:
    REGIONS = [(int(sys.argv[1], 16), int(sys.argv[2], 16),
                sys.argv[3] if len(sys.argv) > 3 else "region")]

for start, ln, name in REGIONS:
    print(f"\n===== {name} @ {start:#x} =====")
    for addr, size, text in dis.disasm(start, ln):
        raw = emu.mem.read(addr, size)
        print(f"  {addr:#x}: {raw.hex(' '):<26} {text}")
