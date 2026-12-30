"""One-shot mechanical rewrite: move the RIP register file slot from 15 to 16.

Every ``self.regs.set(15, ...)`` / ``self.regs.get(15)`` in the emulator was
verified to be an instruction-pointer access, and every ``r[15]`` in the JIT
emitter writes the block's return RIP.  The decoded ModR/M register space
keeps its natural x86 numbering, so slot 15 now means the guest's ``r15``.
"""
import pathlib

ROOT = pathlib.Path(r"F:\Pension Person Details\UmerOS")

TARGETS = {
    "compatibility/x86_runner.py": [
        ("self.regs.set(15,", "self.regs.set(REG_RIP,"),
        ("self.regs.get(15)", "self.regs.get(REG_RIP)"),
        ("r[15]", "r[16]"),
    ],
    "compatibility/win32_runner.py": [
        ("emulator.regs.get(15)", "emulator.regs.get(REG_RIP)"),
        ("emulator.regs.set(15,", "emulator.regs.set(REG_RIP,"),
    ],
    "compatibility/wine_shim.py": [
        ("emulator.regs.get(15)", "emulator.regs.get(REG_RIP)"),
        ("emulator.regs.set(15,", "emulator.regs.set(REG_RIP,"),
    ],
    "tests/test_compatibility.py": [
        ("regs.set(15,", "regs.set(REG_RIP,"),
        ("regs.get(15)", "regs.get(REG_RIP)"),
    ],
}

for rel, subs in TARGETS.items():
    path = ROOT / rel
    original = path.read_bytes()
    text = original.decode("utf-8")
    counts = []
    for old, new in subs:
        n = text.count(old)
        text = text.replace(old, new)
        counts.append(f"{old!r}x{n}")
    if text.encode("utf-8") == original:
        print(f"{rel}: NO CHANGE")
        continue
    path.write_bytes(text.encode("utf-8"))
    print(f"{rel}: {', '.join(counts)}")
