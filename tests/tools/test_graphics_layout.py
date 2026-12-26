"""Target composition and the C/ASM layout authority."""
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from asm_source import read_asm
from gen_ui_layout import layout_asm, layout_values


def main():
    classic = ROOT / "asm/spectrum/screen.asm"
    next_root = ROOT / "asm/next/screen.asm"
    assert 'asm/spectrum/screen.asm' not in next_root.read_text()
    assert 'asm/spectrum/screen.asm' not in (ROOT / "asm/next/extension_bank_next.asm").read_text()
    assert 'asm/next/' not in read_asm(classic)
    original = read_asm(classic)
    with tempfile.TemporaryDirectory() as temp:
        temp = Path(temp)
        (temp / "log_contract.h").write_text((ROOT / "src/spectrum/ui/log_contract.h").read_text())
        layout = temp / "layout_next.h"
        source = (ROOT / "src/spectrum/ui/layout_next.h").read_text()
        layout.write_text(source.replace('NETCHESSZX_INFO_PANEL_COL 18u', 'NETCHESSZX_INFO_PANEL_COL 19u'))
        assert layout_values(layout)['NETCHESSZX_INFO_PANEL_COL'] == '19'
        assert 'NETCHESSZX_INFO_PANEL_COL EQU 19' in read_asm(next_root, layout=layout)
        assert read_asm(classic) == original
        assert 'NETCHESSZX_MOVE_SLOT_SIZE EQU 32' in layout_asm(layout)
        layout.write_text(source + '\n#define INVALID call()!\n')
        try:
            layout_asm(layout)
        except ValueError:
            pass
        else:
            raise AssertionError('invalid assembler expression accepted')

    # Each resident stub must address the jump-table slot for its own entry.
    bank = (ROOT / "asm/next/extension_bank_next.asm").read_text()
    table = re.findall(r'^\s+jp (\w+)', bank, re.M)
    equs = (ROOT / "asm/next/extension_bank_layout.asm").read_text()
    slots = {name: int(offset or 0) // 3 for name, offset in re.findall(
        r'^(next_ext_\w+)\s+EQU next_extension_org(?: \+ (\d+))?$', equs, re.M)}
    stubs = ''.join((ROOT / f'asm/next/screen_extension_stubs_{part}.asm').read_text()
                    for part in ('top', 'tail'))
    pairs = []
    for entry, body in re.findall(r'^(\w+):(.*?)(?=^\w+:|\Z)', stubs, re.M | re.S):
        # A viewport hook can run before the original extension restore.
        target = re.search(r'\bcall next_ext_call\s+DEFB (next_ext_\w+) - next_extension_org', body)
        assert target, entry
        pairs.append((entry, target.group(1)))
    loader = (ROOT / "asm/next/overlay_loader_next.asm").read_text()
    for index, service in enumerate(("init", "set", "about"), start=49):
        target = f"next_ext_graphics_{service}"
        assert slots[target] == index
        assert f"ld hl, {target}" in loader
        pairs.append((f"next_graphics_bank_{service}", target))
    assert len(table) == len(slots) == 60
    retired = {'next_ext_render_game_timer_char', 'next_ext_render_menu_timer_char',
               'next_ext_draw_ikkle_text_abs_y',
               'next_ext_clear_text_row',
               'next_ext_draw_char64_at_tmp',
               'next_ext_draw_input_cursor',
               'next_ext_render_status_error',
               'next_ext_marker_set_mark',
               }
    assert len(pairs) == 52
    assert {target for _, target in pairs} == set(slots) - retired
    for target in retired:
        assert table[slots[target]] == 'next_retired_timer_char'
    for entry, target in pairs:
        assert table[slots[target]] == entry, (entry, target)
    print('Graphics layout ownership and 60 extension entries OK')


if __name__ == '__main__':
    main()
