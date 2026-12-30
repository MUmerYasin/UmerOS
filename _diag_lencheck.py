"""Diagnostic 7: cross-check _instruction_length against the interpreter's
actual RIP deltas, and dump the raw startup instruction stream."""
from collections import Counter

from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)
runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator

ENTRY = base + pe.optional_header.address_of_entry_point
pairs = []
_orig = emu.step


def traced():
    before = emu.regs.get(15)
    _orig()
    pairs.append((before, emu.regs.get(15)))


emu.step = traced
emu.regs.set(15, ENTRY)
emu.run(max_steps=6000, use_jit=False)

mismatch = Counter()
examples = {}
# Opcodes whose RIP advance is not simply "address after the
# instruction" -- branches, calls and returns move RIP elsewhere.
BRANCH = set(range(0x70, 0x80)) | {0xE8, 0xE9, 0xEB, 0xC2, 0xC3, 0xFF}
for before, after in pairs:
    delta = after - before
    if delta <= 0 or delta > 15:
        continue                       # branch / ret / call
    try:
        nxt = emu._instruction_length(before)
    except Exception:
        continue
    if nxt is None:
        continue
    got = nxt - before
    if got == delta:
        continue
    raw = emu.mem.read(before, delta)
    op = raw[0]
    if op in BRANCH:
        continue
    if op == 0x0F and len(raw) > 1 and 0x80 <= raw[1] <= 0x8F:
        continue
    mismatch[op] += 1
    examples.setdefault(op, (before, got, delta, raw))

print(f"=== length mismatches over {len(pairs)} steps ===")
if not mismatch:
    print("  none")
for op, count in mismatch.most_common(20):
    where, got, want, raw = examples[op]
    print(f"  opcode 0x{op:02x}: {count} times; e.g. {where:#x} "
          f"oracle={got} actual={want} bytes={raw.hex(' ')}")

print("\n=== first 70 instructions ===")
for i, (before, after) in enumerate(pairs[:70]):
    delta = after - before
    raw = emu.mem.read(before, min(max(delta, 1), 15))
    print(f"  {i:3d} {before:#x}: {raw.hex(' '):<24} -> {after:#x}")
