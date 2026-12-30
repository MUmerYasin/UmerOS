"""Diagnostic: compare emulator memory vs file at the loop, and decode
the instruction the emulator claims to execute there."""
from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

raw = open(PATH, "rb").read()
pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)

runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator

TEXT = next(s for s in pe.sections if s.name.startswith(".text"))
print(f".text RVA={TEXT.virtual_address:#x} raw_off={TEXT.raw_offset:#x} "
      f"raw_size={TEXT.raw_size:#x} vsize={TEXT.virtual_size:#x}")


def file_at(va, n):
    rva = va - base
    off = TEXT.raw_offset + (rva - TEXT.virtual_address)
    return raw[off:off + n]


for va in (0x14000ea20, 0x14000ea30, 0x14000ea2e):
    print(f"\nVA {va:#x}")
    print("   file:", file_at(va, 0x40).hex(" "))
    print("   emu :", emu.mem.read(va, 0x40).hex(" "))
    print("   same:", file_at(va, 0x40) == emu.mem.read(va, 0x40))

# Ask the emulator for its own idea of the instruction length.
print("\n_instruction_length at various addresses:")
for va in (0x14000ea2e, 0x14000ea30, 0x14000ea32, 0x14000ea34):
    try:
        n = emu._instruction_length(va)
    except Exception as exc:
        n = f"<{exc}>"
    print(f"   {va:#x} -> {n}")
