"""Diagnostic: log the .data reads the CRT spin loop performs."""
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

LO = base + 0x1B000
HI = base + 0x1C000
reads = []
_read_u32 = emu.mem.read_u32
_read_u64 = emu.mem.read_u64


def r32(addr):
    if LO <= addr < HI:
        reads.append(("u32", addr, emu.steps, _read_u32(addr)))
    return _read_u32(addr)


def r64(addr):
    if LO <= addr < HI:
        reads.append(("u64", addr, emu.steps, _read_u64(addr)))
    return _read_u64(addr)


emu.mem.read_u32 = r32
emu.mem.read_u64 = r64

_orig = emu.step
state = {"n": 0}


def traced():
    rip = emu.regs.get(15)
    if 0x14000CCAB <= rip <= 0x14000CCF0 and state["n"] < 40:
        state["n"] += 1
        print(f"  rip={rip:#x} ebx={emu.regs.get(3):#x} "
              f"rbx={emu.regs.get(11):#x} r12={emu.regs.get(12):#x}")
    return _orig()


emu.step = traced

try:
    rc = emu.run(max_steps=400_000)
    print(f"run() returned {rc} steps={emu.steps}")
except EmulatorHalt as h:
    print(f"*** EmulatorHalt {h.code!r} steps={emu.steps}")
except EmulatorError as e:
    print(f"*** EmulatorError {e!r} steps={emu.steps}")

print(f"\n.data reads ({len(reads)}):")
seen = set()
for kind, addr, step, val in reads:
    key = (kind, addr)
    if key in seen:
        continue
    seen.add(key)
    print(f"  {kind} RVA {addr - base:#x} = {val:#x} (first at step {step})")
