"""Diagnostic: find the instruction that writes the CRT loop's limit global."""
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

LIMIT = base + 0x1B630
TABLE = base + 0x1B638

events = []
_orig = emu.step


def traced():
    rip = emu.regs.get(15)
    before_limit = emu.mem.read_u8(LIMIT)
    before_limit4 = emu.mem.read_u32(LIMIT)
    before_table = emu.mem.read_u64(TABLE)
    try:
        _orig()
    finally:
        after_limit4 = emu.mem.read_u32(LIMIT)
        after_table = emu.mem.read_u64(TABLE)
        if after_limit4 != before_limit4 or after_table != before_table:
            events.append((emu.steps, rip, before_limit4, after_limit4,
                           before_table, after_table))


emu.step = traced

try:
    rc = emu.run(max_steps=400_000)
    print(f"run() returned {rc} steps={emu.steps}")
except EmulatorHalt as h:
    print(f"*** EmulatorHalt code={h.code!r} steps={emu.steps}")
except EmulatorError as e:
    print(f"*** EmulatorError {e!r} steps={emu.steps}")

print(f"\nwrites to the limit/table globals: {len(events)}")
for steps, rip, bl, al, bt, at in events[:20]:
    print(f"  step {steps}: rip={rip:#x} limit {bl:#x}->{al:#x}  "
          f"table {bt:#x}->{at:#x}")

# Also record the very first time the spin loop is entered.
spins = []
_orig2 = emu.step


def traced2():
    rip = emu.regs.get(15)
    if rip == 0x14000CCB3 and len(spins) < 3:
        spins.append((emu.steps, emu.regs.get(3), emu.regs.get(11),
                      emu.regs.get(12)))
    return _orig2()


emu.step = traced2
print(f"\nfinal rip = {emu.regs.get(15):#x}")
