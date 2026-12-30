"""One-shot patch: correct TEST flag semantics and add parity/overflow."""
import io

PATH = r"compatibility\x86_runner.py"

SUBS = [
    # ---- 1. new helpers ---------------------------------------------
    ("""    def _cmp(self, a: int, b: int, op_size: int) -> None:""",
     """    @staticmethod
    def _parity(value: int) -> int:
        \"\"\"Return the x86 parity flag for the low byte of ``value``.

        PF is 1 when the low byte has an even number of set bits.
        \"\"\"
        return 1 if (bin(value & 0xFF).count("1") & 1) == 0 else 0

    def _logic(self, r: int, op_size: int) -> None:
        \"\"\"Set the flags for a logical operation (AND/OR/XOR/TEST).

        Logical operations set ZF, SF and PF from the result and clear
        both CF and OF.
        \"\"\"
        mask = (1 << (op_size * 8)) - 1
        r &= mask
        self.regs.zf = 1 if r == 0 else 0
        self.regs.sf = 1 if r & (1 << (op_size * 8 - 1)) else 0
        self.regs.pf = self._parity(r)
        self.regs.cf = 0
        self.regs.of = 0

    def _test(self, a: int, b: int, op_size: int) -> None:
        \"\"\"Set the flags for ``TEST r/m, r``.

        TEST computes ``a AND b`` and discards the result, but the
        flags are those of the *logical* operation -- in particular CF
        and OF are cleared.  Implementing TEST with subtraction
        semantics (as a plain CMP would) is wrong: ``test rax, rax``
        with RAX == 1 must leave ZF clear, while a subtraction of 1 - 1
        would set it and make the following ``je`` fire.
        \"\"\"
        mask = (1 << (op_size * 8)) - 1
        self._logic((a & b) & mask, op_size)

    def _cmp(self, a: int, b: int, op_size: int) -> None:"""),

    # ---- 2. _cmp also sets PF and OF --------------------------------
    ("""        r = (a - b) & mask
        self.regs.zf = 1 if r == 0 else 0
        self.regs.sf = 1 if r & (1 << (op_size * 8 - 1)) else 0
        # Carry if borrow occurred (a < b for unsigned subtraction).
        self.regs.cf = 1 if a < b else 0""",
     """        r = (a - b) & mask
        sign_bit = 1 << (op_size * 8 - 1)
        self.regs.zf = 1 if r == 0 else 0
        self.regs.sf = 1 if r & sign_bit else 0
        self.regs.pf = self._parity(r)
        # Carry if borrow occurred (a < b for unsigned subtraction).
        self.regs.cf = 1 if a < b else 0
        # Overflow: the operands differ in sign and so does the result.
        self.regs.of = 1 if (((a ^ b) & sign_bit)
                              and ((a ^ r) & sign_bit)) else 0"""),

    # ---- 3. _cmp_arith also sets PF --------------------------------
    ("""    def _cmp_arith(self, a: int, b: int, r: int, op_size: int) -> None:
        mask = (1 << (op_size * 8)) - 1
        self.regs.zf = 1 if r == 0 else 0
        self.regs.sf = 1 if r & (1 << (op_size * 8 - 1)) else 0""",
     """    def _cmp_arith(self, a: int, b: int, r: int, op_size: int) -> None:
        mask = (1 << (op_size * 8)) - 1
        self.regs.zf = 1 if r == 0 else 0
        self.regs.sf = 1 if r & (1 << (op_size * 8 - 1)) else 0
        self.regs.pf = self._parity(r)"""),

    # ---- 4. TEST r/m8, r8 ------------------------------------------
    ("""        if op == 0x84:
            # test r/m8, r8
            kind, val, n = self._resolve_rm(rm_addr, mod, rm, rex_b, 1)
            src = (self.regs.get(val) & 0xFF) if kind == "reg" else self.mem.read_u8(val)
            self._cmp(self.regs.get(op_reg) & 0xFF, src, 1)""",
     """        if op == 0x84:
            # test r/m8, r8
            kind, val, n = self._resolve_rm(rm_addr, mod, rm, rex_b, 1)
            src = (self.regs.get(val) & 0xFF) if kind == "reg" else self.mem.read_u8(val)
            self._test(self.regs.get(op_reg) & 0xFF, src, 1)"""),

    # ---- 5. TEST r/m, r --------------------------------------------
    ("""        if op == 0x85:
            # test r/m, r
            kind, val, n = self._resolve_rm(rm_addr, mod, rm, rex_b, op_size)
            if kind == "reg":
                src = self.regs.get(val)
            elif kind == "mem64":
                src = self.mem.read_u64(val)
            else:
                src = self.mem.read_u32(val)
            self._cmp(self.regs.get(op_reg), src, op_size)""",
     """        if op == 0x85:
            # test r/m, r
            kind, val, n = self._resolve_rm(rm_addr, mod, rm, rex_b, op_size)
            if kind == "reg":
                src = self.regs.get(val)
            elif kind == "mem64":
                src = self.mem.read_u64(val)
            else:
                src = self.mem.read_u32(val)
            self._test(self.regs.get(op_reg), src, op_size)"""),

    # ---- 6. TEST AL, imm8 ------------------------------------------
    ("""        if op == 0xA8:
            # test al, imm8
            imm, _ = self._read_imm(ip, 1)
            self._cmp(self.regs.get(op_reg) & 0xFF, imm, 1)""",
     """        if op == 0xA8:
            # test al, imm8
            imm, _ = self._read_imm(ip, 1)
            self._test(self.regs.get(op_reg) & 0xFF, imm, 1)"""),

    # ---- 7. TEST EAX, imm32 ----------------------------------------
    ("""        if op == 0xA9:
            # test eax, imm32 (or rax with REX.W)
            imm, _ = self._read_imm(ip, 4)
            self._cmp(self.regs.get(op_reg), imm, op_size)""",
     """        if op == 0xA9:
            # test eax, imm32 (or rax with REX.W)
            imm, _ = self._read_imm(ip, 4)
            self._test(self.regs.get(op_reg), imm, op_size)"""),
]

src = io.open(PATH, encoding="utf-8").read()
for old, new in SUBS:
    if src.count(old) != 1:
        raise SystemExit(f"expected exactly one match, got {src.count(old)}"
                         f" for:\n{old[:90]}")
    src = src.replace(old, new)
io.open(PATH, "w", encoding="utf-8", newline="").write(src)
print("patched", len(SUBS), "sites")
