"""Diagnostic: dump the vectorized memset path + trace route into AVX block."""
from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner
from compatibility.x86_runner import EmulatorHalt, EmulatorError

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)
runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator

print("=== vectorized memset path 0x14000E8E0..0x14000E9C0 ===")
blob = emu.mem.read(0x14000E8E0, 0xE0)
for i in range(0, len(blob), 16):
    ch = blob[i:i + 16]
    print(f"  {0x14000E8E0 + i:#010x}: " + " ".join(f"{b:02x}" for b in ch))

emu.regs.set(15, base + pe.optional_header.address_of_entry_point)

BREAK = 0x14000EA30
hist = []
_orig = emu.step


def traced():
    rip = emu.regs.get(15)
    hist.append(rip)
    if len(hist) > 60:
        hist.pop(0)
    if rip == BREAK and not hist[:-1][-1:]:
        pass
    return _orig()


first = {"done": False}
_orig2 = emu.step


def traced2():
    rip = emu.regs.get(15)
    hist.append(rip)
    if len(hist) > 60:
        hist.pop(0)
    if rip == BREAK and not first["done"]:
        first["done"] = True
        print("\n=== entering AVX block; last 60 rips ===")
        for r in hist:
            print(f"   {r:#x}")
        regs = {f"r{i}": emu.regs.get(i) for i in range(16)}
        print("\nregisters:")
        for k, v in regs.items():
            print(f"    {k:4} = {v:#x}")
    return _orig2()


emu.step = traced2

try:
    rc = emu.run(max_steps=40_000)
    print(f"\nrun() returned {rc} steps={emu.steps}")
except EmulatorHalt as h:
    print(f"\nEmulatorHalt code={h.code} steps={emu.steps}")
except EmulatorError as e:
    print(f"\nEmulatorError {e} steps={emu.steps}")
