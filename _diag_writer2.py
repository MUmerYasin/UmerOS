"""Diagnostic: find writers of RVA 0x1B638 and dump the spin function's caller."""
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

TARGETS = {0x1B638: "table pointer", 0x1B630: "limit"}

print("=== RIP-relative stores targeting the loop globals ===")
for i in range(len(blob) - 7):
    # 48 89 /r  with modrm mod=00 rm=101 (RIP-relative)
    if blob[i] != 0x48 or blob[i + 1] not in (0x89, 0x8B, 0xC7, 0x01, 0x29):
        continue
    modrm = blob[i + 2]
    if (modrm & 0xC7) != 0x05:      # mod=00, rm=101
        continue
    disp = struct.unpack_from("<i", blob, i + 3)[0]
    dest = text_va + i + 7 + disp - base
    if dest in TARGETS:
        print(f"  {text_va + i:#x}: opcode {blob[i]:02x} {blob[i+1]:02x} "
              f"{modrm:02x} -> RVA {dest:#x} ({TARGETS[dest]})")

print("\n=== the spin function's single caller ===")
CALLER = 0x14000A533
print("bytes at the call site:",
      " ".join(f"{b:02x}" for b in emu.mem.read(CALLER, 12)))
print("\ncaller function (0x14000A500..0x14000A570):")
for off in range(0x14000A500, 0x14000A570, 16):
    ch = emu.mem.read(off, 16)
    print(f"  {off:#010x}: " + " ".join(f"{b:02x}" for b in ch))

print("\n=== static table at 0x14001AED0 (.data) ===")
for off in range(0x14001AED0, 0x14001AED0 + 0x90, 8):
    val = emu.mem.read_u64(off)
    print(f"  {off:#x}: {val:#x}")
