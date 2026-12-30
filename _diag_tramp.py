"""Diagnostic 22: trace the MultiByteToWideChar trampoline and its caller."""
from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

TRAMP = 0x140007EC0
SITE = 0x140009027

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)
runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator
mem = emu.mem

hits = []
_orig = emu.step


def traced():
    rip = emu.regs.get(15)
    if rip == TRAMP:
        rsp = emu.regs.get(4)
        ret = mem.read_u64(rsp)
        hits.append({
            "step": emu.steps,
            "rcx": emu.regs.get(1),
            "rdx": emu.regs.get(2),
            "r8": emu.regs.get(8),
            "r9": emu.regs.get(9),
            "ret": ret,
            "stack5": mem.read_u64(rsp + 8),
            "stack6": mem.read_u64(rsp + 16),
        })
    return _orig()


emu.step = traced
emu.regs.set(15, base + pe.optional_header.address_of_entry_point)
emu.run(max_steps=400_000, use_jit=False)

print(f"trampoline calls: {len(hits)}")
for h in hits[:6]:
    print(f"  step {h['step']}: rcx={h['rcx']:#x} rdx={h['rdx']:#x} "
          f"r8={h['r8']:#x} r9={h['r9']:#x}")
    print(f"      caller ret={h['ret']:#x}  arg5={h['stack5']:#x} "
          f"arg6={h['stack6']:#x}")

# Who calls the trampoline?
import struct
TEXT = next(s for s in pe.sections if s.name.startswith(".text"))
text_va = base + TEXT.virtual_address
blob = mem.read(text_va, TEXT.raw_size)
sites = []
for i in range(len(blob) - 5):
    if blob[i] != 0xE8:
        continue
    disp = struct.unpack_from("<i", blob, i + 1)[0]
    if text_va + i + 5 + disp == TRAMP:
        sites.append(text_va + i)
print(f"\ncall sites of the trampoline: {[hex(s) for s in sites]}")
