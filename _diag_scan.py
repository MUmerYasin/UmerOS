"""Diagnostic 5: static scan for code referencing the _initterm table and
the two globals, plus the enclosing function and its call sites."""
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
text_va = base + TEXT.virtual_address
blob = emu.mem.read(text_va, TEXT.raw_size)
N = len(blob)


def func_start_of(addr):
    """Walk back over 0xCC padding to the start of the function."""
    off = addr - text_va
    i = off
    while i > 0 and blob[i - 1] in (0xCC, 0x90):
        i -= 1
    return text_va + i


def call_sites(target):
    out = []
    for k in range(N - 5):
        if blob[k] != 0xE8:
            continue
        disp = struct.unpack_from("<i", blob, k + 1)[0]
        if text_va + k + 5 + disp == target:
            out.append(text_va + k)
    return out


def scan(targets, label):
    print(f"\n=== {label} ===")
    for lo, hi, name in targets:
        hits = []
        for i in range(N - 4):
            disp = struct.unpack_from("<i", blob, i)[0]
            dst = text_va + i + 4 + disp
            if base + lo <= dst < base + hi:
                hits.append((text_va + i, dst - base))
        # de-dup by target
        by_target = {}
        for site, dst in hits:
            by_target.setdefault(dst, []).append(site)
        print(f"\n  [{name}] RVA {lo:#x}..{hi:#x}")
        for dst, sites in sorted(by_target.items()):
            for s in sites:
                fs = func_start_of(s)
                print(f"    ref at {s:#x} (func {fs:#x}) -> RVA {dst:#x} "
                      f"| calls to func: "
                      f"{[hex(c) for c in call_sites(fs)[:6]]}")


scan([(0x10288, 0x102C0, "XUA/XUZ table"),
      (0x10260, 0x10280, "XC/XI tables"),
      (0x102C8, 0x102F0, "XL table")], "references to initterm tables")

scan([(0x1B630, 0x1B634, "limit global"),
      (0x1B638, 0x1B640, "table pointer global")], "references to globals")

# Which function contains the caller of the spin loop (0x14000A533)?
print("\n=== spin-loop caller function ===")
for c in call_sites(0x14000CC88):
    fs = func_start_of(c)
    print(f"  call to spin at {c:#x} from func {fs:#x}")
    print(f"    func entry callers: {[hex(x) for x in call_sites(fs)[:8]]}")

print("\n=== who calls 0x14000A528 (a table entry)? ===")
for c in call_sites(0x14000A528):
    print(f"  {c:#x}")
print("=== who calls 0x14000A240 (initterm candidate)? ===")
for c in call_sites(0x14000A240):
    print(f"  {c:#x}")
print("=== who calls 0x14000A408? ===")
for c in call_sites(0x14000A408):
    print(f"  {c:#x}")
