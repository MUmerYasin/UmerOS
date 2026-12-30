"""Diagnostic: break at the memset entry (0x14000E83E) and dump state."""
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

print("=== code at memset entry 0x14000E83E ===")
blob = emu.mem.read(0x14000E820, 0xC0)
for i in range(0, len(blob), 16):
    ch = blob[i:i + 16]
    print(f"  {0x14000E820 + i:#010x}: " + " ".join(f"{b:02x}" for b in ch))

ENTRY = 0x14000E83E
BREAK = 0x14000EA30
seen = []

_orig = emu.step


def traced():
    rip = emu.regs.get(15)
    if rip == ENTRY:
        regs = {f"r{i}": emu.regs.get(i) for i in range(16)}
        print(f"\n--- memset entry hit ---")
        for k, v in regs.items():
            print(f"    {k:4} = {v:#x}")
        rsp = emu.regs.get(4)
        print("    [rsp+0x00] =", hex(int.from_bytes(emu.mem.read(rsp, 8), "little")))
        seen.append(("entry", dict(regs)))
    elif rip == BREAK and not any(t[0] == "loop" for t in seen):
        regs = {f"r{i}": emu.regs.get(i) for i in range(16)}
        print("\n--- first AVX loop entry ---")
        for k, v in regs.items():
            print(f"    {k:4} = {v:#x}")
        seen.append(("loop", dict(regs)))
    return _orig()


emu.step = traced

try:
    rc = emu.run(max_steps=60_000)
    print(f"\nrun() returned {rc} steps={emu.steps}")
except EmulatorHalt as h:
    print(f"\nEmulatorHalt code={h.code} steps={emu.steps}")
except EmulatorError as e:
    print(f"\nEmulatorError {e} steps={emu.steps}")
