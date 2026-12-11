"""Safely patch an existing VR-006 Export.lua + aircraft_state.py (local working tree).

Use on a Git branch; refuse unexpected source anchors. No admin privileges.
"""
from pathlib import Path
import argparse
import shutil


def replace_once(source: str, old: str, new: str, name: str) -> str:
    if new in source:
        print(f'[Mission Validator] Already patched: {name}')
        return source
    count = source.count(old)
    if count != 1:
        raise ValueError(f'{name}: expected exactly one original anchor, got {count}')
    return source.replace(old, new, 1)


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument('--repo', type=Path, default=Path.cwd())
    cli.add_argument('--apply', action='store_true', help='Perform changes (otherwise dry-run)')
    args = cli.parse_args()
    root = args.repo
    export = root / 'core/dcs/lua/Export.lua'
    model = root / 'core/models/aircraft_state.py'
    before_lua = export.read_text(encoding='utf-8')
    before_model = model.read_text(encoding='utf-8')

    # Append optional x/y local position to existing telemetry v1 JSON, retaining
    # all keys and the SHD3 flow intact. DCS local world x/z => mission x/y.
    old = '''        '"attitude":{"pitch_rad":%s,"bank_rad":%s}}}',
        sequence,'''
    new = '''        '"attitude":{"pitch_rad":%s,"bank_rad":%s},' ..
        '"local_position":{"x_m":%s,"y_m":%s}}}',
        sequence,'''
    lua = replace_once(before_lua, old, new, 'Export JSON layout')
    old_tail = '''        json_number(self_data.Pitch), json_number(self_data.Bank))'''
    new_tail = '''        json_number(self_data.Pitch), json_number(self_data.Bank),
        json_number(self_data.Position and self_data.Position.x),
        json_number(self_data.Position and self_data.Position.z))'''
    lua = replace_once(lua, old_tail, new_tail, 'Export local position arguments')

    old_model = '''{"attitude"})'''
    new_model = '''{"attitude", "local_position"})'''
    py = replace_once(before_model, old_model, new_model, 'AircraftState optional fields')
    old_anchor = '''        accel = _mapping(data["acceleration_g"], "acceleration_g")'''
    validation = '''        local_position = data.get("local_position")
        if local_position is not None:
            local_position = _mapping(local_position, "local_position")
            _fields(local_position, {"x_m", "y_m"}, "local_position")
            _number(local_position["x_m"], "local_position.x_m")
            _number(local_position["y_m"], "local_position.y_m")
        accel = _mapping(data["acceleration_g"], "acceleration_g")'''
    py = replace_once(py, old_anchor, validation, 'AircraftState local position validation')
    if args.apply:
        for path, before, after in ((export, before_lua, lua), (model, before_model, py)):
            if before != after:
                shutil.copy2(path, path.with_suffix(path.suffix + '.Mission Validator.bak'))
                path.write_text(after, encoding='utf-8')
                print('[Mission Validator] Patched:', path)
    else:
        print('[Mission Validator] Dry-run successful; run with --apply to patch')


if __name__ == '__main__':
    main()
