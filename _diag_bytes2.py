"""Diagnostic 19: raw bytes around the memset block terminator."""
from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)
runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator

for a in range(0x14000EA10, 0x14000EA40, 16):
    data = emu.mem.read(a, 16)
    hexed = data.hex(" ")
    print(f"{a:#x}: {hexed}")
