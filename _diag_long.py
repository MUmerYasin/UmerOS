"""Diagnostic: long run of the real binary with API call tracing."""
import sys
import time

from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner
from compatibility import dll_loader
from compatibility.x86_runner import EmulatorHalt, EmulatorError

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

STEPS = int(sys.argv[1]) if len(sys.argv) > 1 else 2_000_000

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)

CALLS = []


def make_logger(name):
    def wrapper(*args, **kwargs):
        CALLS.append(name)
        return None
    return wrapper


wrapped = {}
for libname, exports in dll_loader.HOST_LIBRARIES.items():
    up = libname.upper()
    if up in wrapped:
        continue
    wrapped[up] = {sym: make_logger(f"{libname}!{sym}") for sym in exports}

runner = Win32Runner(image_base=base, imports=wrapped)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator
emu.regs.set(15, base + pe.optional_header.address_of_entry_point)

t0 = time.time()
try:
    rc = emu.run(max_steps=STEPS)
    print(f"run() returned {rc} steps={emu.steps} "
          f"elapsed={time.time() - t0:.1f}s")
except EmulatorHalt as h:
    print(f"*** EmulatorHalt code={h.code} steps={emu.steps} "
          f"elapsed={time.time() - t0:.1f}s")
except EmulatorError as e:
    print(f"*** EmulatorError {e} steps={emu.steps} "
          f"elapsed={time.time() - t0:.1f}s")

print(f"final rip = {emu.regs.get(15):#x}")
print(f"API calls ({len(CALLS)}):")
for i, n in enumerate(CALLS):
    print(f"  [{i:3d}] {n}")
