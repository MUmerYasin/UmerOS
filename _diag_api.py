"""Diagnostic: log every host API call (name + args) during execution."""
import functools

from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner
from compatibility import dll_loader
from compatibility.x86_runner import EmulatorHalt, EmulatorError

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)

CALLS = []


def make_logger(name):
    def wrapper(*args, **kwargs):
        CALLS.append((name, args, kwargs))
        return None
    return wrapper


# Build a wrapped import table keyed exactly like Win32Runner expects.
wrapped = {}
for libname, exports in dll_loader.HOST_LIBRARIES.items():
    up = libname.upper()
    if up in wrapped:
        continue
    wrapped[up] = {sym: make_logger(f"{libname}!{sym}")
                   for sym in exports}

runner = Win32Runner(image_base=base, imports=wrapped)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator
emu.regs.set(15, base + pe.optional_header.address_of_entry_point)

try:
    rc = emu.run(max_steps=200_000)
    print(f"run() returned {rc} steps={emu.steps}")
except EmulatorHalt as h:
    print(f"EmulatorHalt code={h.code} steps={emu.steps}")
except EmulatorError as e:
    print(f"EmulatorError {e} steps={emu.steps}")

print(f"total API calls: {len(CALLS)}")
for i, (name, args, kwargs) in enumerate(CALLS):
    print(f"  [{i:3d}] {name} args={args} kwargs={kwargs}")
