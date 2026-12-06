"""The map script the World Editor writes (#488).

The game does not read `war3map.w3i` for the players, the forces or the
start locations, nor `war3mapUnits.doo` for the placed units: it runs
`config` and `main` in `war3map.j`, which the World Editor writes from those
files each time it saves. `map_script` writes the same script from a map's
files, so that a map made or edited outside the editor runs as its data
says.

What is written, and from where:

- `config`: map name and description, player and team counts, the game
  placement, a start location per player, then the player setup;
- `InitCustomPlayerSlots`, `InitCustomTeams` and `InitAllyPriorities`, from
  the players and forces of `war3map.w3i`;
- `main`: camera bounds, the day/night models, fog, weather, sound
  environment, ambient sounds and music, then one call per generated part;
- the units of `war3mapUnits.doo` (`CreateAllUnits` and the functions it
  calls, with each unit's mana, life, gold, acquisition range, hero level,
  attributes, skills, items, waygate and item drops) and its items
  (`CreateAllItems`);
- `CreateRegions` from `war3map.w3r`, `CreateCameras` from `war3map.w3c`;
- the item tables of `war3map.w3i` and of each unit (`*_DropItems`);
- `InitUpgrades` and `InitTechTree` from the upgrade and tech tables of
  `war3map.w3i`.

The trigger code (`InitCustomTriggers`, `RunInitializationTriggers`, the
variables `InitGlobals` sets and the `gg_unit_`/`gg_dest_` names the
triggers use) comes from `war3map.wtg` and `war3map.wct` and is not written
here: `triggers` takes it as text, and `named` the creation numbers of the
units and items the triggers name.

The rules were read from the 313 scripts the World Editor saved in the
benchmark corpus: compared with the saved functions, spacing aside, 95.9% of
21,174 come out the same. A sound with a label keeps only what differs from
the label's row in the game's sound tables (bundled as sound_labels.json).
Two formats exist:
editors before 7000 write `call F( a, b )` and `F(  )`, later ones `call
F(a, b)` and `F()`; `spaced` picks one, by default from the editor version
in `war3map.w3i`.
"""
import math
import re
import struct

from wc3files.data import ObjectFileType

__all__ = ['map_script', 'gg_name']

# Ambient sounds by tileset, from TriggerData.txt (AmbientThemeDay/Night).
_AMBIENT = {
    'A': 'Ashenvale', 'B': 'Barrens', 'C': 'Felwood', 'D': 'Dungeon', 'E': 'DungeonCave',
    'F': 'LordaeronFall', 'I': 'IceCrown', 'J': 'DalaranRuins', 'K': 'BlackCitadel',
    'L': 'LordaeronSummer', 'N': 'Northrend', 'O': 'BlackCitadel', 'Q': 'VillageFall',
    'V': 'Village', 'W': 'LordaeronWinter', 'X': 'Dalaran', 'Y': 'CityScape',
    'Z': 'SunkenRuins',
}
# Day/night models by the light setting of war3map.w3i, or by the tileset
# when it has none; every other letter uses Lordaeron's (measured on the
# corpus: A, C, D, J, X and u differ, the 14 others seen use Lordaeron's).
_DNC = {'A': 'Ashenvale', 'C': 'Felwood', 'D': 'Dungeon', 'J': 'Dalaran', 'X': 'Dalaran',
        'u': 'Underground'}
_RACES = {0: 'RACE_PREF_RANDOM', 1: 'RACE_PREF_HUMAN', 2: 'RACE_PREF_ORC',
          3: 'RACE_PREF_UNDEAD', 4: 'RACE_PREF_NIGHTELF', 5: 'RACE_PREF_USER_SELECTABLE'}
# The race whose interface a player sees (version 39 `hud_skin`): one
# RACE_PREF bit; any other value is written as random, as the editor does.
_RACE_SKINS = {1: 'RACE_PREF_HUMAN', 2: 'RACE_PREF_ORC', 4: 'RACE_PREF_NIGHTELF',
               8: 'RACE_PREF_UNDEAD', 16: 'RACE_PREF_DEMON', 32: 'RACE_PREF_RANDOM',
               64: 'RACE_PREF_USER_SELECTABLE', 128: 'RACE_PREF_FORSAKEN'}
_CONTROLS = {1: 'MAP_CONTROL_USER', 2: 'MAP_CONTROL_COMPUTER', 3: 'MAP_CONTROL_NEUTRAL',
             4: 'MAP_CONTROL_RESCUABLE'}
_NEUTRAL_HOSTILE, _NEUTRAL_PASSIVE = 24, 27
_START_LOCATION = 'sloc'
_GOLD_ABILITIES = ('Agld', 'Abgm', 'Aegm')
_CAMERA_FIELDS = (
    ('z_offset', 'CAMERA_FIELD_ZOFFSET'), ('rotation', 'CAMERA_FIELD_ROTATION'),
    ('angle_of_attack', 'CAMERA_FIELD_ANGLE_OF_ATTACK'),
    ('distance', 'CAMERA_FIELD_TARGET_DISTANCE'), ('roll', 'CAMERA_FIELD_ROLL'),
    ('field_of_view', 'CAMERA_FIELD_FIELD_OF_VIEW'), ('far_clipping_plane', 'CAMERA_FIELD_FARZ'),
    ('near_clipping_plane', 'CAMERA_FIELD_NEARZ'), ('local_pitch', 'CAMERA_FIELD_LOCAL_PITCH'),
    ('local_yaw', 'CAMERA_FIELD_LOCAL_YAW'), ('local_roll', 'CAMERA_FIELD_LOCAL_ROLL'),
    ('dof_distance', 'CAMERA_FIELD_DEPTH_OF_FIELD_DISTANCE'),
    ('dof_scale', 'CAMERA_FIELD_DEPTH_OF_FIELD_SCALE'), ('pos_absolute_z', 'CAMERA_FIELD_ZABSOLUTE'),
)
_DROP_HEAD = '''    local widget  trigWidget = null
    local unit    trigUnit   = null
    local integer itemID     = 0
    local boolean canDrop    = true

    set trigWidget = bj_lastDyingWidget
    if (trigWidget == null) then
        set trigUnit = GetTriggerUnit()
    endif

    if (trigUnit != null) then
        set canDrop = not IsUnitHidden(trigUnit)
        if (canDrop and GetChangingUnit() != null) then
            set canDrop = (GetChangingUnitPrevOwner() == Player(PLAYER_NEUTRAL_AGGRESSIVE))
        endif
    endif

    if (canDrop) then'''
_DROP_TAIL = '''    endif

    set bj_lastDyingWidget = null
    call DestroyTrigger(GetTriggeringTrigger())'''


def gg_name(kind, name):
    """The global the editor names a region, camera or sound after: `gg_rct_`
    and the name, with every character other than a letter, a digit or `_`
    made `_`."""
    return f'gg_{kind}_' + re.sub(r'[^0-9A-Za-z_]', '_', name)


def _real(value, digits=1):
    text = f'{value:.{digits}f}'
    return '0.' + '0' * digits if text == '-0.' + '0' * digits else text


def _code(value):
    return "'" + value + "'"


def _f32(value):
    return struct.unpack('<f', struct.pack('<f', value))[0]


def _degrees(radians):
    """A facing in degrees as the editor computes it, in single precision
    (17,069 of 17,129 corpus facings agree to the third decimal; double
    precision gives 17,041)."""
    return _f32(_f32(radians) * _f32(180 / math.pi)) % 360


def _ground_z(terrain, x, y):
    """The ground height at (x, y): the four tile corners around it,
    interpolated as the game does."""
    width, height, tiles = terrain['width'], terrain['height'], terrain['tiles']

    def corner(i, j):
        i, j = min(max(i, 0), width - 1), min(max(j, 0), height - 1)
        tile = tiles[j * width + i]
        return (tile['ground_height'] - 8192 + (tile['layer_height'] - 2) * 512) / 4

    fx, fy = (x - terrain['offset_x']) / 128, (y - terrain['offset_y']) / 128
    i, j = math.floor(fx), math.floor(fy)
    ax, ay = fx - i, fy - j
    return (corner(i, j) * (1 - ax) * (1 - ay) + corner(i + 1, j) * ax * (1 - ay)
            + corner(i, j + 1) * (1 - ax) * ay + corner(i + 1, j + 1) * ax * ay)


def _bool(value):
    return 'true' if value else 'false'


def _unset(value):
    """The "use the label's value" mark of war3map.w3s: -1, or 2**32 read as
    a real (the bytes 0x4F800000)."""
    return value == -1 or value == 4294967296.0


def _plain_orders():
    """{ability id: (Order, Unorder)} for the abilities with no Orderon,
    bundled in autocast_orders.json."""
    import json
    import os
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'autocast_orders.json')
    with open(path, encoding='utf-8') as handle:
        return {k: tuple(v) for k, v in json.load(handle).get('plain', {}).items()}


_SOUND_LABELS = None


def _sound_label(label):
    """[channel, pitch, min distance, max distance, cutoff] of a sound label,
    from the game's UI/SoundInfo/*.slk (bundled as sound_labels.json), or
    None for a label the game does not have. A cutoff of "_" is the largest
    float."""
    global _SOUND_LABELS
    if _SOUND_LABELS is None:
        import json
        import os
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sound_labels.json')
        with open(path, encoding='utf-8') as handle:
            _SOUND_LABELS = json.load(handle)
    row = _SOUND_LABELS.get(label) if label else None
    if row is not None and row[4] is None:
        row = row[:4] + [_f32(3.4028234663852886e38)]
    return row


def _differs(value, label_value):
    """Whether a sound field must be written: always without a label row,
    otherwise only when it is not the label's value."""
    return label_value is None or _f32(value) != _f32(label_value)


class _Writer:

    def __init__(self, spaced, classified=True, filters=False):
        self.spaced = spaced
        self.classified = classified
        self.filters = filters
        self.known_item = None

    def call(self, name, *args):
        if not args:
            return f'{name}(  )' if self.spaced else f'{name}()'
        inner = ', '.join(str(a) for a in args)
        return f'{name}( {inner} )' if self.spaced else f'{name}({inner})'

    def function(self, name, body, locals_=()):
        lines = [f'function {name} takes nothing returns nothing']
        lines += [f'    local {line}' for line in locals_]
        lines += body
        lines.append('endfunction')
        return '\n'.join(lines)


def _read(files, name, cls, *args):
    data = files.get(name)
    if data is None:
        return None
    instance = cls()
    instance.read(data, *args) if args else instance.read(data)
    return instance


def _base_data():
    from wc3files.w3o.object_base_data import BaseObjectData
    return BaseObjectData.default()


def _object_rows(files):
    """{id: (template id, {field code: value})} for the custom units, items
    and abilities, and for the base ones the map changed, from war3map.w3u,
    war3map.w3t and war3map.w3a."""
    from wc3files.w3o import ObjectFile
    rows = {}
    for name in ('war3map.w3u', 'war3map.w3t', 'war3map.w3a'):
        data = files.get(name)
        if data is None:
            continue
        ext = name.rsplit('.', 1)[1]
        try:
            objects = ObjectFile()
            objects.read(data, ext)
            table = objects.get_data()[ext]
        except Exception:
            continue
        for kind in ('original', 'custom'):
            for key, entry in (table.get(kind) or {}).items():
                fields = {code: field.get('value') for code, field in entry.items()
                          if isinstance(field, dict)}
                rows[key] = (entry.get('ID', key), fields)
    return rows


class _Objects:
    """What the generator needs to know of a unit or item type: whether it is
    a building, an item, and an ability's autocast order."""

    def __init__(self, files):
        self.base = _base_data()
        self.custom = _object_rows(files)

    def _unit(self, unit_id):
        row = self.base.get(ObjectFileType.Units, unit_id)
        if row is None and unit_id in self.custom:
            row = self.base.get(ObjectFileType.Units, self.custom[unit_id][0])
        return row

    def is_building(self, unit_id):
        if 'ubdg' in self.custom.get(unit_id, ('', {}))[1]:
            return bool(self.custom[unit_id][1]['ubdg'])
        row = self._unit(unit_id)
        return bool(row and str(row.get('isbldg', '0')) == '1')

    def is_item(self, type_id):
        return (self.base.get(ObjectFileType.Items, type_id) is not None
                or (type_id in self.custom
                    and self.base.get(ObjectFileType.Items, self.custom[type_id][0]) is not None))

    def team_color(self, unit_id):
        """The team colour the map set for a unit type (`utco`), or -1."""
        value = self.custom.get(unit_id, ('', {}))[1].get('utco')
        if value is None:
            value = (self._unit(unit_id) or {}).get('teamColor', -1)
        try:
            return int(value)
        except (TypeError, ValueError):
            return -1

    def is_gold_mine(self, unit_id):
        """Whether a unit type has a gold mine ability (Agld, Abgm or Aegm), in
        the abilities the map gave it or else in its template's."""
        fields = self.custom.get(unit_id, ('', {}))[1]
        abilities = fields.get('uabi')
        if abilities is None:
            abilities = (self._unit(unit_id) or {}).get('abilList', '')
        return any(a in _GOLD_ABILITIES for a in str(abilities).split(','))

    def template(self, unit_id):
        """The base type a unit type was made from (itself for a base type)."""
        return self.custom[unit_id][0] if unit_id in self.custom else unit_id

    def ability_code(self, ability_id):
        """The base ability whose code an ability runs: its template's
        `code` column (ACmf runs ANms)."""
        base = self.template(ability_id)
        row = self.base.get(ObjectFileType.Abilities, base)
        return (row or {}).get('code') or base


# The class letter of a random item id (`Y`, the letter, `I`, the level as a
# character counted from '0'), as measured on the corpus. The equipment ids
# of the 3.0 editor (`Z...`) are not decoded and stay four-character codes.
_ITEM_CLASSES = {'Y': 'ITEM_TYPE_ANY', 'i': 'ITEM_TYPE_PERMANENT', 'j': 'ITEM_TYPE_CHARGED',
                 'k': 'ITEM_TYPE_POWERUP', 'l': 'ITEM_TYPE_ARTIFACT'}


def _random_item(item_id, w):
    """A random item id as the editor writes it, no item (an empty id) as -1,
    and any other id as a four-character code. Without item classes (map
    flag 0x8000) the class is dropped: `ChooseRandomItem(level)`; editors
    from 7000 on add the 3.0 filters."""
    if not item_id.strip('\0\xff '):
        return -1
    if len(item_id) == 4 and item_id[0] == 'Y' and item_id[2] == 'I' and item_id[1] in _ITEM_CLASSES:
        level = ord(item_id[3]) - ord('0')
        if not w.classified:
            return w.call('ChooseRandomItem', level)
        if w.filters:
            return w.call('ChooseRandomItemExWithFilter', _ITEM_CLASSES[item_id[1]], level,
                          'EQUIPMENT_TYPE_ANY', 'ITEMTAG_TYPE_ANY')
        return w.call('ChooseRandomItemEx', _ITEM_CLASSES[item_id[1]], level)
    if w.known_item and not w.known_item(item_id) and item_id[0] != 'Z':
        return -1      # an item the map no longer has
    return _code(item_id)


def _drop_function(w, name, sets):
    body = [_DROP_HEAD]
    for index, items in enumerate(sets):
        body.append(f'        // Item set {index}')
        body.append('        call ' + w.call('RandomDistReset'))
        total = 0
        for item in items:
            total += item['chance']
            body.append('        call ' + w.call('RandomDistAddItem', _random_item(item['id'], w),
                                                   item['chance']))
        if total < 100:
            # The rest of the chance drops nothing.
            body.append('        call ' + w.call('RandomDistAddItem', -1, 100 - total))
        body.append('        set itemID = ' + w.call('RandomDistChoose'))
        body += ['        if (trigUnit != null) then',
                 '            call ' + w.call('UnitDropItem', 'trigUnit', 'itemID'),
                 '        else',
                 '            call ' + w.call('WidgetDropItem', 'trigWidget', 'itemID'),
                 '        endif', '']
    body.append(_DROP_TAIL)
    return f'function {name} takes nothing returns nothing\n' + '\n'.join(body) + '\nendfunction'


class _Generator:

    def __init__(self, files, spaced=None, named=(), triggers=None, durations=None,
                 destructables=False, initialization=False):
        from wc3files.w3i import W3iFile
        from wc3files.w3e import TerrainFile
        self.files = files
        self.info = _read(files, 'war3map.w3i', W3iFile).get_data()
        terrain = _read(files, 'war3map.w3e', TerrainFile)
        self.terrain = terrain.get_data() if terrain else None
        if spaced is None:
            spaced = self.info.get('editor_version', 0) < 7000
        self.w = _Writer(spaced, classified=bool(self.info.get('flags', 0) & 0x8000),
                         filters=self.info.get('editor_version', 0) >= 7000)
        self.named = set(named)
        self.triggers = triggers
        self.durations = durations or {}
        self.destructables = destructables
        self.initialization = initialization
        self.objects = _Objects(files)
        self.w.known_item = self.objects.is_item
        self.flags = self.info.get('flags', 0)
        self.units = self._units()
        self.regions = self._regions()
        from wc3files.w3x.placed_code import _autocast_orders, rect_name
        self.autocast = _autocast_orders()
        self.orders = {**_plain_orders(), **self.autocast}
        self.item_tables = {t['id'] for t in self.info.get('random_item_tables') or ()}
        self.region_names = {}
        for region in self.regions:
            # The editor trims the name, and does not number a name used
            # twice: both regions set the same global.
            self.region_names[region.index] = rect_name((region.name or '').strip())
        self.cameras = self._cameras()
        self.functions = []      # (name, text) in script order
        self.globals = []        # (type, name)

    # -- data -----------------------------------------------------------

    def _units(self):
        from wc3files.doo import MapUnitsFile
        doo = _read(self.files, 'war3mapUnits.doo', MapUnitsFile)
        units = doo.get_data()['units'] if doo else []
        for index, unit in enumerate(units):
            unit['_index'] = index
        return units

    def _regions(self):
        from wc3files.w3r import RegionFile
        regions = _read(self.files, 'war3map.w3r', RegionFile)
        return list(regions.get_regions().values()) if regions else []

    def _cameras(self):
        from wc3files.w3c import CameraFile
        cameras = _read(self.files, 'war3map.w3c', CameraFile)
        return cameras.get_data()['cameras'] if cameras else []

    def flag(self, bit):
        return bool(self.flags & (1 << bit))

    @property
    def players(self):
        return self.info['players']

    # -- units ------------------------------------------------------------

    def _unit_name(self, unit):
        if unit['creation_number'] in self.named:
            return f"gg_unit_{unit['id']}_{unit['creation_number']:04d}"
        return None

    def _unit_lines(self, unit):
        w = self.w
        name = self._unit_name(unit)
        if name:
            self.globals.append(('unit', name))
        target = name or 'u'
        x, y = _real(unit['position'][0]), _real(unit['position'][1])
        facing = _real(_degrees(unit['rotation']), 3)
        template = self.objects.template(unit['id'])
        if template == 'ugol':
            create = w.call('CreateBlightedGoldmine', 'p', x, y, facing)
        elif unit.get('has_skin', False):
            create = w.call('BlzCreateUnitWithSkin', 'p', _code(unit['id']), x, y, facing,
                            _code(unit.get('skin') or unit['id']))
        else:
            create = w.call('CreateUnit', 'p', _code(unit['id']), x, y, facing)
        # The order of these calls is the editor's, measured on the corpus.
        lines = [f'    set {target} = {create}']
        if unit.get('hero_level', 1) > 1:
            lines.append('    call ' + w.call('SetHeroLevel', target, unit['hero_level'], 'false'))
        for stat, func in zip(unit.get('hero_stats') or (), ('SetHeroStr', 'SetHeroAgi', 'SetHeroInt')):
            if stat:
                lines.append('    call ' + w.call(func, target, stat, 'true'))
        if unit.get('hp', -1) != -1:
            lines.append('    set life = ' + w.call('GetUnitState', target, 'UNIT_STATE_LIFE'))
            lines.append('    call ' + w.call('SetUnitState', target, 'UNIT_STATE_LIFE',
                                               f"{unit['hp'] / 100:.2f} * life"))
        if unit.get('mp', -1) != -1:
            lines.append('    call ' + w.call('SetUnitState', target, 'UNIT_STATE_MANA', unit['mp']))
        if unit.get('waygate', -1) != -1:
            region = self._region_name(unit['waygate'])
            if region:
                lines.append('    call ' + w.call('WaygateSetDestination', target,
                                                   f'GetRectCenterX({region})', f'GetRectCenterY({region})'))
                lines.append('    call ' + w.call('WaygateActivate', target, 'true'))
        color = unit.get('color', -1)
        if color in (-1, None):
            color = self.objects.team_color(unit['id'])
        if color not in (-1, None):
            lines.append('    call ' + w.call('SetUnitColor', target, f'ConvertPlayerColor({color})'))
        if unit.get('target_acquisition', -1) not in (-1, -1.0):
            value = unit['target_acquisition']
            lines.append('    call ' + w.call('SetUnitAcquireRange', target,
                                               _real(200.0 if value == -2 else value)))
        if self.objects.is_gold_mine(unit['id']):
            lines.append('    call ' + w.call('SetResourceAmount', target, unit.get('gold', 12500)))
        orders = []
        for ability in unit.get('abilities') or ():
            for _ in range(ability.get('level', 0)):
                lines.append('    call ' + w.call('SelectHeroSkill', target, _code(ability['ability_id'])))
            # The editor looks the order up by the code the ability runs
            # (ACmf runs ANms). With autocast set it issues Orderon, or, for
            # a base ability, Order; a creep, which casts by default, gets
            # Orderoff otherwise. An ability made in the map always gets an
            # order, "" when its code has no Orderon.
            ability_id = ability['ability_id']
            code = self.objects.ability_code(ability_id)
            on, off = self.orders.get(code, ('', ''))
            if ability_id != self.objects.template(ability_id):
                orders.append(on if ability.get('autocast') and code in self.autocast else '')
            elif ability.get('autocast'):
                if on:
                    orders.append(on)
            elif code in self.autocast and unit.get('owner') == 24:
                orders.append(off)
        for order in orders:
            lines.append('    call ' + w.call('IssueImmediateOrder', target, f'"{order}"'))
        for item in unit.get('inventory') or ():
            lines.append('    call ' + w.call('UnitAddItemToSlotById', target, _code(item['item_id']),
                                               item['slot']))
        drop = self._drop_name(unit)
        if drop:
            lines.append('    set t = ' + w.call('CreateTrigger'))
            lines.append('    call ' + w.call('TriggerRegisterUnitEvent', 't', target, 'EVENT_UNIT_DEATH'))
            lines.append('    call ' + w.call('TriggerRegisterUnitEvent', 't', target,
                                               'EVENT_UNIT_CHANGE_OWNER'))
            lines.append('    call ' + w.call('TriggerAddAction', 't', f'function {drop}'))
        return lines

    def _drop_name(self, unit):
        if unit.get('item_table_id', -1) != -1:
            if unit['item_table_id'] not in self.item_tables:
                return None       # a table the map no longer has
            return f"ItemTable{unit['item_table_id']:06d}_DropItems"
        if unit.get('item_sets'):
            # Numbered by the record's place in war3mapUnits.doo, not by its
            # creation number.
            return f"Unit{unit['_index']:06d}_DropItems"
        return None

    def _region_name(self, index):
        return self.region_names.get(index)

    def _owner_function(self, name, player, units):
        body = [f'    local player p = Player({player})', '    local unit u', '    local integer unitID',
                '    local trigger t', '    local real life', '']
        for unit in units:
            body += self._unit_lines(unit)
        return f'function {name} takes nothing returns nothing\n' + '\n'.join(body) + '\nendfunction'

    def unit_functions(self):
        placed = [u for u in self.units if u['id'] != _START_LOCATION
                  and not self.objects.is_item(u['id'])]
        if not placed:
            return []
        out = []
        drops = [(self._drop_name(u), u) for u in placed if u.get('item_sets')
                 and u.get('item_table_id', -1) == -1]
        for name, unit in drops:
            sets = [[{'id': i['item_id'], 'chance': i['chance']} for i in s] for s in unit['item_sets']]
            out.append((name, _drop_function(self.w, name, sets)))
        by_owner = {}
        for unit in sorted(placed, key=lambda u: u['creation_number']):
            by_owner.setdefault(unit['owner'], []).append(unit)
        players = sorted(o for o in by_owner if o < _NEUTRAL_HOSTILE)
        buildings, units = [], []
        for owner in players:
            b = [u for u in by_owner[owner] if self.objects.is_building(u['id'])]
            n = [u for u in by_owner[owner] if not self.objects.is_building(u['id'])]
            if b:
                buildings.append(f'CreateBuildingsForPlayer{owner}')
                out.append((buildings[-1], self._owner_function(buildings[-1], owner, b)))
            if n:
                units.append(f'CreateUnitsForPlayer{owner}')
                out.append((units[-1], self._owner_function(units[-1], owner, n)))
        groups = []          # (function, player, units), in the order CreateAllUnits calls them
        for owner, player, label in ((_NEUTRAL_HOSTILE, 'PLAYER_NEUTRAL_AGGRESSIVE', 'NeutralHostile'),
                                     (_NEUTRAL_PASSIVE, 'PLAYER_NEUTRAL_PASSIVE', 'NeutralPassive')):
            group = by_owner.get(owner, [])
            groups.append((f'Create{label}Buildings', player,
                           [u for u in group if self.objects.is_building(u['id'])]))
        groups.append(('CreatePlayerBuildings', None, buildings))
        for owner, player, label in ((_NEUTRAL_HOSTILE, 'PLAYER_NEUTRAL_AGGRESSIVE', 'NeutralHostile'),
                                     (_NEUTRAL_PASSIVE, 'PLAYER_NEUTRAL_PASSIVE', 'NeutralPassive')):
            group = by_owner.get(owner, [])
            groups.append((f'Create{label}', player,
                           [u for u in group if not self.objects.is_building(u['id'])]))
        groups.append(('CreatePlayerUnits', None, units))
        calls = []
        for name, player, members in groups:
            if player is None:
                out.append((name, self.w.function(name, ['    call ' + self.w.call(f) for f in members])))
            elif members:
                out.append((name, self._owner_function(name, player, members)))
            else:
                continue
            calls.append(name)
        out.append(('CreateAllUnits', self.w.function(
            'CreateAllUnits', ['    call ' + self.w.call(c) for c in calls])))
        return out

    def item_function(self):
        items = [u for u in self.units if self.objects.is_item(u['id'])]
        if not items:
            return []
        w = self.w
        # The editor sorts the items by type. Within a type its order follows
        # neither the creation numbers nor the file; the creation number is
        # used here, so a map with two items of a type may differ in order.
        items.sort(key=lambda u: (u['id'], u['creation_number']))
        colored = any(u.get('color', -1) not in (-1, None) for u in items)
        body = (['    local item i'] if colored else []) + ['    local integer itemID', '']
        for item in items:
            x, y = _real(item['position'][0]), _real(item['position'][1])
            if item.get('has_skin', False):
                create = w.call('BlzCreateItemWithSkin', _code(item['id']), x, y,
                                _code(item.get('skin') or item['id']))
            else:
                create = w.call('CreateItem', _code(item['id']), x, y)
            target = None
            if item['creation_number'] in self.named:
                target = f"gg_item_{item['id']}_{item['creation_number']:04d}"
                self.globals.append(('item', target))
            color = item.get('color', -1)
            if color not in (-1, None):
                target = target or 'i'
            if target:
                body.append(f'    set {target} = {create}')
            else:
                body.append('    call ' + create)
            if color not in (-1, None):
                body.append('    call ' + w.call('SetItemColor', target, f'ConvertPlayerColor({color})'))
        return [('CreateAllItems', w.function('CreateAllItems', body))]

    # -- regions and cameras ---------------------------------------------

    def region_function(self):
        if not self.regions:
            return []
        w = self.w
        body = []
        for region in self.regions:
            name = self.region_names[region.index]
            self.globals.append(('rect', name))
            body.append(f'    set {name} = ' + w.call('Rect', _real(region.left), _real(region.bottom),
                                                      _real(region.right), _real(region.top)))
            effect = region.weather_effect
            effect = effect.decode('latin-1') if isinstance(effect, bytes) else (effect or '')
            if effect.strip('\0'):
                body.append('    set we = ' + w.call('AddWeatherEffect', name, _code(effect)))
                body.append('    call ' + w.call('EnableWeatherEffect', 'we', 'true'))
            if region.ambient_sound and self.terrain:
                # The sound plays at the region's centre, on the ground.
                cx, cy = (region.left + region.right) / 2, (region.bottom + region.top) / 2
                body.append('    call ' + w.call('SetSoundPosition', region.ambient_sound, _real(cx),
                                                   _real(cy), _real(_ground_z(self.terrain, cx, cy))))
                body.append('    call ' + w.call('RegisterStackedSound', region.ambient_sound, 'true',
                                                   _real(region.right - region.left),
                                                   _real(region.top - region.bottom)))
        head = ['    local weathereffect we', '']
        return [('CreateRegions', 'function CreateRegions takes nothing returns nothing\n'
                 + '\n'.join(head + body) + '\nendfunction')]

    def camera_function(self):
        if not self.cameras:
            return []
        w = self.w
        body = ['']
        for camera in self.cameras:
            name = gg_name('cam', camera.get('cinematic_name', ''))
            self.globals.append(('camerasetup', name))
            body.append(f'    set {name} = ' + w.call('CreateCameraSetup'))
            for field, constant in _CAMERA_FIELDS:
                if field in camera:
                    body.append('    call ' + w.call('CameraSetupSetField', name, constant,
                                                       _real(camera[field]), '0.0'))
            body.append('    call ' + w.call('CameraSetupSetDestPosition', name, _real(camera['target_x']),
                                               _real(camera['target_y']), '0.0'))
            if 'free_camera' in camera:
                kind = int.from_bytes(bytes(camera['free_camera'])[:4].ljust(4, b'\0'), 'little')
                body.append('    call ' + w.call('BlzCameraSetupSetCameraType', name, kind))
            body.append('')
        return [('CreateCameras', 'function CreateCameras takes nothing returns nothing\n'
                 + '\n'.join(body) + '\nendfunction')]

    # -- sounds --------------------------------------------------------------

    def _sounds(self):
        from wc3files.w3s import SoundsFile
        sounds = _read(self.files, 'war3map.w3s', SoundsFile)
        return sounds.get_data()['sounds'] if sounds else []

    def sound_function(self):
        """InitSounds from war3map.w3s. A field the file leaves at its "use
        the label's value" mark (-1, or 2**32 for a real) is not written.
        The duration is the length of the sound file, which war3map.w3s
        does not keep: it is written only for the paths `durations` gives."""
        sounds = self._sounds()
        if not sounds:
            return []
        w = self.w
        body = []
        for sound in sounds:
            name = sound['name']
            path = '"' + sound['file_path'].replace('\\', '\\\\') + '"'
            flags = sound['flags']
            if flags & 8:
                self.globals.append(('string', name))
                # Music with a label keeps the label, which the game resolves.
                value = '"' + sound['slk_label'] + '"' if sound.get('slk_label') else path
                body.append(f'    set {name} = {value}')
                continue
            self.globals.append(('sound', name))
            body.append(f'    set {name} = ' + w.call(
                'CreateSound', path, _bool(flags & 1), _bool(flags & 2), _bool(flags & 4),
                sound['fade_in_rate'], sound['fade_out_rate'], '"' + sound['eax_setting'] + '"'))
            if sound.get('slk_label'):
                body.append('    call ' + w.call('SetSoundParamsFromLabel', name,
                                                   '"' + sound['slk_label'] + '"'))
            fields, dialogue = [], []
            duration = self.durations.get(sound['file_path'])
            if duration is not None:
                fields.append('    call ' + w.call('SetSoundDuration', name, duration))
            # With a label, an unset field counts as its default, and a field
            # equal to the label's own value is not written.
            row = _sound_label(sound.get('slk_label'))
            labelled = bool(sound.get('slk_label'))
            channel = 0 if _unset(sound['channel']) else sound['channel']
            if (labelled or not _unset(sound['channel'])) and \
                    (row is None or _differs(channel, row[0])):
                fields.append('    call ' + w.call('SetSoundChannel', name, channel))
            fields.append('    call ' + w.call('SetSoundVolume', name, sound['volume']))
            pitch = 1.0 if _unset(sound['pitch']) else sound['pitch']
            if (row is not None or not _unset(sound['pitch'])) and (row is None or _differs(pitch, row[1])):
                fields.append('    call ' + w.call('SetSoundPitch', name, _real(pitch)))
            if flags & 2:
                low, high = (d if _unset(sound[k]) else sound[k]
                             for k, d in (('min_distance', 0.0), ('max_distance', 10000.0)))
                distances = (labelled or not _unset(sound['min_distance'])) and \
                    (row is None or _differs(low, row[2]) or _differs(high, row[3]))
                if distances:
                    fields.append('    call ' + w.call('SetSoundDistances', name, _real(low), _real(high)))
                cutoff = 3000.0 if _unset(sound['distance_cutoff']) else sound['distance_cutoff']
                if (labelled or not _unset(sound['distance_cutoff'])) and \
                        (row is None or _differs(cutoff, row[4])):
                    fields.append('    call ' + w.call('SetSoundDistanceCutoff', name, _real(cutoff)))
                # With a label, the cone goes out with unset distances.
                if not _unset(sound['cone_angle_inside']) or \
                        (labelled and distances and _unset(sound['min_distance'])):
                    inside, outside = (0.0 if _unset(sound[k]) else sound[k]
                                       for k in ('cone_angle_inside', 'cone_angle_outside'))
                    volume = 0 if _unset(sound['cone_outside_volume']) else sound['cone_outside_volume']
                    fields.append('    call ' + w.call('SetSoundConeAngles', name,
                                                       _real(inside), _real(outside), volume))
                if not _unset(sound['cone_orientation'][0]):
                    fields.append('    call ' + w.call('SetSoundConeOrientation', name,
                                                       *(_real(v) for v in sound['cone_orientation'])))
            if sound.get('animation_label'):
                dialogue.append('    call ' + w.call('SetSoundFacialAnimationLabel', name,
                                                   '"' + sound['animation_label'] + '"'))
                dialogue.append('    call ' + w.call('SetSoundFacialAnimationGroupLabel', name,
                                                   '"' + sound['animation_group'] + '"'))
                dialogue.append('    call ' + w.call('SetSoundFacialAnimationSetFilepath', name,
                                                   '"' + sound['animation_set_path'] + '"'))
            if sound.get('dialogue_speaker_name_key', -1) != -1:
                dialogue.append('    call ' + w.call('SetDialogueSpeakerNameKey', name,
                                                   f'"TRIGSTR_{sound["dialogue_speaker_name_key"]}"'))
            if sound.get('dialogue_text_key', -1) != -1:
                dialogue.append('    call ' + w.call('SetDialogueTextKey', name,
                                                   f'"TRIGSTR_{sound["dialogue_text_key"]}"'))
            # A dialogue sound has its facial animation and text first.
            body += dialogue + fields if dialogue else fields
        return [('InitSounds', w.function('InitSounds', body))]

    # -- item tables, upgrades, tech tree ----------------------------------

    def item_table_functions(self):
        out = []
        for table in self.info.get('random_item_tables') or ():
            name = f"ItemTable{table['id']:06d}_DropItems"
            sets = [s['items'] for s in table['sets']]
            out.append((name, _drop_function(self.w, name, sets)))
        return out

    def _player_ids(self, mask):
        return [p['id'] for p in self.players if mask & (1 << p['id'])]

    def upgrade_functions(self):
        upgrades = self.info.get('upgrades') or []
        if not upgrades:
            return []
        w = self.w
        out, calls = [], []
        for player in self.players:
            pid = player['id']
            # One line per upgrade: researched to its highest researched
            # level, or allowed up to its lowest unavailable one.
            researched, allowed = {}, {}
            for entry in upgrades:
                if not entry['player_flag'] & (1 << pid):
                    continue
                if entry['availability'] == 2:
                    researched[entry['id']] = max(researched.get(entry['id'], 0), entry['level'] + 1)
                elif entry['availability'] == 0:
                    allowed[entry['id']] = min(allowed.get(entry['id'], entry['level']), entry['level'])
                researched.setdefault(entry['id'], None)
            body = []
            for upgrade_id, level in researched.items():
                if level:
                    body.append('    call ' + w.call('SetPlayerTechResearched', f'Player({pid})',
                                                       _code(upgrade_id), level))
                if upgrade_id in allowed:
                    body.append('    call ' + w.call('SetPlayerTechMaxAllowed', f'Player({pid})',
                                                       _code(upgrade_id), allowed[upgrade_id]))
            if body:
                name = f'InitUpgrades_Player{pid}'
                calls.append(name)
                out.append((name, w.function(name, body)))
        if out:
            out.append(('InitUpgrades', w.function('InitUpgrades', ['    call ' + w.call(c) for c in calls])))
        return out

    def techtree_functions(self):
        techs = self.info.get('techtree') or []
        if not techs:
            return []
        w = self.w
        out, calls = [], []
        for player in self.players:
            pid = player['id']
            body = []
            for entry in techs:
                if not entry['player_flag'] & (1 << pid):
                    continue
                if entry['id'][0] == 'A':
                    body.append('    call ' + w.call('SetPlayerAbilityAvailable', f'Player({pid})',
                                                       _code(entry['id']), 'false'))
                else:
                    body.append('    call ' + w.call('SetPlayerTechMaxAllowed', f'Player({pid})',
                                                       _code(entry['id']), 0))
            if body:
                name = f'InitTechTree_Player{pid}'
                calls.append(name)
                out.append((name, w.function(name, body)))
        if out:
            out.append(('InitTechTree', w.function('InitTechTree', ['    call ' + w.call(c) for c in calls])))
        return out

    # -- players ------------------------------------------------------------

    def player_slots(self):
        w = self.w
        body = []
        for index, player in enumerate(self.players):
            pid = player['id']
            body += ['', f'    // Player {pid}',
                     '    call ' + w.call('SetPlayerStartLocation', f'Player({pid})', index)]
            if player.get('fixed_start_position', 0) & 1:
                body.append('    call ' + w.call('ForcePlayerStartLocation', f'Player({pid})', index))
            body.append('    call ' + w.call('SetPlayerColor', f'Player({pid})', f'ConvertPlayerColor({pid})'))
            body.append('    call ' + w.call('SetPlayerRacePreference', f'Player({pid})',
                                               _RACES.get(player['race'], 'RACE_PREF_RANDOM')))
            if player.get('hud_skin') is not None:
                body.append('    call ' + w.call('SetPlayerRaceSkin', f'Player({pid})',
                                                   _RACE_SKINS.get(player['hud_skin'], 'RACE_PREF_RANDOM')))
            body.append('    call ' + w.call('SetPlayerRaceSelectable', f'Player({pid})',
                                               'true' if player['race'] == 0 or not self.flag(5) else 'false'))
            body.append('    call ' + w.call('SetPlayerController', f'Player({pid})',
                                               _CONTROLS.get(player['type'], 'MAP_CONTROL_USER')))
        body.append('')
        return w.function('InitCustomPlayerSlots', body)

    def teams(self):
        w = self.w
        body = []
        ids = {p['id'] for p in self.players}
        for index, force in enumerate(self.info.get('forces') or []):
            members = [i for i in sorted(ids) if force['player_mask'] & (1 << i)]
            body.append(f"    // Force: {force['name']}")
            for pid in members:
                body.append('    call ' + w.call('SetPlayerTeam', f'Player({pid})', index))
                if force['flags'] & 2:
                    body.append('    call ' + w.call('SetPlayerState', f'Player({pid})',
                                                       'PLAYER_STATE_ALLIED_VICTORY', 1))
            for bit, title, func in ((0, 'Allied', 'SetPlayerAllianceStateAllyBJ'),
                                     (3, 'Shared Vision', 'SetPlayerAllianceStateVisionBJ'),
                                     (4, 'Shared Units', 'SetPlayerAllianceStateControlBJ'),
                                     (5, 'Advanced Unit Control', 'SetPlayerAllianceStateFullControlBJ')):
                if force['flags'] & (1 << bit) and len(members) > 1:
                    body += ['', f'    //   {title}']
                    for a in members:
                        for b in members:
                            if a != b:
                                body.append('    call ' + w.call(func, f'Player({a})', f'Player({b})', 'true'))
            body.append('')
        return w.function('InitCustomTeams', body)

    def has_priorities(self):
        return any(p.get('ally_low_flag') or p.get('ally_high_flag') for p in self.players)

    def ally_priorities(self):
        """Each player's priorities for the start locations of its allies and
        of its enemies. For another player, the low bit makes a low priority,
        else the high bit a high one; the count also counts the player's own
        bit, though no entry is written for it (as the editor does)."""
        w = self.w
        body = []
        index_of = {p['id']: i for i, p in enumerate(self.players)}
        for index, player in enumerate(self.players):
            for kind, count_name, prio_name in (('ally', 'SetStartLocPrioCount', 'SetStartLocPrio'),
                                                ('enemy', 'SetEnemyStartLocPrioCount',
                                                 'SetEnemyStartLocPrio')):
                low = player.get(f'{kind}_low_flag', 0) & 0xFFFFFFFF
                high = player.get(f'{kind}_high_flag', 0) & 0xFFFFFFFF
                count, entries = 0, []
                for other in self.players:
                    bit = 1 << other['id']
                    if not (low | high) & bit:
                        continue
                    count += 1
                    if other['id'] != player['id']:
                        entries.append((index_of[other['id']],
                                        'MAP_LOC_PRIO_LOW' if low & bit else 'MAP_LOC_PRIO_HIGH'))
                if not count:
                    continue
                if kind == 'ally':
                    body.append('')
                body.append('    call ' + w.call(count_name, index, count))
                for slot, (other, prio) in enumerate(entries):
                    body.append('    call ' + w.call(prio_name, index, slot, other, prio))
        return w.function('InitAllyPriorities', body)

    def config(self):
        w = self.w
        info = self.info
        custom_forces = self.flag(6)
        body = ['    call ' + w.call('SetMapName', '"' + info['map_name'] + '"'),
                '    call ' + w.call('SetMapDescription', '"' + info['map_description'] + '"'),
                '    call ' + w.call('SetPlayers', len(self.players)),
                '    call ' + w.call('SetTeams', len(self.players)),
                '    call ' + w.call('SetGamePlacement', 'MAP_PLACEMENT_TEAMS_TOGETHER'
                                     if custom_forces or len(self.players) > 1
                                     else 'MAP_PLACEMENT_USE_MAP_SETTINGS'),
                '']
        for index, player in enumerate(self.players):
            body.append('    call ' + w.call('DefineStartLocation', index, _real(player['start_x']),
                                               _real(player['start_y'])))
        body += ['', '    // Player setup', '    call ' + w.call('InitCustomPlayerSlots')]
        if custom_forces:
            body.append('    call ' + w.call('InitCustomTeams'))
        else:
            for player in self.players:
                body.append('    call ' + w.call('SetPlayerSlotAvailable', f"Player({player['id']})",
                                                   'MAP_CONTROL_USER'))
            body.append('    call ' + w.call('InitGenericPlayerSlots'))
        # Called when a player has priorities (all but 10 of the 313 corpus
        # scripts; those 10 have the same data as 11 that do not call it).
        if self.has_priorities():
            body.append('    call ' + w.call('InitAllyPriorities'))
        return w.function('config', body)

    def main(self, parts):
        w = self.w
        info = self.info
        b = info['camera_bounds']
        m = ('CAMERA_MARGIN_LEFT', 'CAMERA_MARGIN_BOTTOM', 'CAMERA_MARGIN_RIGHT', 'CAMERA_MARGIN_TOP')
        bounds = (f'{_real(b[0] - 512)} + GetCameraMargin({m[0]})', f'{_real(b[1] - 256)} + GetCameraMargin({m[1]})',
                  f'{_real(b[2] + 512)} - GetCameraMargin({m[2]})', f'{_real(b[3] + 256)} - GetCameraMargin({m[3]})',
                  f'{_real(b[4] - 512)} + GetCameraMargin({m[0]})', f'{_real(b[5] + 256)} - GetCameraMargin({m[3]})',
                  f'{_real(b[6] + 512)} - GetCameraMargin({m[2]})', f'{_real(b[7] - 256)} + GetCameraMargin({m[1]})')
        env = info.get('environment') or {}
        tileset = (self.terrain or {}).get('main_tileset', 'L')
        light = (env.get('light') or '\0').strip('\0')
        dnc = _DNC.get(light or tileset, 'Lordaeron')
        body = []
        weather = (env.get('weather_id') or '').strip('\0')
        if weather:
            body.append('    local weathereffect we')
        body.append('    call ' + w.call('SetCameraBounds', *bounds))
        body.append('    call ' + w.call(
            'SetDayNightModels',
            f'"Environment\\\\DNC\\\\DNC{dnc}\\\\DNC{dnc}Terrain\\\\DNC{dnc}Terrain.mdl"',
            f'"Environment\\\\DNC\\\\DNC{dnc}\\\\DNC{dnc}Unit\\\\DNC{dnc}Unit.mdl"'))
        fog = info.get('fog') or {}
        if self.flag(13):
            bl, g, r = (c / 255 for c in fog['color'][:3])   # stored blue first
            body.append('    call ' + w.call('SetTerrainFogEx', fog['type'], _real(fog['start_z']),
                                               _real(fog['end_z']), _real(fog['density'], 3),
                                               _real(r, 3), _real(g, 3), _real(bl, 3)))
        if self.flag(16):
            c = env['water_color']
            body.append('    call ' + w.call('SetWaterBaseColor', c[2], c[1], c[0], c[3]))   # stored blue first
        if weather and self.terrain:
            t = self.terrain
            left, bottom = t['offset_x'], t['offset_y']
            right = left + (t['width'] - 1) * 128
            top = bottom + (t['height'] - 1) * 128
            rect = f'Rect({_real(left)},{_real(bottom)},{_real(right)},{_real(top)})'
            body.append('    set we = ' + w.call('AddWeatherEffect', rect, _code(weather)))
            body.append('    call ' + w.call('EnableWeatherEffect', 'we', 'true'))
        body.append('    call ' + w.call('NewSoundEnvironment', '"' + (env.get('sound') or 'Default') + '"'))
        ambient = _AMBIENT.get(tileset)
        if ambient:
            body.append('    call ' + w.call('SetAmbientDaySound', f'"{ambient}Day"'))
            body.append('    call ' + w.call('SetAmbientNightSound', f'"{ambient}Night"'))
        body.append('    call ' + w.call('SetMapMusic', '"Music"', 'true', 0))
        for name in parts:
            body.append('    call ' + w.call(name))
        body.append('')
        return w.function('main', body)

    # -- the whole script ------------------------------------------------

    def generate(self):
        """{name: text} of every generated function, in script order."""
        out = []
        out += self.item_table_functions()
        out += self.unit_functions()
        items = self.item_function()
        out += items
        out += self.region_function()
        out += self.camera_function()
        sounds = self.sound_function()
        out += sounds
        upgrades = self.upgrade_functions()
        techs = self.techtree_functions()
        out += upgrades + techs
        out.append(('InitCustomPlayerSlots', self.player_slots()))
        out.append(('InitCustomTeams', self.teams()))
        if self.has_priorities():
            out.append(('InitAllyPriorities', self.ally_priorities()))
        parts = []
        if sounds:
            parts.append('InitSounds')
        if self.regions:
            parts.append('CreateRegions')
        if self.cameras:
            parts.append('CreateCameras')
        if upgrades:
            parts.append('InitUpgrades')
        if techs:
            parts.append('InitTechTree')
        if self.destructables:
            parts.append('CreateAllDestructables')
        if items:
            parts.append('CreateAllItems')
        if any(name == 'CreateAllUnits' for name, _ in out):
            parts.append('CreateAllUnits')
        parts += ['InitBlizzard', 'InitGlobals', 'InitCustomTriggers']
        if self.initialization:
            parts.append('RunInitializationTriggers')
        out.append(('main', self.main(parts)))
        out.append(('config', self.config()))
        return dict(out)


def map_functions(files, spaced=None, named=(), durations=None, destructables=False,
                  initialization=False):
    """{name: JASS text} of each function the World Editor generates for a
    map, from its files ({name: bytes}); see the module docstring."""
    return _Generator(files, spaced, named, durations=durations, destructables=destructables,
                      initialization=initialization).generate()


def map_script(files, spaced=None, named=(), triggers=None, lua=False):
    """The whole war3map.j the World Editor would write for `files`. `triggers`
    is the trigger code, put where the editor puts it (it must define
    InitCustomTriggers); without it the map has no triggers. With `lua`, the
    script is translated to war3map.lua (scripts/jass_to_lua.py)."""
    if lua:
        from wc3files.scripts import ScriptFile
        from wc3files.scripts.jass_to_lua import jass_to_lua
        text = map_script(files, spaced, named, triggers)
        return jass_to_lua(ScriptFile().read(text.encode('utf-8')).get_data())
    # The trigger code says what main and the globals need: the triggers it
    # creates, and whether some run at map initialization.
    initialization = bool(triggers and re.search(
        r'^\s*function\s+RunInitializationTriggers\b', triggers, re.M))
    gen = _Generator(files, spaced, named, triggers, initialization=initialization)
    functions = gen.generate()
    if triggers:
        for name in dict.fromkeys(re.findall(r'\bset\s+(gg_trg_\w+)\s*=\s*CreateTrigger\b',
                                             triggers)):
            gen.globals.append(('trigger', name))
    w = gen.w
    info = gen.info
    # The header names the map and author as the strings table gives them.
    strings = {}
    wts = next((data for key, data in files.items() if key.lower() == 'war3map.wts'), None)
    if wts:
        from wc3files.table.wts_file import WtsFile
        table = WtsFile()
        table.read(wts)
        strings = table

    def text(value):
        found = strings.get(value) if strings and value.upper().startswith('TRIGSTR_') else None
        return value if found is None else found
    lines = ['//' + '=' * 75, '// ', f"// {text(info['map_name'])}", '// ',
             '//   Warcraft III map script', '//   Generated by the Warcraft III World Editor',
             f"//   Map Author: {text(info['author_name'])}", '// ', '//' + '=' * 75, '']
    lines += ['//' + '*' * 75, '//*', '//*  Global Variables', '//*', '//' + '*' * 75, '',
              'globals', '    // Generated']
    for kind, name in gen.globals:
        lines.append(f'    {kind:<24}{name:<26} = null')
    lines += ['endglobals', '', 'function InitGlobals takes nothing returns nothing', 'endfunction', '']
    order = [n for n in functions if n not in ('InitCustomPlayerSlots', 'InitCustomTeams',
                                                'InitAllyPriorities', 'main', 'config')]
    for name in order:
        lines += ['//' + '=' * 75, functions[name], '']
    if triggers:
        lines.append(triggers)
    else:
        lines += ['function InitCustomTriggers takes nothing returns nothing', 'endfunction', '']
    for name in ('InitCustomPlayerSlots', 'InitCustomTeams', 'InitAllyPriorities', 'main', 'config'):
        if name in functions:
            lines += [functions[name], '']
    del w
    return '\r\n'.join(lines).replace('\n', '\r\n').replace('\r\r\n', '\r\n')
