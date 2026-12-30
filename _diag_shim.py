"""Diagnostic: the counter-check -- WineShim.launch(execute=True)."""
import time

from compatibility.wine_shim import WineShim

PATH = (r"F:\Pension Person Details\UmerOS\boot\python_vm\build"
        r"\CMakeFiles\4.3.2\CompilerIdC\CMakeCCompilerId.exe")

shim = WineShim()
t0 = time.time()
result = shim.launch(PATH, execute=True, max_steps=3_000_000)
print(result.render())
print(f"elapsed={time.time() - t0:.1f}s")
print(f"is_loadable={result.is_loadable}")
print(f"run_result={result.run_result}")
