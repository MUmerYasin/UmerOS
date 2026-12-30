"""Diagnostic: find callers of 0x14000CC88 and identify its callees."""
import struct

from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)
runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator

TEXT = next(s for s in pe.sections if s.name.startswith(".text"))
blob = emu.mem.read(base + TEXT.virtual_address, TEXT.raw_size)
text_va = base + TEXT.virtual_address


def scan_calls(target):
    hits = []
    for i in range(len(blob) - 5):
        if blob[i] != 0xE8:
            continue
        disp = struct.unpack_from("<i", blob, i + 1)[0]
        if text_va + i + 5 + disp == target:
            hits.append(text_va + i)
    return hits


for tgt, label in ((0x14000CC88, "the spin-loop function"),
                   (0x1400085D0, "the ecx=8 callee"),
                   (0x14000652C, "callee inside the loop"),
                   (0x14000D6A3, "callee inside the loop (flags set)")):
    callers = scan_calls(tgt)
    print(f"\n{label} {tgt:#x}: {len(callers)} call site(s)")
    for c in callers:
        print(f"   called from {c:#x}")
        ctx = emu.mem.read(c - 0x18, 0x30)
        print("     bytes: " + " ".join(f"{b:02x}" for b in ctx))
    print(f"   first bytes at the target: "
          + " ".join(f"{b:02x}" for b in emu.mem.read(tgt, 0x20)))
