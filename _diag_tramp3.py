"""Diagnostic 24: runtime trace of the outer function that feeds the trampoline.

Question: where does r15 (later copied into r9 == cbMultiByte) get the value
0x14000900d, which is a *code address*, not a length?
"""
from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

FUNC_LO = 0x140008FB4
FUNC_HI = 0x140009060
TRAMP = 0x140007EC0

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)
runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator
mem = emu.mem

print("raw bytes 0x140008fb4 .. 0x140009060:")
raw = mem.read(FUNC_LO, FUNC_HI - FUNC_LO)
for off in range(0, len(raw), 16):
    chunk = raw[off:off + 16]
    print(f"  {FUNC_LO + off:#014x}  {chunk.hex(' ')}")

print("\ncallers of 0x140008fb4:")
import struct

TEXT = next(s for s in pe.sections if s.name.startswith(".text"))
text_va = base + TEXT.virtual_address
blob = mem.read(text_va, TEXT.raw_size)
for i in range(len(blob) - 5):
    if blob[i] == 0xE8:
        disp = struct.unpack_from("<i", blob, i + 1)[0]
        if text_va + i + 5 + disp == FUNC_LO:
            print(f"  call at {text_va + i:#x}")
    if blob[i] == 0xE9:
        disp = struct.unpack_from("<i", blob, i + 1)[0]
        if text_va + i + 5 + disp == FUNC_LO:
            print(f"  jmp  at {text_va + i:#x}")

# ---- runtime trace -------------------------------------------------------
LOG = []
_orig = emu.step


def traced():
    rip = emu.regs.get(15)
    if FUNC_LO <= rip < FUNC_HI:
        LOG.append((emu.steps, rip, emu.regs.get(15), emu.regs.get(9),
                    emu.regs.get(14), emu.regs.get(2), emu.regs.get(1),
                    emu.regs.get(8)))
    if rip == TRAMP:
        LOG.append((emu.steps, rip, "TRAMP-ENTER", emu.regs.get(9),
                    emu.regs.get(14), emu.regs.get(2), emu.regs.get(1),
                    emu.regs.get(8)))
    return _orig()


emu.step = traced
emu.regs.set(15, base + pe.optional_header.address_of_entry_point)
emu.run(max_steps=400_000, use_jit=False)

print("\nruntime trace inside the function:")
for row in LOG:
    print(f"  step {row[0]:6d} rip={row[1]:#014x} r15={row[2]!r} r9={row[3]:#x} "
          f"r14={row[4]:#x} rdx={row[5]:#x} rcx={row[6]:#x} r8={row[7]:#x}")
