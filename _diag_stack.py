"""Diagnostic 8: trace context around the length mismatch at 0x7ffed3a0."""
from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)
runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator

ENTRY = base + pe.optional_header.address_of_entry_point
pairs = []
_orig = emu.step


def traced():
    before = emu.regs.get(15)
    _orig()
    pairs.append((before, emu.regs.get(15)))


emu.step = traced
emu.regs.set(15, ENTRY)
emu.run(max_steps=6000, use_jit=False)

for i, (before, after) in enumerate(pairs):
    if 0x10000000 <= before < base:
        lo = max(0, i - 18)
        print(f"--- first stack-region execution at step {i} ---")
        for j in range(lo, min(len(pairs), i + 4)):
            b, a = pairs[j]
            raw = emu.mem.read(b, 15)
            print(f"  {j:5d} {b:#018x}: {raw[:10].hex(' '):<32} -> {a:#x}"
                  f"  (rsp={emu.regs.get(4):#x})")
        break
else:
    print("no stack-region execution found in the first 6000 steps")

print("\n=== byte at 0x7ffed3a0 ===")
print(emu.mem.read(0x7ffed3a0, 16).hex(" "))
print("rsp =", hex(emu.regs.get(4)))
