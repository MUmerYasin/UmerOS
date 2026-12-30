"""Diagnostic: dump the table-populating function and find the limit writer."""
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

TEXT = next(s for s in pe.sections if s.name.startswith(".text"))
text_va = base + TEXT.virtual_address
blob = emu.mem.read(text_va, TEXT.raw_size)

print("=== all RIP-relative stores to RVA 0x1B630 / 0x1B638 ===")
for i in range(len(blob) - 7):
    for op in (0x89, 0xC7):
        if blob[i] != op:
            continue
        modrm = blob[i + 1]
        if (modrm & 0xC7) != 0x05:
            continue
        disp = struct.unpack_from("<i", blob, i + 2)[0]
        dest = text_va + i + 6 + disp - base
        if dest in (0x1B630, 0x1B638):
            print(f"  {text_va + i:#x}: {blob[i]:02x} {modrm:02x} "
                  f"-> RVA {dest:#x} (len 6)")

print("\n=== function region 0x14000A400..0x14000A530 ===")
for off in range(0x14000A400, 0x14000A530, 16):
    ch = emu.mem.read(off, 16)
    print(f"  {off:#010x}: " + " ".join(f"{b:02x}" for b in ch))
