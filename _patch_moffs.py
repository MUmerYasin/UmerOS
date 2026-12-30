"""One-shot patch: 64-bit moffs offsets and the jmp-far advance."""
import io

PATH = r"compatibility\x86_runner.py"

SUBS = [
    # mov al, moffs8
    ("""        if op == 0xA0:
            # mov al, moffs8 -- load byte from absolute 16-bit offset.
            moffs = struct.unpack("<H", self.mem.read(ip, 2))[0]
            self.regs.set(REG_RAX, (self.regs.get(REG_RAX) & ~0xFF)
                          | self.mem.read_u8(moffs))
            self.regs.set(15, ip + 2)
            return""",
     """        if op == 0xA0:
            # mov al, moffs8 -- load byte from an absolute address.
            # In 64-bit mode the moffs field is a full 64-bit address.
            moffs = struct.unpack("<Q", self.mem.read(ip, 8))[0]
            self.regs.set(REG_RAX, (self.regs.get(REG_RAX) & ~0xFF)
                          | self.mem.read_u8(moffs))
            self.regs.set(15, ip + 8)
            return"""),
    # mov ax/eax/rax, moffs
    ("""        if op == 0xA1:
            # mov ax/eax/rax, moffs -- load word/dword/qword.
            moffs = struct.unpack("<H", self.mem.read(ip, 2))[0]""",
     """        if op == 0xA1:
            # mov ax/eax/rax, moffs -- load word/dword/qword.
            # In 64-bit mode the moffs field is a full 64-bit address.
            moffs = struct.unpack("<Q", self.mem.read(ip, 8))[0]"""),
    ("""                | self.mem.read_u16(moffs))
            self.regs.set(15, ip + 2)
            return""",
     """                | self.mem.read_u16(moffs))
            self.regs.set(15, ip + 8)
            return"""),
    # mov moffs8, al
    ("""        if op == 0xA2:
            # mov moffs8, al -- store byte to absolute 16-bit offset.
            moffs = struct.unpack("<H", self.mem.read(ip, 2))[0]
            self.mem.write_u8(moffs, self.regs.get(REG_RAX) & 0xFF)
            self.regs.set(15, ip + 2)
            return""",
     """        if op == 0xA2:
            # mov moffs8, al -- store byte to an absolute address.
            # In 64-bit mode the moffs field is a full 64-bit address.
            moffs = struct.unpack("<Q", self.mem.read(ip, 8))[0]
            self.mem.write_u8(moffs, self.regs.get(REG_RAX) & 0xFF)
            self.regs.set(15, ip + 8)
            return"""),
    # mov moffs, ax/eax/rax
    ("""        if op == 0xA3:
            # mov moffs, ax/eax/rax -- store word/dword/qword.
            moffs = struct.unpack("<H", self.mem.read(ip, 2))[0]""",
     """        if op == 0xA3:
            # mov moffs, ax/eax/rax -- store word/dword/qword.
            # In 64-bit mode the moffs field is a full 64-bit address.
            moffs = struct.unpack("<Q", self.mem.read(ip, 8))[0]"""),
    ("""                self.mem.write_u16(moffs, self.regs.get(REG_RAX) & 0xFFFF)
            self.regs.set(15, ip + 2)
            return""",
     """                self.mem.write_u16(moffs, self.regs.get(REG_RAX) & 0xFFFF)
            self.regs.set(15, ip + 8)
            return"""),
    # jmp far ptr -- invalid in long mode, treat as a 7-byte NOP
    ("""        if op == 0xEA:
            # jmp far ptr -- in 64-bit flat mode the segment selector
            # is ignored, so we just jump to the absolute offset.
            offset = struct.unpack("<Q", self.mem.read(ip, 8))[0]
            self.regs.set(15, offset)
            return""",
     """        if op == 0xEA:
            # jmp far ptr -- undefined in 64-bit mode.  Treat it as a
            # seven-byte no-op so the decoder stays in sync.
            self.regs.set(15, ip + 6)
            return"""),
]

src = io.open(PATH, encoding="utf-8").read()
for old, new in SUBS:
    if src.count(old) != 1:
        raise SystemExit(f"expected exactly one match, got "
                         f"{src.count(old)} for:\n{old[:70]}")
    src = src.replace(old, new)
io.open(PATH, "w", encoding="utf-8", newline="").write(src)
print("patched", len(SUBS), "sites")
