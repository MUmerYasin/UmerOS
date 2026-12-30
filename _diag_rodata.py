"""Diagnostic: compare .text in the FILE vs in the emulator's memory.

If the program wrote into its own code section, the two differ.
"""
from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

raw = open(PATH, "rb").read()
pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)

runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator
emu.regs.set(15, base + pe.optional_header.address_of_entry_point)


def compare(label):
    diffs = []
    for sec in pe.sections:
        name = getattr(sec, "name", "?")
        if not sec.raw_size:
            continue
        file_bytes = raw[sec.raw_offset:sec.raw_offset + sec.raw_size]
        try:
            mem_bytes = emu.mem.read(base + sec.virtual_address,
                                     sec.raw_size)
        except Exception as exc:
            diffs.append((name, f"unreadable: {exc}"))
            continue
        if file_bytes != mem_bytes:
            n = sum(1 for a, b in zip(file_bytes, mem_bytes) if a != b)
            # First differing offset.
            first = next((i for i, (a, b) in
                          enumerate(zip(file_bytes, mem_bytes)) if a != b), -1)
            diffs.append((name, f"{n} bytes differ, first at RVA "
                               f"{sec.virtual_address + first:#x}"))
    print(f"{label}: {len(diffs)} section(s) differ")
    for name, info in diffs:
        print(f"   {name}: {info}")
    return diffs


compare("before run")
emu.run(max_steps=50_000)
compare("after 50k steps")
emu.run(max_steps=200_000)
compare("after 250k steps")

print()
print("bytes at 0x14000ea00 in FILE:")
# Map RVA -> file offset.
for sec in pe.sections:
    if sec.virtual_address <= 0xea00 < sec.virtual_address + sec.virtual_size:
        off = sec.raw_offset + (0xea00 - sec.virtual_address)
        print("  ", raw[off:off + 0x40].hex(" "))
        break
print("bytes at 0x14000ea00 in EMULATOR:")
print("  ", emu.mem.read(0x14000ea00, 0x40).hex(" "))
