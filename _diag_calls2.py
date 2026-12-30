"""Diagnostic 11: log every import call (name, args, return value)."""
import inspect

from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)
runner = Win32Runner(image_base=base, imports=None)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator

# Wrap every installed thunk so we can see the calls.
wrapped = {}
for addr, (name, fn) in list(emu._thunks.items()):
    def make(name=name, fn=fn):
        if fn is None:
            return fn
        try:
            sig = inspect.signature(fn)
            nparams = len([p for p in sig.parameters.values()
                           if p.kind in (p.POSITIONAL_ONLY,
                                         p.POSITIONAL_OR_KEYWORD)])
            variadic = any(p.kind == p.VAR_POSITIONAL
                           for p in sig.parameters.values())
        except (TypeError, ValueError):
            nparams, variadic = 4, True

        def wrapper(emu):
            regs = (emu.regs.get(1), emu.regs.get(2),
                    emu.regs.get(8), emu.regs.get(9))
            if variadic:
                args = regs
            else:
                args = regs[:min(nparams, 4)]
            a = list(args)
            try:
                result = fn(emu, *a) if variadic else fn(*a)
            except Exception as exc:
                print(f"  !! {name} raised {exc!r}")
                raise
            shown = result if isinstance(result, (int, bool)) else type(
                result).__name__
            print(f"  import {name}({', '.join(hex(x) for x in a)}) "
                  f"-> {shown}")
            return result
        return wrapper

    wrapped[addr] = (name, make())

emu._thunks = wrapped

ENTRY = base + pe.optional_header.address_of_entry_point
emu.regs.set(15, ENTRY)
try:
    rc = emu.run(max_steps=400_000, use_jit=False)
    print(f"rc={rc} steps={emu.steps}")
except Exception as exc:
    print(f"EXC {exc!r} steps={emu.steps}")
