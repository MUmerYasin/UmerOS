"""Diagnostic 16: log every memset call (dest, fill, count, caller)."""
from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

MEMSET = 0x14000E840

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)
runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator

calls = []
_orig = emu.step


def traced():
    rip = emu.regs.get(15)
    if rip == MEMSET:
        rsp = emu.regs.get(4)
        ret = emu.mem.read_u64(rsp)
        calls.append((emu.steps, emu.regs.get(1), emu.regs.get(2) & 0xFF,
                      emu.regs.get(8), ret))
    return _orig()


emu.step = traced
emu.regs.set(15, base + pe.optional_header.address_of_entry_point)
emu.run(max_steps=400_000, use_jit=False)

print(f"steps={emu.steps} memset calls={len(calls)}")
for step, dest, fill, count, ret in calls[:25]:
    print(f"  step {step:7d} dest={dest:#018x} fill={fill:#04x} "
          f"count={count:#018x} caller={ret:#x}")
