"""Diagnostic: read the strings the CRT passed to LoadLibraryExW/GetProcAddress."""
from compatibility.pe_loader import PeFile

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

raw = open(PATH, "rb").read()
pe = PeFile.from_file(PATH)
base = int(pe.optional_header.image_base)


def rva_to_off(rva):
    for sec in pe.sections:
        if sec.virtual_address <= rva < sec.virtual_address + max(
                sec.virtual_size, sec.raw_size):
            return sec.raw_offset + (rva - sec.virtual_address)
    return None


def cstr(rva):
    off = rva_to_off(rva)
    if off is None:
        return f"<no mapping for RVA {rva:#x}>"
    end = raw.find(b"\x00", off)
    return raw[off:end].decode("utf-16-le", "replace")


def rva_str(rva):
    """Read a UTF-16LE string at RVA."""
    off = rva_to_off(rva)
    if off is None:
        return f"<no mapping for RVA {rva:#x}>"
    end = off
    while end + 1 < len(raw) and raw[end:end + 2] != b"\x00\x00":
        end += 2
    return raw[off:end].decode("utf-16-le", "replace")


print("sections:")
for s in pe.sections:
    print(f"   {s.name!r:14} RVA {s.virtual_address:#08x} "
          f"vsize {s.virtual_size:#x} raw {s.raw_size:#x} "
          f"rawoff {s.raw_offset:#x}")

# LoadLibraryExW arg = 0x140034000 -> RVA 0x34000
# GetProcAddress  arg = 0x140031000 -> RVA 0x31000
for rva in (0x34000, 0x31000, 0x1D000):
    print(f"\nRVA {rva:#x}:")
    print("   utf16:", rva_str(rva)[:120])
    off = rva_to_off(rva)
    if off is not None:
        print("   bytes:", raw[off:off + 64].hex(" "))

# What is at .fptable (RVA 0x1d000)?
off = rva_to_off(0x1D000)
if off is not None:
    print("\n.fptable first 128 bytes:")
    print("  ", raw[off:off + 128].hex(" "))
