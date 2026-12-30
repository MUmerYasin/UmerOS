"""Diagnostic: log every Win32 thunk call the binary makes.

Run:  python _diag_calls.py [max_steps]
"""
import sys

from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

max_steps = int(sys.argv[1]) if len(sys.argv) > 1 else 2_000_000

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)
runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator

entry = base + pe.optional_header.address_of_entry_point
emu.regs.set(15, entry)

calls = []
orig_invoke = emu._invoke_thunk


def traced(addr):
    info = emu._thunks.get(addr)
    if info:
        calls.append((emu.steps, info[0]))
    return orig_invoke(addr)


emu._invoke_thunk = traced

rc = None
err = None
try:
    rc = emu.run(max_steps=max_steps)
except Exception as exc:
    err = exc

print(f"rc {rc}  err {err!r}")
print(f"steps {emu.steps}  exit_code {emu.exit_code}  stopped {emu.stopped}")
print(f"final rip {emu.regs.get(15):#x}")
print()
print(f"{len(calls)} thunk calls:")
for step, name in calls:
    print(f"  step {step:>9}  {name}")
