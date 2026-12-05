r"""
Repairs for old maps on Reforged (#220).

## Unit skins (#221)

Before the Reforged patches, the art of a unit (model, sound set, scale,
tint, shadow, walk and run speeds of the animation, weapon sounds, missile
launch and impact points) was a column of `Units\UnitUI.slk` and
`Units\UnitWeapons.slk`. The current game reads it from
`Units\UnitSkin.txt` and `Units\UnitWeaponsSkin.txt` instead: its own two
tables no longer have those columns, and the unit metadata marks every one
of those fields as a `Profile` (txt) field. A map that imports the old
tables (an old Slk-mode map) keeps the columns, and the game does not read
them, so its custom units lose their models.

`unit_skins(files)` writes the values of those columns into the two skin
files, for every row whose value is not the game's own one, and imports
them. A skin file the map already has is kept, and only the keys it lacks
are added to it. On the 1,025-map corpus, 24 maps import old unit tables;
23 of them already ship a `Units\UnitSkin.txt` with a `file=` line per row,
written by their authors for the same reason, and one does not.

## Ability levels (#222)

`Units\AbilityData.slk` has columns for 6 levels. For a level whose column
is empty, or above level 6, the game takes the value of level 4. Most rows
are filled to level 4, so a custom ability with more levels keeps working.
A row filled only to its own level count, such as `AHnt` with 3 levels,
has level 4 empty too, and the game then reads 0. Checked in the game on
2026-12-05 with a map that printed each level as
`BlzGetAbilityRealLevelField` reads it:

- Storm Bolt (`AHtb`, filled to level 4) with 8 levels: levels 5 to 8 read
  level 4's values (cooldown 9, damage 325). With the map's own damage 11,
  22, 33, 44 on levels 1 to 4, levels 5 and 6 still read 325, the table's
  value, not the map's.
- `AHnt` (filled to level 3) with 6 levels: levels 4 to 6 read 0 for the
  cooldown, mana cost, durations and area.

`ability_levels(files)` sets each such level that the map leaves unset to
the value of the last level the table fills, for every ability of
war3map.w3a that has more levels than its table row. A level whose value
the game reads from level 4 is left alone.
"""

import os
import re
import tempfile
from collections import Counter

from wc3files import gamedata
from wc3files.table.slk_file import SlkFile
from wc3files.w3o.data import ObjectFileType
from wc3files.w3o.object_metadata import ObjectMetaData, field_display_name, level_column

# imported table -> the skin file its art columns move to
SKIN_TABLES = {
     'Units\\UnitUI.slk': 'Units\\UnitSkin.txt',
     'Units\\UnitWeapons.slk': 'Units\\UnitWeaponsSkin.txt',
}
# old column names whose skin key is spelled differently
_ALIASES = {'weap1': 'weaptype1', 'weap2': 'weaptype2'}
_EMPTY = (None, '', '-', '_')
_SECTION = re.compile(r'^\s*\[([^\]]+)\]\s*$')


def _find(files, name):
     lower = name.lower()
     return next((k for k in files if k.lower() == lower), None)


def _slk_rows(data):
     handle = tempfile.NamedTemporaryFile(suffix='.slk', delete=False)
     handle.write(data)
     handle.close()
     try:
          table = SlkFile()
          table.read(handle.name)
          return table._data
     finally:
          os.remove(handle.name)


def _skin_sections(text):
     """{section: {key lower: (key, value)}} of a skin txt file."""
     out, section = {}, None
     for line in text.split('\n'):
          line = line.rstrip('\r')
          found = _SECTION.match(line)
          if found:
               section = out.setdefault(found.group(1), {})
               continue
          if section is None or '=' not in line or line.lstrip().startswith('//'):
               continue
          key, _, value = line.partition('=')
          section[key.strip().lower()] = (key.strip(), value.strip())
     return out


def _decode(data):
     try:
          return data.decode('utf-8-sig')
     except UnicodeDecodeError:
          return data.decode('cp1252', 'replace')


_game_skins = {}


def _game_skin(name):
     """The game's own skin file `name` (bundled, or from a game-data profile)."""
     relative = 'w3o/gamedata/' + name.split('\\')[-1]
     path = gamedata.path(relative)
     if path not in _game_skins:
          with open(path, 'rb') as handle:
               _game_skins[path] = _skin_sections(_decode(handle.read()))
     return _game_skins[path]


def _game_columns(table):
     relative = 'w3o/gamedata/' + table.split('\\')[-1]
     with open(gamedata.path(relative), 'rb') as handle:
          rows = _slk_rows(handle.read())
     return {str(c).lower() for row in rows.values() for c in row}


def _text(value):
     if isinstance(value, float) and value.is_integer():
          value = int(value)
     return str(value).strip()


def _same(old, game):
     """Whether an old table value and a game skin value say the same thing:
     numbers by value, paths without case, slash or model extension."""
     try:
          return float(old) == float(game)
     except (TypeError, ValueError):
          pass

     def path(value):
          value = str(value).strip().lower().replace('/', '\\')
          return re.sub(r'\.md[lx]$', '', value)
     return path(old) == path(game)


def _game_value(section, key):
     """The value the game's skin file gives `key` (lower case): the plain key,
     else the SD one, as an old map was made for the SD art."""
     for name in (key, key + ':sd'):
          if name in section:
               return section[name][1]
     return None


def _add_keys(text, added, line_ending):
     """`text` with the keys of `added` ({section: [(key, value)]}) put at the
     end of their section, or in a new section at the end."""
     lines = text.split(line_ending) if text else []
     trailing = bool(lines) and lines[-1] == ''
     if trailing:
          lines.pop()
     starts = [(i, m.group(1)) for i, m in
               ((i, _SECTION.match(line)) for i, line in enumerate(lines)) if m]
     ends = {}
     for number, (start, name) in enumerate(starts):
          end = starts[number + 1][0] if number + 1 < len(starts) else len(lines)
          while end > start + 1 and not lines[end - 1].strip():
               end -= 1
          ends[name] = end      # a section named twice: its last place
     inserts, tail = {}, []
     for name, entries in added.items():
          new = [f'{key}={value}' for key, value in entries]
          if name in ends:
               inserts.setdefault(ends[name], []).extend(new)
          else:
               tail += ([''] if lines or tail else []) + [f'[{name}]'] + new
     out = []
     for i, line in enumerate(lines):
          out += inserts.pop(i, [])
          out.append(line)
     out += inserts.pop(len(lines), [])
     out += tail
     return line_ending.join(out) + line_ending


def unit_skins(files):
     """Write the art columns of a map's old unit tables into its skin files.

     Returns (files, report). `files` is a {name: bytes} table; the input is
     not changed. The report has, per table, the columns that moved
     (`columns`) and, per skin file, how many keys were written (`written`,
     and `by_key`), kept because the map's skin file already has them
     (`kept`), or left out because they are the game's own value (`same`).
     """
     files = dict(files)
     report = {'tables': {}, 'skins': {}}
     for table, skin in SKIN_TABLES.items():
          member = _find(files, table)
          if member is None:
               continue
          rows = _slk_rows(files[member])
          if not rows:
               continue
          game = _game_skin(skin)
          known = {key for section in game.values() for key in section}
          current = _game_columns(table)
          header = list(next(iter(rows.values())))
          moved = {}
          for column in header:
               lower = str(column).lower()
               key = _ALIASES.get(lower, lower)
               if lower not in current and key in known:
                    moved[column] = key
          if not moved:
               continue
          report['tables'][member] = {'columns': list(moved), 'rows': len(rows)}

          existing = _find(files, skin)
          text = _decode(files[existing]) if existing else ''
          line_ending = '\r\n' if '\r\n' in text or not text else '\n'
          have = _skin_sections(text)
          spelling = {key: name for section in game.values()
                      for key, (name, _) in section.items()}
          added, counts = {}, Counter()
          stats = {'written': 0, 'kept': 0, 'same': 0}
          for row_id, row in rows.items():
               row_id = str(row_id)
               ours = {k.lower(): v for k, v in have.get(row_id, {}).items()}
               theirs = game.get(row_id, {})
               for column, key in moved.items():
                    value = row.get(column)
                    if value in _EMPTY or (isinstance(value, str) and value.strip() in _EMPTY):
                         continue
                    if key in ours:
                         stats['kept'] += 1
                         continue
                    if theirs:
                         game_value = _game_value(theirs, key)
                         if game_value is not None and _same(value, game_value):
                              stats['same'] += 1
                              continue
                    added.setdefault(row_id, []).append((spelling.get(key, column), _text(value)))
                    counts[spelling.get(key, column)] += 1
                    stats['written'] += 1
          if added:
               files[existing or skin] = _add_keys(text, added, line_ending).encode('utf-8')
          stats['sections'] = len(added)
          stats['by_key'] = dict(counts.most_common())
          stats['existing'] = existing is not None
          report['skins'][existing or skin] = stats
     return files, report


def _empty(value):
     return value is None or (isinstance(value, str) and value.strip() in _EMPTY)


def _ability_fields(base):
     """{column name: (mod id, definition)} of the level fields the table gives
     the ability `base`: one mod per column, a field made for `base` first."""
     specific, generic = {}, {}
     for mod, definition in ObjectMetaData.default().fields(ObjectFileType.Abilities).items():
          if definition.get('slk') != 'AbilityData' or not int(definition.get('repeat') or 0):
               continue
          name = field_display_name(definition)
          if base in str(definition.get('useSpecific') or '').split(','):
               specific.setdefault(name, (mod, definition))
          elif not definition.get('useSpecific') \
                    and base not in str(definition.get('notSpecific') or '').split(','):
               generic.setdefault(name, (mod, definition))
     return {**generic, **specific}


def _table_value(definition, value):
     """`value` as the field's type, or None when it is not one (an imported
     table can hold an id such as MBUR in a number column)."""
     kind = str(definition.get('type') or '')
     try:
          if kind in ('int', 'bool'):
               return int(float(value))
          if kind in ('real', 'unreal'):
               return float(value)
     except ValueError:
          return None
     return _text(value)


def ability_levels(files):
     """Fill the levels of a map's abilities that the game would read as 0.

     Returns (files, report). `files` is a {name: bytes} table; the input is
     not changed. For each ability of war3map.w3a with more levels than its
     row of Units\\AbilityData.slk (the map's own, when it imports one,
     else the game's), each field whose level 4 is empty in the table gets
     the value of the last level the table fills, on every level above it
     that the map leaves unset. A value of 0 is what the game reads anyway
     and is not written. The report gives `abilities` ({object id:
     {column: [levels]}}) and `values`, how many values were written.
     """
     from wc3files.w3o.object_file import ObjectFile
     from wc3files.w3o.object_override import _binary_type_for
     files = dict(files)
     report = {'abilities': {}, 'values': 0}
     member = _find(files, 'war3map.w3a')
     if member is None:
          return files, report
     with open(gamedata.path('w3o/gamedata/AbilityData.slk'), 'rb') as handle:
          table = _slk_rows(handle.read())
     imported = _find(files, 'Units\\AbilityData.slk')
     if imported is not None:
          table.update(_slk_rows(files[imported]))
     handler = ObjectFile()
     handler.read(files[member], object_type='w3a')
     data = handler.export_data()
     for kind in ('original', 'custom'):
          for object_id, entry in data['w3a'].get(kind, {}).items():
               base = entry.get('ID') or object_id
               row = table.get(base)
               if not row:
                    continue
               levels = (entry.get('alev') or {}).get('value', {}).get(0, row.get('levels'))
               try:
                    levels = int(levels)
               except (TypeError, ValueError):
                    continue
               for column, (mod, definition) in _ability_fields(base).items():
                    if not _empty(row.get(level_column(column, definition, 4))):
                         continue  # the game reads level 4's value above the table
                    filled = [level for level in range(1, 4)
                              if not _empty(row.get(level_column(column, definition, level)))]
                    if not filled or levels <= filled[-1]:
                         continue
                    value = _table_value(definition, row[level_column(column, definition,
                                                                       filled[-1])])
                    if value is None or value in (0, ''):
                         continue  # not a value of the field's type, or what the game reads anyway
                    current = entry.get(mod)
                    have = current.get('value', {}) if isinstance(current, dict) else {}
                    missing = [level for level in range(filled[-1] + 1, levels + 1)
                               if level not in have]
                    if not missing:
                         continue
                    if not isinstance(current, dict) or not isinstance(have, dict):
                         current = entry[mod] = {'value': {}, 'type': None, 'ptr': {}}
                    code, _sure = _binary_type_for(ObjectFileType.Abilities, mod,
                                                   definition.get('type'), value)
                    if current.get('type') is None:
                         current['type'] = code
                    elif code != current['type']:
                         types = current.setdefault(
                              'types', {lv: current['type'] for lv in current['value']})
                         types.update({level: code for level in missing})
                    for level in missing:
                         current['value'][level] = value
                         current.setdefault('ptr', {})[level] = int(definition.get('data') or 0)
                         if isinstance(current.get('seq'), dict):
                              current['seq'][level] = max(current['seq'].values(), default=-1) + 1
                    report['abilities'].setdefault(object_id, {})[column] = missing
                    report['values'] += len(missing)
     if report['values']:
          handler.import_data(data)
          files[member] = handler.to_bytes('w3a')
     return files, report
