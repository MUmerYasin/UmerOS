"""Diagnostic 14: where does the time go?  Histogram of hot addresses."""
from collections import Counter

from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)
runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator

hist = Counter()
regs_at_end = {}
_orig = emu.step


def traced():
    hist[emu.regs.get(15)] += 1
    return _orig()


emu.step = traced
emu.regs.set(15, base + pe.optional_header.address_of_entry_point)
emu.run(max_steps=400_000, use_jit=False)

print(f"steps={emu.steps}")
print("\ntop 15 hot addresses:")
for addr, n in hist.most_common(15):
    print(f"  {addr:#x}: {n}")
print("\nregisters:")
for i, name in enumerate(["rax", "rcx", "rdx", "rbx", "rsp", "rbp",
                           "rsi", "rdi", "r8", "r9", "r10", "r11",
                           "r12", "r13", "r14", "r15"]):
    print(f"  {name} = {emu.regs.get(i):#018x}")
print(f"ymm0 = {emu.ymm[0]:#x}")
