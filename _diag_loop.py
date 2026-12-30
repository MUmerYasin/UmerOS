"""Diagnostic: inspect the AVX memcpy loop the binary parks in.

Run:  python _diag_loop.py
"""
from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)
runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator

entry = base + pe.optional_header.address_of_entry_point
emu.regs.set(15, entry)

LOOP = 0x14000EA30

# Run until we are inside the loop.
emu.run(max_steps=200_000)
print(f"steps {emu.steps}  rip {emu.regs.get(15):#x}")
if not (LOOP - 0x200 <= emu.regs.get(15) <= LOOP + 0x400):
    print("NOT in the expected loop region; rip =",
          hex(emu.regs.get(15)))
else:
    print("in loop region")
    print("registers at loop entry:")
    for i in range(16):
        v = emu.regs.get(i)
        print(f"  r{i:<2} = {v:#018x}")
    print(f"  rsp = {emu.regs.get(4):#x}")
    print()
    print("loop bytes (0x14000ea00 .. 0x14000eb00):")
    data = emu.mem.read(0x14000EA00, 0x100)
    for row in range(0, len(data), 16):
        addr = 0x14000EA00 + row
        chunk = data[row:row + 16]
        print(f"  {addr:#x}: {chunk.hex(' ')}")

    # Is it making progress?  Watch r8/r1/r2 over 200k steps.
    print()
    print("progress (every 200k steps):")
    for _ in range(6):
        before = (emu.regs.get(1), emu.regs.get(2), emu.regs.get(8))
        emu.run(max_steps=200_000)
        after = (emu.regs.get(1), emu.regs.get(2), emu.regs.get(8))
        print(f"  steps {emu.steps:>9} rip {emu.regs.get(15):#x} "
              f"rcx {after[0]:#x} rdx {after[1]:#x} r8 {after[2]:#x} "
              f"changed={before != after}")
