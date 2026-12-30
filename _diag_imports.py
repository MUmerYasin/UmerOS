"""Diagnostic 10: list the binary's imports and which ones the host
library actually implements."""
from compatibility.pe_loader import PeFile
from compatibility.pe_imports import parse_imports
from compatibility.dll_loader import HOST_LIBRARIES

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

pe = PeFile.from_file(PATH)

provided = set()
for libname, table in HOST_LIBRARIES.items():
    provided.update(table.keys())

imports = parse_imports(pe)
print(f"=== imports ({len(imports)} DLLs) ===")
missing = []
for imp in imports:
    dll = getattr(imp, "dll_name", None) or getattr(imp, "dll", "?")
    entries = getattr(imp, "entries", None) or getattr(imp, "symbols", []) or []
    for e in entries:
        name = getattr(e, "name", None) or getattr(e, "symbol", None)
        iat = getattr(e, "iat_rva", None)
        if iat is None:
            iat = getattr(e, "iat_offset", None)
        ok = name in provided
        if not ok:
            missing.append((dll, name, iat))
        print(f"  {str(dll):<18} {str(name):<38} iat={iat} "
              f"{'OK' if ok else 'MISSING'}")

print(f"\n=== {len(missing)} missing ===")
for dll, name, iat in missing:
    print(f"  {dll}!{name}  (iat rva {iat})")
