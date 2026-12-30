"""Diagnostic: identify the caller of the AVX loop with correct VEX."""
from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)
runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator
emu.regs.set(15, base + pe.optional_header.address_of_entry_point)
emu.run(max_steps=200_000)

rip = emu.regs.get(15)
rsp = emu.regs.get(4)
print(f"rip {rip:#x}  rsp {rsp:#x}")
print("registers:")
for i in range(16):
    v = emu.regs.get(i)
    if v:
        print(f"  r{i:<2} = {v:#018x}")
print("stack:")
for i in range(12):
    a = rsp + i * 8
    print(f"  {a:#x}: {emu.mem.read_u64(a):#018x}")

# Find the return address: the first stack slot that looks like a
# code address inside the image.
for i in range(12):
    a = rsp + i * 8
    v = emu.mem.read_u64(a)
    if base <= v < base + 0x20000:
        print()
        print(f"candidate return address at rsp+{i*8:#x}: {v:#x}")
        data = emu.mem.read(v - 0x40, 0x80)
        for row in range(0, len(data), 16):
            addr = v - 0x40 + row
            mark = "  <<< ret" if addr == v else ""
            print(f"  {addr:#x}: {data[row:row+16].hex(' ')}{mark}")
        break
