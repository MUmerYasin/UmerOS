"""Diagnostic: dump the callee, .data globals, and the raw IAT bytes."""
from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner
from compatibility.pe_imports import parse_imports

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

raw = open(PATH, "rb").read()
pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)
runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator

TEXT = next(s for s in pe.sections if s.name.startswith(".text"))
DATA = next(s for s in pe.sections if s.name.startswith(".data"))


def dump(va, n, label=""):
    print(f"\n=== {label} @ {va:#x} ===")
    blob = emu.mem.read(va, n)
    for i in range(0, n, 16):
        ch = blob[i:i + 16]
        print(f"  {va + i:#010x}: " + " ".join(f"{b:02x}" for b in ch))


dump(0x1400085D0, 0x80, "callee of `call 0x1400085d0` (ecx=8)")
dump(base + 0x1B600, 0x80, ".data globals region")

print("\n=== KERNEL32 import descriptor ===")
for desc in parse_imports(pe):
    if desc.name.upper().startswith("KERNEL32"):
        print(f"  dll={desc.name!r} first_thunk={desc.first_thunk:#x} "
              f"symbols={len(desc.symbols)}")
        for i, s in enumerate(desc.symbols[:24]):
            print(f"    [{i:2d}] {s.name} slot={desc.first_thunk + i * 8:#x}"
                  f" val={emu.mem.read_u64(base + desc.first_thunk + i * 8):#x}")
        break

print("\n=== raw bytes of the IAT around 0x10090 ===")
off = TEXT.raw_offset  # .text only; compute from file via rva
for rva in range(0x10088, 0x100A8, 8):
    fo = None
    for sec in pe.sections:
        if sec.virtual_address <= rva < sec.virtual_address + sec.raw_size:
            fo = sec.raw_offset + (rva - sec.virtual_address)
    fb = raw[fo:fo + 8].hex(" ") if fo is not None else "?"
    print(f"  RVA {rva:#x}: file={fb}  emu={emu.mem.read(base + rva, 8).hex(' ')}")
