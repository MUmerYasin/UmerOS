"""One-shot patch: replace Emulator._instruction_length with an accurate
x86-64 length decoder."""
import io

PATH = r"compatibility\x86_runner.py"

NEW = '''    def _instruction_length(self, ip: int) -> Optional[int]:
        """Return the address of the instruction after the one at
        ``ip``, or ``None`` if the length can't be determined.

        This is a pure read of the byte stream -- no register or memory
        writes, no thunk dispatch.  It is the emulator's independent
        second opinion about instruction boundaries: the JIT block
        emitter computes lengths on its own, and ``_validate_block``
        compares the two.  A disagreement means one of them is wrong,
        so this function has to follow the x86-64 encoding rules
        exactly -- in particular it must not mistake a two-byte
        ``0F`` escape for a ModR/M byte, must include the immediate
        carried by the 0F38/0F3A maps, and must treat ``0F A2``
        (CPUID) as a two-byte instruction with no ModR/M at all.
        """
        b0 = self.mem.read_u8(ip)

        # -- VEX / EVEX -------------------------------------------------
        # The VEX prefix and the opcode byte are part of the
        # instruction, and the 0F3A map always adds an 8-bit
        # immediate -- even in the register form.
        if b0 == 0xC5:                       # two-byte VEX
            opcode = self.mem.read_u8(ip + 2)
            modrm_off = ip + 3
            nxt = modrm_off + 1 + self._modrm_tail(
                modrm_off, self.mem.read_u8(modrm_off))
            return nxt + _vex_imm_bytes(VEX_MAP_0F, opcode)
        if b0 == 0xC4:                       # three-byte VEX
            vex1 = self.mem.read_u8(ip + 1)
            mm = (vex1 >> 2) & 7
            opcode = self.mem.read_u8(ip + 3)
            modrm_off = ip + 4
            nxt = modrm_off + 1 + self._modrm_tail(
                modrm_off, self.mem.read_u8(modrm_off))
            return nxt + _vex_imm_bytes(mm, opcode)
        if b0 == 0x62:                       # EVEX
            modrm_off = ip + 5
            nxt = modrm_off + 1 + self._modrm_tail(
                modrm_off, self.mem.read_u8(modrm_off))
            return nxt

        # -- prefixes ---------------------------------------------------
        rex_byte = 0
        while 0x40 <= b0 <= 0x4F:      # REX prefixes
            rex_byte = b0
            ip += 1
            b0 = self.mem.read_u8(ip)
        if b0 in (0x66, 0x67, 0xF0, 0xF2, 0xF3,
                  0x2E, 0x36, 0x3E, 0x26, 0x64, 0x65):
            ip += 1
            b0 = self.mem.read_u8(ip)
            while 0x40 <= b0 <= 0x4F:
                rex_byte = b0
                ip += 1
                b0 = self.mem.read_u8(ip)
        ip += 1                        # opcode byte

        def _modrm_end(off: int) -> int:
            """Return the address just past the ModR/M (+SIB+disp)."""
            return off + 1 + self._modrm_tail(off, self.mem.read_u8(off))

        # -- two-byte escape (0F) ---------------------------------------
        if b0 == 0x0F:
            b1 = self.mem.read_u8(ip)
            ip += 1                    # past the second opcode byte
            if b1 in _NO_MODRM_2:
                return ip
            if b1 == 0x38:             # three-byte escape, 0F 38 xx
                b2 = self.mem.read_u8(ip)
                ip += 1
                nxt = _modrm_end(ip)
                return nxt + (1 if b2 in _0F38_IMM8 else 0)
            if b1 == 0x3A:             # three-byte escape, 0F 3A xx
                ip += 1
                nxt = _modrm_end(ip)
                return nxt + 1         # always an 8-bit immediate
            if b1 == 0x0F:             # 3DNow!: modrm + imm8
                return _modrm_end(ip) + 1
            if 0x80 <= b1 <= 0x8F:     # Jcc rel32 -- no ModR/M
                return ip + 4
            if b1 in _MODRM_IMM8_2:
                return _modrm_end(ip) + 1
            return _modrm_end(ip)

        # -- one-byte opcodes -------------------------------------------
        if b0 in _NO_MODRM_1:
            return ip
        if b0 in _IMM8_ONLY_1:
            return ip + 1
        if b0 in _IMM32_ONLY_1:
            return ip + 4
        if 0x70 <= b0 <= 0x7F:         # Jcc rel8
            return ip + 1
        if b0 == 0xEB:                 # jmp rel8
            return ip + 1
        if b0 == 0xE8 or b0 == 0xE9:   # call/jmp rel32
            return ip + 4
        if 0xA0 <= b0 <= 0xA3:         # mov moffs -- 64-bit address
            return ip + 8
        if 0xB0 <= b0 <= 0xB7:         # mov r8, imm8
            return ip + 1
        if 0xB8 <= b0 <= 0xBF:         # mov r, imm32/imm64
            # Only a REX.W prefix turns the 32-bit immediate into an
            # 8-byte one.  ``rex_byte`` is the *last* REX prefix we
            # actually saw -- reading the opcode byte here (as an
            # earlier revision did) mis-detected REX.W for every
            # plain ``mov eax, imm32`` because 0xB8 has bit 3 set.
            return ip + (8 if (rex_byte & 0x8) else 4)
        if b0 == 0xC2:                 # ret imm16
            return ip + 2
        if b0 == 0xC8:                 # enter imm16, imm8
            return ip + 3
        if b0 == 0xCD:                 # int imm8
            return ip + 1
        if b0 in (0xD4, 0xD5):         # aam/aad (invalid in long mode)
            return ip + 1
        if b0 == 0xEA:                 # jmp far ptr (invalid in long mode)
            return ip + 6
        if 0xE0 <= b0 <= 0xE3:         # loop / jecxz
            return ip + 1
        if 0xE4 <= b0 <= 0xE7:         # in / out with an 8-bit port
            return ip + 1
        if b0 in _MODRM_IMM8_1:
            return _modrm_end(ip) + 1
        if b0 in _MODRM_IMM32_1:
            return _modrm_end(ip) + 4
        if b0 in (0xF6, 0xF7):
            # Group 3: only the TEST forms carry an immediate.
            modrm = self.mem.read_u8(ip)
            nxt = _modrm_end(ip)
            reg = (modrm >> 3) & 7
            if reg in (0, 1):
                return nxt + (1 if b0 == 0xF6 else 4)
            return nxt
        # Generic ModR/M opcode.
        return _modrm_end(ip)

'''

src = io.open(PATH, encoding="utf-8").read()
start = src.index("    def _instruction_length(self, ip: int) -> Optional[int]:")
end = src.index("    @staticmethod\n    def _modrm_tail(", start)
src = src[:start] + NEW + src[end:]
io.open(PATH, "w", encoding="utf-8", newline="").write(src)
print("patched")
