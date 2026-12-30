"""Diagnostic: run the real binary with REAL host-library imports."""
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
try:
    rc = emu.run(max_steps=200_000)
    print("run() returned:", rc, "steps:", emu.steps,
          "rip:", hex(emu.regs.get(15)))
except EmulatorHalt as h:
    print("EmulatorHalt code=", h.code, "steps:", emu.steps,
          "rip:", hex(emu.regs.get(15)))
except EmulatorError as e:
    print("EmulatorError:", e, "steps:", emu.steps,
          "rip:", hex(emu.regs.get(15)))
