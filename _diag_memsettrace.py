"""Diagnostic: trace every instruction from the memset entry to the AVX block."""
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
        if state["n"] <= 70:
            print(f"  {rip:#x}  rax={emu.regs.get(0):#x} rcx={emu.regs.get(1):#x} "
                  f"rdx={emu.regs.get(2):#x} r8={emu.regs.get(8):#x} "
                  f"r9={emu.regs.get(9):#x} r10={emu.regs.get(10):#x} "
                  f"r11={emu.regs.get(11):#x} r12={emu.regs.get(12):#x}")
        if rip == BLOCK:
            state["done"] = True
            print("  --- reached AVX block ---")
    return _orig()


emu.step = traced

try:
    rc = emu.run(max_steps=90_000)
    print(f"\nrun() returned {rc} steps={emu.steps}")
except EmulatorHalt as h:
    print(f"\nEmulatorHalt code={h.code} steps={emu.steps}")
except EmulatorError as e:
    print(f"\nEmulatorError {e} steps={emu.steps}")
