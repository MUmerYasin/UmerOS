"""Diagnostic 21: map IAT slots to import names."""
from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)
runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator

thunks = {addr: name for addr, (name, _fn) in emu._thunks.items()}
print("=== IAT map ===")
for rva in range(0x10000, 0x10200, 8):
    val = emu.mem.read_u64(base + rva)
    name = thunks.get(val)
    if name:
        print(f"  IAT 0x{rva:05x} -> {name}")
