"""Diagnostic: corrected CRT loop globals + IAT patch audit."""
from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner
from compatibility.pe_imports import parse_imports

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)
runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator

# cmp ebx, [rip+0xe97f] is at 0xccab, 7 bytes -> next_ip = 0xccb2
LIMIT_RVA = 0xccb2 + 0xE97F
# mov rax, [rip+0xe97b] is at 0xccb6, 7 bytes -> next_ip = 0xccbd
TABLE_RVA = 0xCCBD + 0xE97B
print(f"limit global RVA = {LIMIT_RVA:#x}")
print(f"table ptr global RVA = {TABLE_RVA:#x}")

for rva in (LIMIT_RVA, TABLE_RVA):
    va = base + rva
    print(f"  RVA {rva:#x}: u64={emu.mem.read_u64(va):#x} "
          f"u32={emu.mem.read_u32(va):#x}")

limit = emu.mem.read_u32(base + LIMIT_RVA)
table = emu.mem.read_u64(base + TABLE_RVA)
print(f"\nlimit = {limit}   table = {table:#x}")

if table:
    print("\ntable entries around the index:")
    for i in range(max(0, 0x3B8), min(0x3C4, limit + 4)):
        try:
            val = emu.mem.read_u64(table + i * 8)
        except Exception as exc:
            print(f"  [{i}] <{exc}>")
            continue
        extra = ""
        try:
            extra = f" flags={emu.mem.read_u32(val + 0x14):#x}"
        except Exception:
            extra = " (unreadable)"
        print(f"  [{i}] = {val:#x}{extra}")

# --- IAT audit -------------------------------------------------------
print("\n=== IAT audit ===")
iat_start = 0x10000
iat_end = 0x10100
bad = []
for rva in range(iat_start, iat_end, 8):
    val = emu.mem.read_u64(base + rva)
    if not (0x80000000 <= val < 0x80100000):
        bad.append((rva, val))
print(f"slots in {iat_start:#x}..{iat_end:#x} NOT pointing at a thunk:")
for rva, val in bad:
    print(f"   RVA {rva:#x} = {val:#x}")

# Which import owns RVA 0x10095?
target = 0x10095
for desc in parse_imports(pe):
    n = len(desc.symbols)
    lo = desc.first_thunk
    hi = desc.first_thunk + n * 8
    if lo <= target < hi:
        idx = (target - lo) // 8
        sym = desc.symbols[idx]
        nm = sym.name if not sym.is_ordinal_only else f"ord{sym.ordinal}"
        print(f"\nRVA {target:#x} -> {desc.name}!{nm} "
              f"(index {idx} of {n} in {desc.name})")
        print(f"   value in memory = {emu.mem.read_u64(base + target):#x}")

# The call site: 0xccf8 `ff 15 97 33 00 00` -> rip-relative from 0xccfe
call_target = 0xCCFE + 0x3397
print(f"\ncall [rip+...] at 0xccf8 resolves to RVA {call_target:#x}")
print(f"   value = {emu.mem.read_u64(base + call_target):#x}")
