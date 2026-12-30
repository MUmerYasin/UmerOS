"""Diagnostic: byte-exact dump + VEX length check for the AVX store run."""
from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)
runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator

print("=== byte-exact 0x14000EA00..0x14000EA40 ===")
for off in range(0, 0x40):
    va = 0x14000EA00 + off
    print(f"  {va:#x}: {emu.mem.read_u8(va):02x}")

print("\n=== VEX length probes ===")
for va in (0x14000EA06, 0x14000EA0D, 0x14000EA14, 0x14000EA19,
           0x14000EA1A, 0x14000EA1E, 0x14000EA22):
    b = emu.mem.read(va, 8).hex(" ")
    print(f"  {va:#x}: bytes {b}")
    # Use the emulator's own decoder to find the next instruction.
    emu.regs.set(15, va)
    saved = list(emu.regs.get(i) for i in range(16))
    try:
        emu.step()
        nxt = emu.regs.get(15)
        print(f"        step() -> next {nxt:#x} (len {nxt - va})")
    except Exception as exc:
        print(f"        step() raised {exc!r}")
    for i in range(16):
        emu.regs.set(i, saved[i])
