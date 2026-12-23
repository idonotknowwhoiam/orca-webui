"""Rewrite only the supported ORCA resource directives."""

import re

PAL_KEY = re.compile(r"(?i)(?<!\w)PAL\d+(?!\w)")
PAL_BLOCK = re.compile(r"(?ims)^\s*%pal\b(.*?)\bend\b")
NPROCS = re.compile(r"(?i)\bnprocs\s+\d+\b")
MAXCORE = re.compile(r"(?im)^\s*%maxcore\s+\d+\b")


def rewrite_resources(source: str, nprocs: int, memory_mib: int) -> str:
    maxcore = (3 * memory_mib) // (4 * nprocs) if nprocs > 0 else 0
    if nprocs <= 0 or maxcore <= 0:
        raise ValueError("Resource allocation is not positive")
    # Preserve comments by replacing only within the executable portions of lines.
    simple = []
    for line in source.splitlines(keepends=True):
        code = line.split("#", 1)[0]
        if code.lstrip().startswith("!"):
            simple.extend(PAL_KEY.finditer(code))
    blocks = list(PAL_BLOCK.finditer(source))
    maxcores = list(MAXCORE.finditer(source))
    if len(simple) + len(blocks) > 1 or len(maxcores) > 1:
        raise ValueError("Ambiguous repeated ORCA resource directive")
    if len(re.findall(r"(?im)^\s*%pal\b", source)) != len(blocks):
        raise ValueError("Unsupported %pal directive")
    if len(re.findall(r"(?im)^\s*%maxcore\b", source)) != len(maxcores):
        raise ValueError("Unsupported %maxcore directive")
    if blocks:
        block = blocks[0].group()
        if len(NPROCS.findall(block)) != 1:
            raise ValueError("Expected one nprocs value in %pal block")
        replaced = NPROCS.sub(f"nprocs {nprocs}", block)
        source = source[:blocks[0].start()] + replaced + source[blocks[0].end():]
    elif simple:
        lines = []
        for line in source.splitlines(keepends=True):
            code, separator, comment = line.partition("#")
            if code.lstrip().startswith("!"):
                code = PAL_KEY.sub("", code)
            lines.append(code + separator + comment)
        source = "%pal nprocs " + str(nprocs) + " end\n" + "".join(lines)
    else:
        source = f"%pal nprocs {nprocs} end\n" + source
    if maxcores:
        source = MAXCORE.sub(f"\n%maxcore {maxcore}", source, count=1)
    else:
        source = f"%maxcore {maxcore}\n" + source
    return source
