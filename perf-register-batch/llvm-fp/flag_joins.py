"""Find conditional branches whose input flags merge compare/test paths."""
from collections import defaultdict

from capstone import CS_GRP_JUMP
from capstone.x86_const import X86_OP_IMM


def compare_joins(start, code, transparent, conditions, jump_targets=None):
    jump_targets = jump_targets or {}
    predecessors = defaultdict(set)
    for address, instruction in code.items():
        name = instruction.mnemonic
        if name != "ret" and name != "jmp":
            predecessors[address + instruction.size].add(address)
        if instruction.group(CS_GRP_JUMP) and instruction.operands[0].type == X86_OP_IMM:
            predecessors[instruction.operands[0].imm].add(address)
        for destination in jump_targets.get(address, ()):
            predecessors[destination].add(address)

    inputs = defaultdict(set)
    branches = set()
    for address, instruction in code.items():
        if instruction.mnemonic not in conditions:
            continue
        pending = list(predecessors[address])
        visited = set()
        sources = set()
        while pending:
            previous = pending.pop()
            if previous in visited:
                continue
            visited.add(previous)
            before = code[previous]
            if before.mnemonic in ("cmp", "test"):
                sources.add(previous)
                continue
            if previous == start or not predecessors[previous] or (
                before.mnemonic not in transparent and before.mnemonic not in conditions
                and before.mnemonic != "jmp"
            ):
                sources.clear()
                break
            pending.extend(predecessors[previous])
        if sources:
            branches.add(address)
            for source in sources:
                inputs[source].add(instruction.mnemonic)
    return inputs, branches
