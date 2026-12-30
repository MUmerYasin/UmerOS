"""Diagnostic 2: locate the real function entry around 0x14000A408 and find
who references it (direct call, jmp, or data pointer)."""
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
text_size = TEXT.raw_size
blob = emu.mem.read(text_va, text_size)

# --- 1. function boundary: MSVC pads with 0xCC -----------------------------
target = 0x14000A408
off = target - text_va
print("bytes around 0x14000A408:")
print("  ", blob[off - 16:off].hex(" "))
print("  ", blob[off:off + 16].hex(" "))

# scan backwards for a run of 0xCC
i = off
while i > 0 and blob[i - 1] in (0xCC, 0x90):
    i -= 1
func_start = text_va + i
print(f"\nnearest CC/90 boundary before 0x14000A408 -> {func_start:#x}")

# --- 2. call/jmp sites targeting func_start and 0x14000A408 ---------------
for tgt in (func_start, 0x14000A408, 0x14000A240):
    calls, jmps, refs = [], [], []
    for k in range(len(blob) - 6):
        op = blob[k]
        if op in (0xE8, 0xE9):
            disp = struct.unpack_from("<i", blob, k + 1)[0]
            if text_va + k + 5 + disp == tgt:
                (calls if op == 0xE8 else jmps).append(text_va + k)
        # 48 FF 25 / FF 25 : jmp [rip+disp]  (import thunk)
        if op == 0xFF and blob[k + 1] == 0x25:
            disp = struct.unpack_from("<i", blob, k + 2)[0]
            if text_va + k + 6 + disp == tgt:
                jmps.append(text_va + k)
    print(f"\ntarget {tgt:#x}: call={len(calls)} {[hex(c) for c in calls[:10]]} "
          f"jmp={len(jmps)} {[hex(c) for c in jmps[:10]]}")

# --- 3. data pointers to the initializer ---------------------------------
print("\n--- qword pointers in all non-text sections ---")
for s in pe.sections:
    if s.name.startswith(".text"):
        continue
    try:
        data = emu.mem.read(base + s.virtual_address, s.raw_size)
    except Exception as exc:                      # pragma: no cover
        print("  skip", s.name, exc)
        continue
    for tgt in (func_start, 0x14000A408, 0x14000A240):
        pat = struct.pack("<Q", tgt)
        idx = data.find(pat)
        while idx >= 0:
            print(f"  {s.name.strip()} @ RVA {s.virtual_address + idx:#x} "
                  f"-> {tgt:#x}")
            idx = data.find(pat, idx + 1)

# --- 4. decode the region 0x14000A200..0x14000A560 as a length map -------
print("\n--- instruction boundaries (via emulator length oracle) ---")
start = 0x14000A200
ip = start
end = 0x14000A560
while ip < end:
    try:
        nxt = emu._instruction_length(ip)
    except Exception as exc:
        print(f"  {ip:#x}: length error {exc!r}")
        break
    if nxt is None or nxt <= ip or nxt > end + 64:
        print(f"  {ip:#x}: bad length {nxt!r}")
        break
    raw = emu.mem.read(ip, nxt - ip)
    print(f"  {ip:#x}: {raw.hex(' '):<28} len={nxt - ip}")
    ip = nxt
