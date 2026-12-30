"""A small x86-64 disassembler used by the diagnostics.

It reuses the emulator's own instruction-length oracle for boundaries, so
what it prints is guaranteed to line up with what the emulator decodes.
"""
import struct

REGS = ["rax", "rcx", "rdx", "rbx", "rsp", "rbp", "rsi", "rdi",
        "r8", "r9", "r10", "r11", "r12", "r13", "r14", "r15"]


def _s8(v):
    return v - 256 if v & 0x80 else v


def _s32(v):
    return v - 0x100000000 if v & 0x80000000 else v


def _reg(idx, size, rex_present):
    if rex_present:
        return REGS[idx & 0xF]
    if size == 1:
        return ["al", "cl", "dl", "bl", "ah", "ch", "dh", "bh"][idx & 7]
    if size == 2:
        return ["ax", "cx", "dx", "bx", "sp", "bp", "si", "di"][idx & 7]
    return ["eax", "ecx", "edx", "ebx", "esp", "ebp", "esi", "edi"][idx & 7]


class Disassembler:
    """Decode instructions using an Emulator for lengths and memory."""

    def __init__(self, emu):
        self.emu = emu

    # -- helpers ----------------------------------------------------
    def _u8(self, a):
        return self.emu.mem.read_u8(a)

    def _u16(self, a):
        return int.from_bytes(self.emu.mem.read(a, 2), "little")

    def _u32(self, a):
        return int.from_bytes(self.emu.mem.read(a, 4), "little")

    def _u64(self, a):
        return int.from_bytes(self.emu.mem.read(a, 8), "little")

    def _sib(self, modrm_addr, mod, rm, rex_x, rex_b):
        """Return (size_of_tail, text) for a ModR/M operand."""
        if mod == 3:
            return 0, None
        base = ""
        idx = ""
        disp = 0
        n = 0
        if rm == 4:                       # SIB byte
            sib = self._u8(modrm_addr)
            n = 1
            scale = sib >> 6
            index = ((sib >> 3) & 7) | rex_x
            b = (sib & 7) | (rex_b << 3)
            if index != 4:
                idx = f"{REGS[index]}*{1 << scale}"
            if (sib & 7) == 5 and mod == 0:
                disp = self._u32(modrm_addr + n)
                n += 4
                base = "rip"
            else:
                base = REGS[b]
        elif mod == 0 and rm == 5:
            disp = self._u32(modrm_addr)
            n = 4
            base = "rip"
        else:
            b = rm | (rex_b << 3)
            base = REGS[b]
        if mod == 1:
            d = _s8(self._u8(modrm_addr + n))
            n += 1
            disp += d
        elif mod == 2:
            d = _s32(self._u32(modrm_addr + n))
            n += 4
            disp += d
        parts = []
        if base:
            parts.append(base)
        if idx:
            parts.append(idx)
        if disp or not parts:
            if disp < 0:
                parts.append(f"-0x{-disp:x}")
            else:
                parts.append(f"0x{disp:x}")
        return n, "[" + "+".join(parts) + "]"

    # -- main --------------------------------------------------------
    def disasm(self, ip, length=None):
        """Return a list of (address, length, text) tuples."""
        out = []
        end = ip + length if length else ip + 0x100
        while ip < end:
            nxt = self.emu._instruction_length(ip)
            if nxt is None or nxt <= ip:
                break
            out.append((ip, nxt - ip, self._one(ip, nxt - ip)))
            ip = nxt
        return out

    def _one(self, ip, ln):
        raw = self.emu.mem.read(ip, ln)
        b0 = raw[0]
        p = 0
        rex = 0
        rex_present = False
        opsize16 = False
        while p < len(raw) and raw[p] in (0x66, 0x67, 0xF0, 0xF2, 0xF3,
                                          0x2E, 0x36, 0x3E, 0x26, 0x64,
                                          0x65):
            if raw[p] == 0x66:
                opsize16 = True
            p += 1
        while p < len(raw) and 0x40 <= raw[p] <= 0x4F:
            rex = raw[p] - 0x40
            rex_present = True
            p += 1
        rex_w = bool(rex & 0x8)
        rex_r = (rex & 0x4) << 1
        rex_x = (rex & 0x2) << 2
        rex_b = bool(rex & 0x1)
        size = 8 if rex_w else 4
        if p >= len(raw):
            return "(bad)"
        op = raw[p]
        p += 1

        # two-byte escape
        if op == 0x0F:
            if p >= len(raw):
                return "(truncated 0f)"
            b1 = raw[p]
            p += 1
            return self._two(ip, raw, p, b1, rex, rex_w, rex_r, rex_x,
                             rex_b, size, opsize16)
        # VEX
        if op in (0xC4, 0xC5):
            return self._vex(ip, raw, p, op, rex_x, rex_b)

        # ---- one byte ----
        if 0x50 <= op <= 0x57:
            return f"push {_reg((op - 0x50) | (8 if rex_b else 0), 8, True)}"
        if 0x58 <= op <= 0x5F:
            return f"pop {_reg((op - 0x58) | (8 if rex_b else 0), 8, True)}"
        if op == 0x90:
            return "nop"
        if op == 0x98:
            return "cdqe" if rex_w else "cwde"
        if op == 0x99:
            return "cqo" if rex_w else "cdq"
        if op == 0x9B:
            return "wait"
        if op == 0x9C:
            return "pushfq"
        if op == 0x9D:
            return "popfq"
        if op == 0x9E:
            return "sahf"
        if op == 0x9F:
            return "lahf"
        if op == 0xC3:
            return "ret"
        if op == 0xC2:
            return f"ret 0x{self._u16(ip + p):x}"
        if op == 0xC9:
            return "leave"
        if op == 0xCC:
            return "int3"
        if op == 0xCD:
            return f"int 0x{raw[p]:x}"
        if op == 0xF4:
            return "hlt"
        if op == 0xF5:
            return "cmc"
        if op == 0xF8:
            return "clc"
        if op == 0xF9:
            return "stc"
        if op == 0xFA:
            return "cli"
        if op == 0xFB:
            return "sti"
        if op == 0xFC:
            return "cld"
        if op == 0xFD:
            return "std"
        if op == 0xF1:
            return "int1"
        if op == 0x68:
            v = self._u32(ip + p)
            return f"push 0x{v:x}"
        if op == 0x6A:
            v = _s8(raw[p])
            return f"push 0x{v & 0xFFFFFFFFFFFFFFFF:x}"
        if op == 0xE8:
            v = _s32(self._u32(ip + p))
            return f"call 0x{ip + ln + v:x}"
        if op == 0xE9:
            v = _s32(self._u32(ip + p))
            return f"jmp 0x{ip + ln + v:x}"
        if op == 0xEB:
            v = _s8(raw[p])
            return f"jmp 0x{ip + ln + v:x}"
        if 0x70 <= op <= 0x7F:
            v = _s8(raw[p])
            return f"{_JCC[op - 0x70]} 0x{ip + ln + v:x}"
        if 0xB0 <= op <= 0xB7:
            return f"mov {_reg((op - 0xB0) | (8 if rex_b else 0), 1, True)}, " \
                   f"0x{raw[p]:x}"
        if 0xB8 <= op <= 0xBF:
            if rex_w:
                v = self._u64(ip + p)
            else:
                v = self._u32(ip + p)
            return f"mov {_reg((op - 0xB8) | (8 if rex_b else 0), 8, True)}, " \
                   f"0x{v:x}"
        if 0xA0 <= op <= 0xA3:
            return f"mov moffs, 0x{self._u64(ip + p):x}"
        if op == 0xA8:
            return f"test al, 0x{raw[p]:x}"
        if op == 0xA9:
            return f"test eax, 0x{self._u32(ip + p):x}"
        if op == 0x6C:
            return "insb"
        if op == 0x6D:
            return "insw"
        if op == 0x6E:
            return "outsb"
        if op == 0x6F:
            return "outsw"
        if op == 0xA4:
            return "movsb"
        if op == 0xA5:
            return "movsq" if rex_w else "movsd"
        if op == 0xAA:
            return "stosb"
        if op == 0xAB:
            return "stosq" if rex_w else "stosd"
        if op == 0xAC:
            return "lodsb"
        if op == 0xAD:
            return "lodsq" if rex_w else "lodsd"
        if op == 0xAE:
            return "scasb"
        if op == 0xAF:
            return "scasq" if rex_w else "scasd"
        if op == 0xD7:
            return "xlat"

        # ALU group 00-3F
        if op < 0x40 and (op & 7) < 6 and (op & 0x38) not in (0x38,):
            pass
        if op <= 0x3F and (op & 0x07) <= 0x03 and (op & 0x38) != 0x38:
            aluop = op >> 3
            form = op & 7
            if form in (0, 1):
                # op r/m, r
                modrm = raw[p]
                mod = (modrm >> 6) & 3
                reg = ((modrm >> 3) & 7) | rex_r
                rm = modrm & 7
                n, mem = self._sib(ip + p + 1, mod, rm, rex_x, rex_b)
                if mod == 3:
                    rmname = _reg(rm | (8 if rex_b else 0), size, True)
                else:
                    rmname = mem
                opnd = f"{_reg(reg, size, True)}, {rmname}"
                if form == 0:
                    return f"{_ALU[aluop]} {opnd}"
                return f"{_ALU[aluop]} {rmname}, {_reg(reg, size, True)}"
            if form == 4:
                return f"{_ALU[aluop]} al, 0x{raw[p + 1]:x}"
            if form == 5:
                v = self._u32(ip + p + 1)
                return f"{_ALU[aluop]} eax, 0x{v:x}"
        # 38-3F: cmp r/m, r
        if 0x38 <= op <= 0x3F and (op & 7) <= 0x03:
            aluop = (op >> 3) & 7
            modrm = raw[p]
            mod = (modrm >> 6) & 3
            reg = ((modrm >> 3) & 7) | rex_r
            rm = modrm & 7
            n, mem = self._sib(ip + p + 1, mod, rm, rex_x, rex_b)
            rmname = (_reg(rm | (8 if rex_b else 0), size, True)
                      if mod == 3 else mem)
            if op & 7 == 0:
                return f"cmp {rmname}, {_reg(reg, size, True)}"
            return f"cmp {_reg(reg, size, True)}, {rmname}"

        # 80/81/83 group 1
        if op in (0x80, 0x81, 0x83):
            modrm = raw[p]
            mod = (modrm >> 6) & 3
            reg = (modrm >> 3) & 7
            rm = modrm & 7
            n, mem = self._sib(ip + p + 1, mod, rm, rex_x, rex_b)
            rmname = (_reg(rm | (8 if rex_b else 0), 1 if op == 0x80 else size,
                           True) if mod == 3 else mem)
            if op == 0x80:
                imm = f"0x{raw[p + 1 + n]:x}"
            elif op == 0x81:
                imm = f"0x{self._u32(ip + p + 1 + n):x}"
            else:
                imm = f"0x{raw[p + 1 + n] & 0xFF:x}"
            return f"{_ALU[reg]} {rmname}, {imm}"
        # 84/85 test
        if op in (0x84, 0x85):
            modrm = raw[p]
            mod = (modrm >> 6) & 3
            reg = ((modrm >> 3) & 7) | rex_r
            rm = modrm & 7
            n, mem = self._sib(ip + p + 1, mod, rm, rex_x, rex_b)
            rmname = (_reg(rm | (8 if rex_b else 0), 1 if op == 0x84 else size,
                           True) if mod == 3 else mem)
            return f"test {rmname}, {_reg(reg, 1 if op == 0x84 else size, True)}"
        # 88-8B mov
        if op in (0x88, 0x89, 0x8A, 0x8B):
            modrm = raw[p]
            mod = (modrm >> 6) & 3
            reg = ((modrm >> 3) & 7) | rex_r
            rm = modrm & 7
            n, mem = self._sib(ip + p + 1, mod, rm, rex_x, rex_b)
            osz = 1 if op in (0x88, 0x8A) else size
            rmname = (_reg(rm | (8 if rex_b else 0), osz, True)
                      if mod == 3 else mem)
            if op in (0x88, 0x89):
                return f"mov {rmname}, {_reg(reg, osz, True)}"
            return f"mov {_reg(reg, osz, True)}, {rmname}"
        if op == 0x8D:
            modrm = raw[p]
            mod = (modrm >> 6) & 3
            reg = ((modrm >> 3) & 7) | rex_r
            rm = modrm & 7
            n, mem = self._sib(ip + p + 1, mod, rm, rex_x, rex_b)
            return f"lea {_reg(reg, size, True)}, {mem}"
        if op == 0x8F:
            modrm = raw[p]
            mod = (modrm >> 6) & 3
            rm = modrm & 7
            n, mem = self._sib(ip + p + 1, mod, rm, rex_x, rex_b)
            return f"pop {mem}"
        # C6/C7 mov imm
        if op in (0xC6, 0xC7):
            modrm = raw[p]
            mod = (modrm >> 6) & 3
            rm = modrm & 7
            n, mem = self._sib(ip + p + 1, mod, rm, rex_x, rex_b)
            if mod == 3:
                mem = _reg(rm | (8 if rex_b else 0),
                           1 if op == 0xC6 else size, True)
            if op == 0xC6:
                imm = f"0x{raw[p + 1 + n]:x}"
            else:
                imm = f"0x{self._u32(ip + p + 1 + n):x}"
            return f"mov {mem}, {imm}"
        # shift group C0/C1/D0-D3
        if op in (0xC0, 0xC1, 0xD0, 0xD1, 0xD2, 0xD3):
            modrm = raw[p]
            mod = (modrm >> 6) & 3
            reg = (modrm >> 3) & 7
            rm = modrm & 7
            n, mem = self._sib(ip + p + 1, mod, rm, rex_x, rex_b)
            osz = 1 if op in (0xC0, 0xD0, 0xD2) else size
            rmname = (_reg(rm | (8 if rex_b else 0), osz, True)
                      if mod == 3 else mem)
            kind = _SHIFT[reg]
            if op in (0xC0, 0xC1):
                return f"{kind} {rmname}, 0x{raw[p + 1 + n]:x}"
            if op in (0xD0, 0xD1):
                return f"{kind} {rmname}, 1"
            return f"{kind} {rmname}, cl"
        # FE/FF group 4/5
        if op in (0xFE, 0xFF):
            modrm = raw[p]
            mod = (modrm >> 6) & 3
            reg = (modrm >> 3) & 7
            rm = modrm & 7
            n, mem = self._sib(ip + p + 1, mod, rm, rex_x, rex_b)
            osz = 1 if op == 0xFE else size
            rmname = (_reg(rm | (8 if rex_b else 0), osz, True)
                      if mod == 3 else mem)
            if op == 0xFE:
                return f"{['inc', 'dec'][reg - 0]} {rmname}"
            if reg == 0:
                return f"inc {rmname}"
            if reg == 1:
                return f"dec {rmname}"
            if reg == 2:
                return f"call {rmname}"
            if reg == 4:
                return f"jmp {rmname}"
            if reg == 6:
                return f"push {rmname}"
            return f"(grp5 /{reg}) {rmname}"
        # 63 movsxd
        if op == 0x63:
            modrm = raw[p]
            mod = (modrm >> 6) & 3
            reg = ((modrm >> 3) & 7) | rex_r
            rm = modrm & 7
            n, mem = self._sib(ip + p + 1, mod, rm, rex_x, rex_b)
            rmname = (_reg(rm | (8 if rex_b else 0), 4, True)
                      if mod == 3 else mem)
            return f"movsxd {_reg(reg, 8, True)}, {rmname}"
        # 69/6B imul
        if op in (0x69, 0x6B):
            modrm = raw[p]
            mod = (modrm >> 6) & 3
            reg = ((modrm >> 3) & 7) | rex_r
            rm = modrm & 7
            n, mem = self._sib(ip + p + 1, mod, rm, rex_x, rex_b)
            rmname = (_reg(rm | (8 if rex_b else 0), size, True)
                      if mod == 3 else mem)
            if op == 0x69:
                imm = f"0x{self._u32(ip + p + 1 + n):x}"
            else:
                imm = f"0x{raw[p + 1 + n] & 0xFF:x}"
            return f"imul {_reg(reg, size, True)}, {rmname}, {imm}"
        # F6/F7 group 3
        if op in (0xF6, 0xF7):
            modrm = raw[p]
            mod = (modrm >> 6) & 3
            reg = (modrm >> 3) & 7
            rm = modrm & 7
            n, mem = self._sib(ip + p + 1, mod, rm, rex_x, rex_b)
            osz = 1 if op == 0xF6 else size
            rmname = (_reg(rm | (8 if rex_b else 0), osz, True)
                      if mod == 3 else mem)
            if reg in (0, 1):
                if op == 0xF6:
                    imm = f"0x{raw[p + 1 + n]:x}"
                else:
                    imm = f"0x{self._u32(ip + p + 1 + n):x}"
                return f"{'test' if reg == 0 else 'test'} {rmname}, {imm}"
            return f"{['test', 'test', 'not', 'neg', 'mul', 'imul', 'div', 'idiv'][reg]} {rmname}"
        return f"(op {op:02x} ?{raw.hex(' ')})"

    def _two(self, ip, raw, p, b1, rex, rex_w, rex_r, rex_x, rex_b,
             size, opsize16):
        if 0x80 <= b1 <= 0x8F:
            v = _s32(self._u32(ip + p))
            return f"{_JCC[b1 - 0x80]} 0x{ip + p + 4 + v:x}"
        if 0x90 <= b1 <= 0x9F:
            modrm = raw[p]
            mod = (modrm >> 6) & 3
            rm = modrm & 7
            n, mem = self._sib(ip + p + 1, mod, rm, rex_x, rex_b)
            name = _reg(rm | (8 if rex_b else 0), 1, True) if mod == 3 else mem
            return f"set{_CC[b1 - 0x90]} {name}"
        if 0x40 <= b1 <= 0x4F:
            modrm = raw[p]
            mod = (modrm >> 6) & 3
            reg = ((modrm >> 3) & 7) | rex_r
            rm = modrm & 7
            n, mem = self._sib(ip + p + 1, mod, rm, rex_x, rex_b)
            src = (_reg(rm | (8 if rex_b else 0), size, True)
                   if mod == 3 else mem)
            return f"cmov{_CC[b1 - 0x40]} {_reg(reg, size, True)}, {src}"
        if b1 == 0xA2:
            return "cpuid"
        if b1 == 0x31:
            return "rdtsc"
        if b1 == 0x1F:
            modrm = raw[p]
            mod = (modrm >> 6) & 3
            rm = modrm & 7
            n, mem = self._sib(ip + p + 1, mod, rm,rex_x, rex_b)
            return f"nop {mem}"
        if b1 in (0xB6, 0xBE, 0xB7, 0xBF):
            modrm = raw[p]
            mod = (modrm >> 6) & 3
            reg = ((modrm >> 3) & 7) | rex_r
            rm = modrm & 7
            n, mem = self._sib(ip + p + 1, mod, rm, rex_x, rex_b)
            srcsz = 1 if b1 in (0xB6, 0xBE) else 2
            src = (_reg(rm | (8 if rex_b else 0), srcsz, True)
                   if mod == 3 else mem)
            mn = "movzx" if b1 in (0xB6, 0xB7) else "movsx"
            return f"{mn} {_reg(reg, size, True)}, {src}"
        if 0xC8 <= b1 <= 0xCF:
            return f"bswap {_reg((b1 - 0xC8) | (8 if rex_b else 0), size, True)}"
        # generic modrm
        modrm = raw[p]
        mod = (modrm >> 6) & 3
        reg = ((modrm >> 3) & 7) | rex_r
        rm = modrm & 7
        n, mem = self._sib(ip + p + 1, mod, rm, rex_x, rex_b)
        rmname = (_reg(rm | (8 if rex_b else 0), size, True)
                  if mod == 3 else mem)
        return f"(0F {b1:02x}) {rmname}, {_reg(reg, size, True)}"

    def _vex(self, ip, raw, p, op, rex_x, rex_b):
        if op == 0xC5:
            vex1 = raw[p]
            opcode = raw[p + 1]
            modrm_off = ip + p + 2
        else:
            vex1 = raw[p]
            vex2 = raw[p + 1]
            opcode = raw[p + 2]
            modrm_off = ip + p + 3
        modrm = self.emu.mem.read_u8(modrm_off)
        mod = (modrm >> 6) & 3
        reg = ((modrm >> 3) & 7)
        rm = modrm & 7
        n, mem = self._sib(modrm_off + 1, mod, rm, rex_x, rex_b)
        rmname = (_reg(rm | (8 if rex_b else 0), 8, True)
                  if mod == 3 else mem)
        return f"(vex {opcode:02x}) {rmname}, {REGS[reg]}"


_ALU = ["add", "or", "adc", "sbb", "and", "sub", "xor", "cmp"]
_SHIFT = ["rol", "ror", "rcl", "rcr", "shl", "shr", "shl", "sar"]
_JCC = ["jo", "jno", "jb", "jae", "je", "jne", "jbe", "ja",
        "js", "jns", "jp", "jnp", "jl", "jge", "jle", "jg"]
_CC = ["o", "no", "b", "ae", "e", "ne", "be", "a",
       "s", "ns", "p", "np", "l", "ge", "le", "g"]
