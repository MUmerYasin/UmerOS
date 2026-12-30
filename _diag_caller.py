"""Diagnostic: caller context + emulator's own instruction boundaries."""
from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)
runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator
emu.regs.set(15, base + pe.optional_header.address_of_entry_point)
emu.run(max_steps=200_000)

print("=== caller bytes around 0x140006069 (return addr on stack) ===")
data = emu.mem.read(0x140006030, 0x90)
for row in range(0, len(data), 16):
    addr = 0x140006030 + row
    print(f"  {addr:#x}: {data[row:row+16].hex(' ')}")

print()
print("=== emulator's own instruction boundaries inside the loop ===")
rip = emu.regs.get(15)
# Rewind to the loop start by scanning back for the known loop head.
for cand in range(0x14000EA30, 0x14000EA60):
    pass
emu.regs.set(15, 0x14000EA30)
seq = []
for _ in range(16):
    r = emu.regs.get(15)
    seq.append(r)
    emu.step()
print("  rip sequence:")
for r in seq:
    print(f"    {r:#x}   bytes: {emu.mem.read(r, 10).hex(' ')}")
