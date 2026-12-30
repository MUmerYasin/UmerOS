"""Diagnostic: clean trace with JIT disabled + instruction-length oracle."""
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

print("=== _instruction_length oracle ===")
for va in (0x14000e840, 0x14000e85e, 0x14000e85f, 0x14000e863,
           0x14000e867, 0x14000e86d, 0x14000e870, 0x14000e8f0,
           0x14000e8f4, 0x14000e906, 0x14000e930, 0x14000e932):
    try:
        n = emu._instruction_length(va)
        print(f"   {va:#x} -> len {n - va} (next {n:#x})")
    except Exception as exc:
        print(f"   {va:#x} -> ERROR {exc}")

emu.regs.set(15, base + pe.optional_header.address_of_entry_point)

ENTRY = 0x14000E840
BLOCK = 0x14000EA30
state = {"in": False, "n": 0, "done": False}
_orig = emu.step


def traced():
    rip = emu.regs.get(15)
    if rip == ENTRY:
        state["in"] = True
    if state["in"] and not state["done"]:
        state["n"] += 1
        if state["n"] <= 60:
            print(f"  {rip:#x}  rcx={emu.regs.get(1):#x} rdx={emu.regs.get(2):#x} "
                  f"r8={emu.regs.get(8):#x} r9={emu.regs.get(9):#x} "
                  f"r10={emu.regs.get(10):#x} r11={emu.regs.get(11):#x}")
        if rip == BLOCK:
            state["done"] = True
            print("  --- reached AVX block ---")
    return _orig()


emu.step = traced

try:
    rc = emu.run(max_steps=90_000, use_jit=False)
    print(f"\nrun() returned {rc} steps={emu.steps}")
except EmulatorHalt as h:
    print(f"\nEmulatorHalt code={h.code} steps={emu.steps}")
except EmulatorError as e:
    print(f"\nEmulatorError {e} steps={emu.steps}")
