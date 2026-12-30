"""Diagnostic: dump the code regions around the memset loop and its caller."""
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


def dump(va, n, label=""):
    rva = va - base
    off = TEXT.raw_offset + (rva - TEXT.virtual_address)
    blob = emu.mem.read(va, n)
    print(f"\n=== {label} @ {va:#x} ===")
    for i in range(0, n, 16):
        chunk = blob[i:i + 16]
        hexs = " ".join(f"{b:02x}" for b in chunk)
        print(f"  {va + i:#010x}: {hexs}")


# The AVX memset function region.
dump(0x14000E9C0, 0xE0, "region containing the memset loop")

# The caller (return address on stack was 0x140006069).
dump(0x140006030, 0x60, "caller around return addr 0x140006069")

# r14 points here (rdata?).
dump(0x140012A08, 0x40, "r14 target")

# The dispatcher region found earlier (RVA 0xea7a).
dump(0x14000EA70, 0x40, "loop tail")
