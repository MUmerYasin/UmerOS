"""Diagnostic 13: watch the _initterm guard global and the ISA level."""
from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)
runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator
mem = emu.mem

GUARD_RVA = 0x1BB90        # __scrt_is_managed_app
ISA_RVA = 0x1A0B0
ISA2_RVA = 0x1A0B4

print("initial values (as loaded from the image):")
for name, rva in (("guard 0x1BB90", GUARD_RVA),
                  ("isa    0x1A0B0", ISA_RVA),
                  ("isa2   0x1A0B4", ISA2_RVA)):
    print(f"  {name}: {mem.read_u32(base + rva):#x}")

writes = []
real_write_u32 = mem.write_u32
real_write_u64 = mem.write_u64


def w32(addr, val):
    if base + 0x1A000 <= addr < base + 0x1C000:
        writes.append((addr - base, val & 0xFFFFFFFF, 32))
    return real_write_u32(addr, val)


def w64(addr, val):
    if base + 0x1A000 <= addr < base + 0x1C000:
        writes.append((addr - base, val & 0xFFFFFFFFFFFFFFFF, 64))
    return real_write_u64(addr, val)


mem.write_u32 = w32
mem.write_u64 = w64

hits = []
_orig = emu.step


def traced():
    rip = emu.regs.get(15)
    if rip == 0x1400011E1:
        hits.append((emu.steps, mem.read_u32(base + GUARD_RVA)))
    return _orig()


emu.step = traced
emu.regs.set(15, base + pe.optional_header.address_of_entry_point)
emu.run(max_steps=400_000, use_jit=False)

print(f"\nguard checks at 0x1400011e1: {hits}")
print(f"final guard value: {mem.read_u32(base + GUARD_RVA):#x}")
print(f"final isa  0x1A0B0: {mem.read_u32(base + ISA_RVA):#x}")
print(f"final isa2 0x1A0B4: {mem.read_u32(base + ISA2_RVA):#x}")
print(f"\n.data writes ({len(writes)}):")
for rva, val, n in writes[:40]:
    print(f"  RVA 0x{rva:05x} = 0x{val:x} ({n}-bit)")
