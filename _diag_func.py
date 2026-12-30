"""Diagnostic 12: single-step trace of one function."""
import sys

from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner
from _xdis import Disassembler

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

TARGET = int(sys.argv[1], 16) if len(sys.argv) > 1 else 0x140002250
MAXSTEPS = int(sys.argv[2], 16) if len(sys.argv) > 2 else 120

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)
runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator
dis = Disassembler(emu)

ENTRY = base + pe.optional_header.address_of_entry_point
log = []
state = {"inside": False, "left": 0}
_orig = emu.step


def traced():
    rip = emu.regs.get(15)
    if rip == TARGET:
        state["inside"] = True
    if state["inside"] and state["left"] < MAXSTEPS:
        log.append((rip, emu.regs.get(0), emu.regs.get(1)))
        state["left"] += 1
    _orig()


emu.step = traced
emu.regs.set(15, ENTRY)
emu.run(max_steps=60000, use_jit=False)

print(f"=== trace of {TARGET:#x} ===")
for i, (rip, rax, rcx) in enumerate(log[:MAXSTEPS]):
    try:
        nxt = emu._instruction_length(rip)
        text = dis._one(rip, nxt - rip)
    except Exception as exc:
        text = f"(decode error {exc!r})"
    print(f"  {i:3d} {rip:#x}: {text:<42} rax=0x{rax:x} rcx=0x{rcx:x}")
print(f"final rip={state['ret']}")
