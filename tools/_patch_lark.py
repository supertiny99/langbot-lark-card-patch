"""Patch LangBot's lark.py: strip the hardcoded 'LangBot' header div and
rewrite the footer AI disclaimer.

Stdlib-only by design. CLI:
  python3 _patch_lark.py <input.py> <output.py>     # patch + write
  python3 _patch_lark.py --dry-run <input.py>       # only print match stats

Exits 0 on success, 1 on patch failure, 2 on I/O or usage error.
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path


class PatchError(Exception):
    """Raised when the patcher cannot safely transform the input."""


# Structural regex matching the exact header div block.
# Indentation-tolerant so both the deep-nested occurrence in create_card_id
# and the shallower one in _update_card_layout match. The img_key value is
# matched loosely so icon asset changes don't break detection.
_HEADER_DIV_PATTERN = re.compile(
    r"""
    ^[ \t]*\{[ \t]*\n                              # opening brace of the div dict
    [ \t]*'tag':[ \t]*'div',[ \t]*\n               # 'tag': 'div',
    [ \t]*'text':[ \t]*\{[ \t]*\n                  # 'text': {
    [ \t]*'tag':[ \t]*'plain_text',[ \t]*\n
    [ \t]*'content':[ \t]*'LangBot',[ \t]*\n
    [ \t]*'text_size':[ \t]*'normal',[ \t]*\n
    [ \t]*'text_align':[ \t]*'left',[ \t]*\n
    [ \t]*'text_color':[ \t]*'default',[ \t]*\n
    [ \t]*\},[ \t]*\n                              # closing of 'text' dict,
    [ \t]*'icon':[ \t]*\{[ \t]*\n                  # 'icon': {
    [ \t]*'tag':[ \t]*'custom_icon',[ \t]*\n
    [ \t]*'img_key':[ \t]*'[^']+',[ \t]*\n
    [ \t]*\},[ \t]*\n                              # closing of 'icon' dict,
    [ \t]*\},[ \t]*\n                              # closing of the div dict + trailing comma
    """,
    re.MULTILINE | re.VERBOSE,
)

MIN_MATCH_COUNT = 1

# Footer AI-disclaimer rewrite. Both occurrences (card creation in
# create_card_id and layout update in _update_card_layout) carry the identical
# single-line string inside a <font color="grey-600">…</font> wrapper. A plain
# substring replace is maximally robust here — unlike the header div block it
# has no indentation/structure to depend on, so we avoid a structural regex.
# The <font> wrapper is kept intact so the grey styling is preserved.
_FOOTER_DISCLAIMER_OLD = (
    '以上内容由 AI 生成，仅供参考。更多详细、准确信息可点击引用链接查看'
)
_FOOTER_DISCLAIMER_NEW = (
    '以上内容由AI生成，仅供参考，建议联系所在社区核实确认。'
)
MIN_FOOTER_MATCH_COUNT = 1


def patch_lark(src: str) -> str:
    """Return *src* with the LangBot header divs removed and the footer
    AI disclaimer rewritten.

    Header: requires at least MIN_MATCH_COUNT structural matches. Zero means
    upstream either already removed the header (no patch needed — but then you
    shouldn't be running this) or refactored it (regex needs updating).

    Footer: requires at least MIN_FOOTER_MATCH_COUNT occurrences of the old
    disclaimer text. Zero means upstream changed the wording (update
    _FOOTER_DISCLAIMER_OLD).

    Raises PatchError on any shortfall, or if the result fails ast.parse
    (defensive — should never trigger if the transforms matched cleanly).
    """
    # --- 1. strip the hardcoded "LangBot" header divs ---
    matches = list(_HEADER_DIV_PATTERN.finditer(src))
    if len(matches) < MIN_MATCH_COUNT:
        raise PatchError(
            f"found {len(matches)} header div blocks; expected at least "
            f"{MIN_MATCH_COUNT}. Upstream either removed the header "
            f"(no patch needed) or changed its shape (regex needs updating)."
        )

    # Delete from end to start so earlier match offsets stay valid.
    patched = src
    for m in reversed(matches):
        patched = patched[: m.start()] + patched[m.end():]

    # --- 2. rewrite the footer AI disclaimer (keeps the <font> wrapper) ---
    footer_count = patched.count(_FOOTER_DISCLAIMER_OLD)
    if footer_count < MIN_FOOTER_MATCH_COUNT:
        raise PatchError(
            f"found {footer_count} footer disclaimer occurrences; expected at "
            f"least {MIN_FOOTER_MATCH_COUNT}. Upstream changed the disclaimer "
            f"text (update _FOOTER_DISCLAIMER_OLD)."
        )
    patched = patched.replace(_FOOTER_DISCLAIMER_OLD, _FOOTER_DISCLAIMER_NEW)

    try:
        ast.parse(patched)
    except SyntaxError as exc:
        raise PatchError(f"patched output is not valid Python: {exc}") from exc

    return patched


def _cli(argv: list[str]) -> int:
    # --dry-run mode: read input, report stats, do not write.
    if len(argv) == 3 and argv[1] == '--dry-run':
        input_path = Path(argv[2])
        try:
            src = input_path.read_text(encoding='utf-8')
        except OSError as exc:
            sys.stderr.write(f"failed to read {input_path}: {exc}\n")
            return 2
        matches = list(_HEADER_DIV_PATTERN.finditer(src))
        footer_count = src.count(_FOOTER_DISCLAIMER_OLD)
        sys.stdout.write(
            f"found {len(matches)} header div block(s) "
            f"(minimum {MIN_MATCH_COUNT})\n"
        )
        sys.stdout.write(
            f"found {footer_count} footer disclaimer occurrence(s) "
            f"(minimum {MIN_FOOTER_MATCH_COUNT})\n"
        )
        if len(matches) < MIN_MATCH_COUNT or footer_count < MIN_FOOTER_MATCH_COUNT:
            return 1
        try:
            ast.parse(patch_lark(src))
            sys.stdout.write("dry-run: patched output is valid Python\n")
        except PatchError as exc:
            sys.stderr.write(f"dry-run: patch would fail: {exc}\n")
            return 1
        return 0

    # Write mode: <input> <output>
    if len(argv) != 3:
        sys.stderr.write(
            f"usage:\n"
            f"  {argv[0]} <input lark.py> <output lark.py>\n"
            f"  {argv[0]} --dry-run <input lark.py>\n"
        )
        return 2

    input_path = Path(argv[1])
    output_path = Path(argv[2])

    try:
        src = input_path.read_text(encoding='utf-8')
    except OSError as exc:
        sys.stderr.write(f"failed to read {input_path}: {exc}\n")
        return 2

    try:
        patched = patch_lark(src)
    except PatchError as exc:
        sys.stderr.write(f"patch failed: {exc}\n")
        return 1

    header = (
        '# AUTO-GENERATED by _patch_lark.py — do not hand-edit.\n'
        '# Regenerate via regen-lark-patch.sh.\n'
    )

    # Atomic write: temp + rename, so a crash mid-write never leaves a
    # half-written patches/lark.py that would break the container.
    tmp_path = output_path.with_suffix(output_path.suffix + '.tmp')
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path.write_text(header + patched, encoding='utf-8')
        tmp_path.replace(output_path)
    except OSError as exc:
        sys.stderr.write(f"failed to write {output_path}: {exc}\n")
        return 2

    sys.stdout.write(f"patched {input_path} -> {output_path}\n")
    return 0


if __name__ == '__main__':
    sys.exit(_cli(sys.argv))
