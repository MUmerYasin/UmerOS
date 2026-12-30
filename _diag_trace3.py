"""Diagnostic 6: call graph of the CRT startup (interpreter path)."""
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

ENTRY = base + pe.optional_header.address_of_entry_point
print(f"entry = {ENTRY:#x}")

trace = []
_orig = emu.step


def traced():
    trace.append(emu.regs.get(15))
    return _orig()


emu.step = traced
emu.regs.set(15, ENTRY)
emu.run(max_steps=6000, use_jit=False)

# Build the call/ret flow.
print(f"\n=== {len(trace)} steps ===")
depth = 0
for i, rip in enumerate(trace):
    try:
        nxt = emu._instruction_length(rip)
    except Exception:
        continue
    if nxt is None:
        continue
    raw = emu.mem.read(rip, min(nxt - rip, 15))
    if not raw:
        continue
    op = raw[0]
    if op == 0xE8 and len(raw) == 5:
        disp = struct.unpack_from("<i", raw, 1)[0]
        tgt = rip + 5 + disp
        print(f"{'  ' * min(depth, 6)}[{i:5d}] {rip:#x} CALL {tgt:#x}")
        depth += 1
    elif op == 0xC3:
        depth = max(0, depth - 1)
    elif op == 0xFF and len(raw) >= 2 and (raw[1] & 0x38) == 0x10:
        print(f"{'  ' * min(depth, 6)}[{i:5d}] {rip:#x} INDIRECT CALL "
              f"{raw.hex(' ')}")
    elif op == 0xE9 and len(raw) == 5:
        disp = struct.unpack_from("<i", raw, 1)[0]
        print(f"{'  ' * min(depth, 6)}[{i:5d}] {rip:#x} JMP {rip + 5 + disp:#x}")
