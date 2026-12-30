"""One-shot patch: VZEROUPPER / VZEROALL carry no ModR/M byte."""
import io

PATH = r"compatibility\x86_runner.py"

SUBS = [
    # ---- 1. module-level constant ----------------------------------
    ("""#: 0F 38-map opcodes that carry an 8-bit immediate.
_0F38_IMM8 = frozenset({0xF0, 0xF1})""",
     """#: 0F 38-map opcodes that carry an 8-bit immediate.
_0F38_IMM8 = frozenset({0xF0, 0xF1})

#: VEX opcodes that are encoded *without* a ModR/M byte.  VZEROUPPER
#: (``C5 F8 77``) and VZEROALL (``C5 F8 FC``) are three bytes long; the
#: byte that follows them belongs to the next instruction.  Treating
#: them as if they had a ModR/M ate the ``ret`` that terminated the
#: UCRT's vectorised ``memset`` blocks and made the program fall
#: through into the 256-byte store loop forever.
_VEX_NO_MODRM = frozenset({0x77, 0xFC})"""),

    # ---- 2. _decode_vex: skip the ModR/M for those opcodes ----------
    ("""        modrm = self.mem.read_u8(modrm_off)
        mod = (modrm >> 6) & 3
        reg = ((modrm >> 3) & 7) | (r_bit << 3)
        rm = modrm & 7

        addr, trailing, rip_rel = self._vex_operand(
            ip, modrm_off, mod, rm, x_bit, b_bit)
        # Every 0F3A-map instruction carries an 8-bit immediate (even in
        # the register form), and a handful of 0F-map opcodes do as
        # well.  Missing the immediate byte shifts every following
        # instruction by one and desynchronises the decoder.
        imm_bytes = _vex_imm_bytes(mm, opcode)
        length = (modrm_off + 1 + trailing + imm_bytes) - ip
        next_ip = ip + length""",
     """        imm_bytes = _vex_imm_bytes(mm, opcode)
        if mm == VEX_MAP_0F and opcode in _VEX_NO_MODRM:
            # VZEROUPPER / VZEROALL: no ModR/M byte at all.
            self.regs.set(15, ip + (3 if self.mem.read_u8(ip) == 0xC5
                                    else 4))
            return
        modrm = self.mem.read_u8(modrm_off)
        mod = (modrm >> 6) & 3
        reg = ((modrm >> 3) & 7) | (r_bit << 3)
        rm = modrm & 7

        addr, trailing, rip_rel = self._vex_operand(
            ip, modrm_off, mod, rm, x_bit, b_bit)
        # Every 0F3A-map instruction carries an 8-bit immediate (even in
        # the register form), and a handful of 0F-map opcodes do as
        # well.  Missing the immediate byte shifts every following
        # instruction by one and desynchronises the decoder.
        length = (modrm_off + 1 + trailing + imm_bytes) - ip
        next_ip = ip + length"""),

    # ---- 3. _instruction_length: same rule --------------------------
    ("""        if b0 == 0xC5:                       # two-byte VEX
            opcode = self.mem.read_u8(ip + 2)
            modrm_off = ip + 3
            nxt = modrm_off + 1 + self._modrm_tail(
                modrm_off, self.mem.read_u8(modrm_off))
            return nxt + _vex_imm_bytes(VEX_MAP_0F, opcode)
        if b0 == 0xC4:                       # three-byte VEX
            vex1 = self.mem.read_u8(ip + 1)
            mm = vex1 & 0x1F
            opcode = self.mem.read_u8(ip + 3)
            modrm_off = ip + 4
            nxt = modrm_off + 1 + self._modrm_tail(
                modrm_off, self.mem.read_u8(modrm_off))
            return nxt + _vex_imm_bytes(mm, opcode)""",
     """        if b0 == 0xC5:                       # two-byte VEX
            opcode = self.mem.read_u8(ip + 2)
            if opcode in _VEX_NO_MODRM:
                return ip + 3               # VZEROUPPER / VZEROALL
            modrm_off = ip + 3
            nxt = modrm_off + 1 + self._modrm_tail(
                modrm_off, self.mem.read_u8(modrm_off))
            return nxt + _vex_imm_bytes(VEX_MAP_0F, opcode)
        if b0 == 0xC4:                       # three-byte VEX
            vex1 = self.mem.read_u8(ip + 1)
            mm = vex1 & 0x1F
            opcode = self.mem.read_u8(ip + 3)
            if mm == VEX_MAP_0F and opcode in _VEX_NO_MODRM:
                return ip + 4               # VZEROUPPER / VZEROALL
            modrm_off = ip + 4
            nxt = modrm_off + 1 + self._modrm_tail(
                modrm_off, self.mem.read_u8(modrm_off))
            return nxt + _vex_imm_bytes(mm, opcode)"""),
]

src = io.open(PATH, encoding="utf-8").read()
for old, new in SUBS:
    if src.count(old) != 1:
        raise SystemExit(f"expected exactly one match, got {src.count(old)}"
                         f" for:\n{old[:90]}")
    src = src.replace(old, new)
io.open(PATH, "w", encoding="utf-8", newline="").write(src)
print("patched", len(SUBS), "sites")
