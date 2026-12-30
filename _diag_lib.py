"""Diagnostic: log LoadLibraryExW/GetProcAddress/VirtualProtect with real stubs."""
from compatibility.pe_loader import PeFile
from compatibility.win32_runner import Win32Runner
from compatibility import dll_loader
from compatibility import win_kernel32
from compatibility.x86_runner import EmulatorHalt, EmulatorError

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)

CALLS = []


def read_wstr(emu, addr, limit=200):
    if addr < 0x1000:
        return f"<bad ptr {addr:#x}>"
    try:
        data = emu.mem.read(addr, limit)
    except Exception as exc:
        return f"<unreadable {addr:#x}: {exc}>"
    out = []
    for i in range(0, len(data) - 1, 2):
        ch = int.from_bytes(data[i:i + 2], "little")
        if ch == 0:
            break
        out.append(chr(ch))
    return "".join(out)


def wrap(name, fn):
    def inner(*args):
        CALLS.append((name, args))
        return fn(*args)
    return inner


wrapped = {}
for libname, exports in dll_loader.HOST_LIBRARIES.items():
    up = libname.upper()
    if up in wrapped:
        continue
    table = {}
    for sym, fn in exports.items():
        if sym in ("LoadLibraryExW", "GetProcAddress", "VirtualProtect",
                   "InitializeCriticalSectionEx", "GetModuleHandleW"):
            table[sym] = wrap(f"{libname}!{sym}", fn)
        else:
            table[sym] = fn
    wrapped[up] = table

runner = Win32Runner(image_base=base, imports=wrapped)
runner.load_pe(pe, raw_image=pe.raw)
emu = runner.emulator
emu.regs.set(15, base + pe.optional_header.address_of_entry_point)

try:
    rc = emu.run(max_steps=300_000)
    print(f"run() returned {rc} steps={emu.steps}")
except EmulatorHalt as h:
    print(f"*** EmulatorHalt {h.code!r} steps={emu.steps}")
except EmulatorError as e:
    print(f"*** EmulatorError {e!r} steps={emu.steps}")

print(f"final rip = {emu.regs.get(15):#x}\n")
for name, args in CALLS:
    extra = ""
    if name.endswith("LoadLibraryExW"):
        extra = f"  path={read_wstr(emu, args[0])!r}"
    elif name.endswith("GetProcAddress"):
        extra = f"  proc={read_wstr(emu, args[1])!r}"
    elif name.endswith("VirtualProtect"):
        extra = f"  addr={args[0]:#x} size={args[1]:#x} prot={args[2]:#x}"
    elif name.endswith("InitializeCriticalSectionEx"):
        extra = f"  cs={args[0]:#x}"
    print(f"  {name} args={args}{extra}")
