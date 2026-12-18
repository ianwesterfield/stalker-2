"""Disassemble one function of a PE image by RVA, naming string and call targets.

usage: disasm.py <exe> <begin rva hex> <end rva hex> [max instructions]
"""

import sys

import capstone
from capstone import x86_const

from crash_stack_strings import Image


def main() -> None:
    image = Image(sys.argv[1])
    begin, end = int(sys.argv[2], 16), int(sys.argv[3], 16)
    limit = int(sys.argv[4]) if len(sys.argv) > 4 else 400
    start = image.offset(begin)
    code = image.data[start:start + end - begin]
    engine = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    engine.detail = True

    for count, instruction in enumerate(engine.disasm(code, begin)):
        if count >= limit:
            print("   ...")
            break

        note = ""

        for operand in instruction.operands:
            if operand.type == x86_const.X86_OP_MEM and operand.mem.base == x86_const.X86_REG_RIP:
                target = instruction.address + instruction.size + operand.mem.disp
                text = image.string_at(target)
                note = f'  ; {target:#x} "{text[:60]}"' if text else f"  ; {target:#x} ({image.section_name(target)})"

            if operand.type == x86_const.X86_OP_IMM and instruction.mnemonic in ("call", "jmp") and not begin <= operand.imm < end:
                callee = image.function_at(operand.imm)
                hints = image.strings_in(callee)[:3] if callee and callee[1] - callee[0] < 60000 else []
                note = f"  ; -> {operand.imm:#x} {hints if hints else ''}"

        print(f"{instruction.address:#9x}  {instruction.mnemonic:8} {instruction.op_str}{note}")


if __name__ == "__main__":
    main()
