"""Diagnostic 17: detailed register trace of one function."""
import sys

from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner
from _xdis import Disassembler

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

TARGET = int(sys.argv[1], 16)
MAXSTEPS = int(sys.argv[2], 16)
ONLY = int(sys.argv[3], 16) if len(sys.argv) > 3 else 0

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)
runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator
dis = Disassembler(emu)

ENTRY = base + pe.optional_header.address_of_entry_point
log = []
state = {"left": 0}
_orig = emu.step


def traced():
    rip = emu.regs.get(15)
    if rip == TARGET:
        state["left"] = 1
    if state["left"] and state["left"] <= MAXSTEPS:
        log.append((emu.regs.get(1), emu.regs.get(2), emu.regs.get(8),
                    emu.regs.get(9), emu.regs.get(10), emu.regs.get(15)))
        state["left"] += 1
    return _orig()


emu.step = traced
emu.regs.set(15, ENTRY)
emu.run(max_steps=400_000, use_jit=False)

print(f"=== {TARGET:#x} ===")
for i, (rcx, rdx, r8, r9, r10, rip) in enumerate(log):
    if ONLY and rip != ONLY:
        continue
    try:
        nxt = emu._instruction_length(rip)
        text = dis._one(rip, nxt - rip)
        raw = emu.mem.read(rip, nxt - rip)
    except Exception as exc:
        text, raw = f"(err {exc!r})", b""
    print(f"  {i:3d} {rip:#x}: {raw.hex(' '):<22} {text:<34} "
          f"rcx={rcx:#x} rdx={rdx:#x} r8={r8:#x} r9={r9:#x} r10={r10:#x}")
