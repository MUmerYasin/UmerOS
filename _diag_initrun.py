"""Diagnostic: does the table initializer ever execute?"""
import struct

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

TEXT = next(s for s in pe.sections if s.name.startswith(".text"))
text_va = base + TEXT.virtual_address
blob = emu.mem.read(text_va, TEXT.raw_size)

for tgt, label in ((0x14000A408, "table initializer"),
                   (0x14000A400, "thunk (mov cl,1)"),
                   (0x14000A240, "jmp target of the thunk")):
    hits = []
    for i in range(len(blob) - 5):
        if blob[i] != 0xE8:
            continue
        disp = struct.unpack_from("<i", blob, i + 1)[0]
        if text_va + i + 5 + disp == tgt:
            hits.append(text_va + i)
    print(f"{label} {tgt:#x}: {len(hits)} call site(s) "
          f"{[hex(h) for h in hits[:8]]}")

WATCH = {0x14000A408, 0x14000A400, 0x14000A240, 0x14000A43F,
         0x14000A52E, 0x14000A533, 0x14000CC88}
seen = {}
_orig = emu.step


def traced():
    rip = emu.regs.get(15)
    if rip in WATCH and rip not in seen:
        seen[rip] = emu.steps
        print(f"  step {emu.steps}: reached {rip:#x}")
    return _orig()


emu.step = traced
try:
    rc = emu.run(max_steps=400_000)
    print(f"run() returned {rc} steps={emu.steps}")
except EmulatorHalt as h:
    print(f"*** EmulatorHalt {h.code!r} steps={emu.steps}")
except EmulatorError as e:
    print(f"*** EmulatorError {e!r} steps={emu.steps}")

print("\nreached:", {hex(k): v for k, v in sorted(seen.items())})
