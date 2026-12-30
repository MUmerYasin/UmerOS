"""Diagnostic: capture the state at the memset loop + find its caller."""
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

LOOP = 0x14000EA30
state = {}
hits = 0
prev = []

_orig = emu.step


def traced():
    global hits
    rip = emu.regs.get(15)
    if rip == LOOP:
        hits += 1
        if hits <= 3 or hits % 500 == 0:
            regs = {f"r{i}": emu.regs.get(i) for i in range(16)}
            print(f"\n--- loop hit #{hits} ---")
            for k, v in regs.items():
                print(f"    {k:4} = {v:#x}")
            if hits == 1:
                # Stack: look for the return address.
                rsp = emu.regs.get(4)
                print("    stack top:")
                for off in range(0, 0x80, 8):
                    val = int.from_bytes(emu.mem.read(rsp + off, 8), "little")
                    print(f"      [rsp+{off:#04x}] = {val:#x}")
    prev.append(rip)
    if len(prev) > 40:
        prev.pop(0)
    return _orig()


emu.step = traced

try:
    rc = emu.run(max_steps=200_000)
    print(f"\nrun() returned {rc} steps={emu.steps}")
except EmulatorHalt as h:
    print(f"\nEmulatorHalt code={h.code} steps={emu.steps}")
except EmulatorError as e:
    print(f"\nEmulatorError {e} steps={emu.steps}")

print(f"\ntotal loop entries: {hits}")
print("\nlast 40 rip before the end:")
for r in prev:
    print(f"   {r:#x}")
