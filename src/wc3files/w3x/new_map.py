"""
A new map from a few settings (#491), with every file the World Editor
writes for a new melee map, so it loads in the game and opens in the editor.

The layout follows what the editor writes, measured on the benchmark
corpus:

- the map is `width` x `height` tiles; the playable area leaves margins of
  6 tiles left and right, 4 at the bottom and 8 at the top (the camera bounds
  complements), and those corners carry the map edge flag. The terrain is
  centred on 0, 0, and the camera bounds lie 512 units inside the playable
  area on x and 256 on y (all 749 corpus maps);
- a tileset's ground tiles are its rows of `TerrainArt\\Terrain.slk` and its
  cliffs its rows of `CliffTypes.slk`, in table order: the list every
  unchanged corpus map of the tileset has;
- war3map.w3i is version 31 (the 1.32 editor) with the values most such
  corpus maps have; the triggers are the editor's Melee Initialization;
- the pathing comes from wpm.compute, the minimap from w3e.minimap with the
  bundled colours, and the script from map_script.
"""
import math
import random

TILESETS = {
    # tileset: (ground tiles, cliff types), from the game's Terrain.slk and
    # CliffTypes.slk (Reforged 2.0), the tilesets with every tile in the game.
    'A': ('Adrt Adrd Agrs Arck Agrd Avin Adrg Alvd', 'CAgr CAdi'),
    'B': ('Bdrt Bdrh Bdrr Bdrg Bdsr Bdsd Bflr Bgrr', 'CBde CBgr'),
    'C': ('Cdrt Cdrd Cpos Crck Cvin Cgrs Clvg', 'CCgr CCdi'),
    'D': ('Ddrt Dbrk Drds Dlvc Dlav Ddkr Dgrs Dsqd', 'CDdi CDsq'),
    'F': ('Fdrt Fdro Fdrg Frok Fgrs Fgrd', 'CFdi CFgr'),
    'G': ('Gdrt Gbrk Grds Glvc Glav Gdkr Ggrs Gsqd', 'CGdi CGsq'),
    'I': ('Idrt Idtr Idki Ibkb Irbk Itbk Iice Ibsq Isnw', 'CIsn CIrb'),
    'J': ('Jdrt Jdtr Jblm Jbtl Jsqd Jrtl Jgsb Jhdg Jwmb', 'CJdi CJsq'),
    'K': ('Kdrt Kfsl Kdtr Kfst Ksmb Klgb Ksqt Kdkt', 'CKdi CKdt'),
    'L': ('Ldrt Ldro Ldrg Lrok Lgrs Lgrd', 'CLdi CLgr'),
    'N': ('Ndrt Ndrd Nrck Ngrs Nice Nsnw Nsnr', 'CNdi CNsn'),
    'O': ('Odrt Odtr Osmb Ofst Olgb Orok Ofsl Oaby', 'COdi COrd'),
    'Q': ('Qdrt Qdrr Qcrp Qcbp Qstp Qgrs Qrck Qgrt', 'CQdi CQgr'),
    'V': ('Vdrt Vdrr Vcrp Vcbp Vstp Vgrs Vrck Vgrt', 'CVdi CVgr'),
    'W': ('Wdrt Wdro Wsng Wrok Wgrs Wsnw', 'CWgr CWsn'),
    'X': ('Xdrt Xdtr Xblm Xbtl Xsqd Xrtl Xgsb Xhdg Xwmb', 'CXdi CXsq'),
    'Y': ('Ydrt Ydtr Yblm Ybtl Ysqd Yrtl Ygsb Yhdg Ywmb', 'CYdi CYsq'),
    'Z': ('Zdrt Zdtr Zdrg Zbks Zsan Zbkl Ztil Zgrs Zvin', 'CZdi CZlb'),
}
RACES = {'selectable': 0, 'human': 1, 'orc': 2, 'undead': 3, 'nightelf': 4}
CONTROLLERS = {'user': 1, 'computer': 2}
# Left, right, bottom, top: the editor's default camera bounds complements.
MARGINS = (6, 6, 4, 8)
# The ground variations the corpus maps hold, about one in six each (#205).
VARIATIONS = (0, 4, 8, 12, 16, 17)
# The colours of players 0 to 23 on the minimap preview icons.
PLAYER_COLOURS = (
    (255, 3, 3), (0, 66, 255), (28, 230, 185), (84, 0, 129), (255, 252, 0), (254, 138, 14),
    (32, 192, 0), (229, 91, 176), (149, 150, 151), (126, 191, 241), (16, 98, 70), (78, 42, 4),
    (155, 0, 0), (0, 0, 195), (0, 234, 255), (190, 0, 254), (235, 205, 135), (248, 164, 139),
    (191, 255, 128), (220, 185, 235), (40, 40, 40), (235, 240, 255), (0, 120, 30),
    (164, 111, 51))
# No minimap in preview off, item classification, the shore waves, masked
# areas partially visible: the flags of a plain 1.32 editor map.
FLAGS = 0xDC10

MELEE_TRIGGER = """//***************************************************************************
//*
//*  Triggers
//*
//***************************************************************************

//===========================================================================
// Trigger: Melee Initialization
//
// Default melee game initialization for all players
//===========================================================================
function Trig_Melee_Initialization_Actions takes nothing returns nothing
    call MeleeStartingVisibility(  )
    call MeleeStartingHeroLimit(  )
    call MeleeGrantHeroItems(  )
    call MeleeStartingResources(  )
    call MeleeClearExcessUnits(  )
    call MeleeStartingUnits(  )
    call MeleeStartingAI(  )
    call MeleeInitVictoryDefeat(  )
endfunction

//===========================================================================
function InitTrig_Melee_Initialization takes nothing returns nothing
    set gg_trg_Melee_Initialization = CreateTrigger(  )
    call TriggerAddAction( gg_trg_Melee_Initialization, function Trig_Melee_Initialization_Actions )
endfunction

//===========================================================================
function InitCustomTriggers takes nothing returns nothing
    call InitTrig_Melee_Initialization(  )
endfunction

//===========================================================================
function RunInitializationTriggers takes nothing returns nothing
    call ConditionalTriggerExecute( gg_trg_Melee_Initialization )
endfunction
"""
MELEE_ACTIONS = ('MeleeStartingVisibility', 'MeleeStartingHeroLimit', 'MeleeGrantHeroItems',
                 'MeleeStartingResources', 'MeleeClearExcessUnits', 'MeleeStartingUnits',
                 'MeleeStartingAI', 'MeleeInitVictoryDefeat')
GLOBAL_COMMENT = (
    'Enter map-specific custom script code below.  This text will be included in the map '
    'script after variables are declared and before any trigger code except Custom Script '
    'Item. Custom Script Item will merge into map script after globals variables declaration '
    'with the list order in trigger view.')


def _player(entry, index):
    """A player of the settings: a dict, or a race name."""
    if isinstance(entry, str):
        entry = {'race': entry}
    entry = dict(entry or {})
    race = str(entry.get('race', 'selectable')).lower().replace(' ', '').replace('_', '')
    controller = str(entry.get('controller', 'user')).lower()
    if race not in RACES:
        raise ValueError(f'player {index + 1}: race {race!r} is not one of {", ".join(RACES)}')
    if controller not in CONTROLLERS:
        raise ValueError(f'player {index + 1}: controller {controller!r} is not one of '
                         f'{", ".join(CONTROLLERS)}')
    return {'race': RACES[race], 'type': CONTROLLERS[controller], 'start': entry.get('start'),
            'name': entry.get('name') or f'Player {index + 1}'}


def _starts(count, area):
    """Start locations spread on an ellipse inside the playable area
    (x0, y0, x1, y1), on the 64-unit grid, the first at the bottom left."""
    x0, y0, x1, y1 = area
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    rx, ry = (x1 - x0) * 0.35, (y1 - y0) * 0.35
    out = []
    for i in range(count):
        angle = math.radians(225) - 2 * math.pi * i / count
        out.append((round((cx + rx * math.cos(angle)) / 64) * 64,
                    round((cy + ry * math.sin(angle)) / 64) * 64))
    return out


def new_map(width=64, height=64, tileset='L', ground=None, ground_height=0.0, players=2,
            name='Just another Warcraft III map', author='Unknown',
            description='Nondescript', seed=0):
    """{member name: bytes} of a new melee map.

    `width` and `height` are the whole map in tiles, multiples of 32 from 64
    to 480 as in the editor; `tileset` is a tileset letter of TILESETS and
    `ground` one of its tiles (its first by default); `ground_height` is the
    height of the ground in game units. `players` is a count or a list, each
    a race name or a dict of `race` (selectable, human, orc, undead,
    nightelf), `controller` (user or computer), `start` (x, y) and `name`.
    `seed` draws the ground variations."""
    from wc3files.doo import MapDoodadsFile, MapUnitsFile
    from wc3files.mmp import PreviewIconsFile
    from wc3files.mmp.preview_icon import PreviewIcon
    from wc3files.table.wts_file import WtsFile
    from wc3files.w3c import CameraFile
    from wc3files.w3e import TerrainFile
    from wc3files.w3e.minimap import bundled_colours, layout, minimap_blp, render_minimap
    from wc3files.w3i import W3iFile
    from wc3files.w3r import RegionFile
    from wc3files.wpm.compute import compute_pathing
    from wc3files.wtg import MapCustomTextTriggersFile, MapTriggersFile
    from .map_script import map_script

    for label, size in (('width', width), ('height', height)):
        if not (isinstance(size, int) and 64 <= size <= 480 and size % 32 == 0):
            raise ValueError(f'{label} {size!r}: the editor makes maps of 64 to 480 tiles, '
                             f'in steps of 32')
    if tileset not in TILESETS:
        raise ValueError(f'tileset {tileset!r} is not one of {" ".join(TILESETS)}')
    grounds, cliffs = (codes.split() for codes in TILESETS[tileset])
    ground = ground or grounds[0]
    if ground not in grounds:
        raise ValueError(f'ground {ground!r} is not a tile of tileset {tileset}: '
                         f'{" ".join(grounds)}')
    if isinstance(players, int):
        players = [{}] * players
    players = [_player(p, i) for i, p in enumerate(players)]
    if not 1 <= len(players) <= 24:
        raise ValueError(f'{len(players)} players: a map has 1 to 24')

    left, right, bottom, top = MARGINS
    ox, oy = -width * 64.0, -height * 64.0
    area = (ox + left * 128, oy + bottom * 128, ox + (width - right) * 128,
            oy + (height - top) * 128)
    for player, start in zip(players, _starts(len(players), area)):
        player['start'] = tuple(player['start'] or start)
        x, y = player['start']
        if not (area[0] <= x <= area[2] and area[1] <= y <= area[3]):
            raise ValueError(f'{player["name"]}: start {x, y} is outside the playable area '
                             f'{area}')

    raw_height = 8192 + round(ground_height * 4)
    if not 0 <= raw_height <= 0xFFFF:
        raise ValueError(f'ground_height {ground_height} is out of the terrain\'s range')
    draw = random.Random(seed)
    corners = []
    for y in range(height + 1):
        for x in range(width + 1):
            # The margins' corners, but not the last row and column.
            edge = ((x < left or x >= width - right or y < bottom or y >= height - top)
                    and x < width and y < height)
            corners.append({
                'ground_height': raw_height, 'water_level': 8192, 'is_map_edge': edge,
                'ground_texture': grounds.index(ground), 'is_ramp': False, 'is_blight': False,
                'is_water': False, 'is_boundary': False,
                'ground_variation': draw.choice(VARIATIONS), 'cliff_variation': 0,
                'layer_height': 2, 'cliff_texture': 15})
    terrain = {'version': 11, 'main_tileset': tileset, 'custom_tileset': False,
               'ground_tilesets': grounds, 'cliff_tilesets': cliffs, 'width': width + 1,
               'height': height + 1, 'offset_x': ox, 'offset_y': oy, 'tiles': corners}

    strings = {}

    def trigstr(text):
        number = len(strings) + 1
        strings[number] = text
        return f'TRIGSTR_{number:03d}'

    x0, y0, x1, y1 = area[0] + 512, area[1] + 256, area[2] - 512, area[3] - 256
    info = {
        'file_version': 31, 'map_version': 1, 'editor_version': 6115,
        'war3_version': [1, 36, 1, 20719],
        'map_name': trigstr(name), 'author_name': trigstr(author),
        'map_description': trigstr(description),
        'players_recommended': trigstr('Any'),
        'camera_bounds': [x0, y0, x1, y1, x0, y1, x1, y0],
        'camera_complements': list(MARGINS),
        'map_width': width - left - right, 'map_height': height - bottom - top,
        'flags': FLAGS, 'map_main_ground_type': tileset,
        'loading_screen': {'id': -1, 'path': '', 'text': '', 'title': '', 'subtitle': ''},
        'game_data_set': 0,
        'prologue': {'path': '', 'text': '', 'title': '', 'subtitle': ''},
        'fog': {'type': 0, 'start_z': 3000.0, 'end_z': 5000.0, 'density': 0.5,
                'color': [0, 0, 0, 255]},
        'environment': {'weather_id': '\0\0\0\0', 'sound': '', 'light': '\0',
                        'water_color': [255, 255, 255, 255]},
        'script_type': 'jass', 'supported_modes': 3, 'game_data_version': 1,
        'players': [{'id': i, 'type': p['type'], 'race': p['race'], 'fixed_start_position': 0,
                     'name': trigstr(p['name']), 'start_x': float(p['start'][0]),
                     'start_y': float(p['start'][1]), 'ally_low_flag': 0, 'ally_high_flag': 0,
                     'enemy_low_flag': 0, 'enemy_high_flag': 0}
                    for i, p in enumerate(players)],
        'forces': [{'flags': 0, 'player_mask': 0xFFFFFFFF, 'name': trigstr('Force 1')}],
        'upgrades': [], 'techtree': [], 'random_unit_tables': [], 'random_item_tables': [],
    }

    units = {'version': 8, 'subversion': 11, 'skins': True, 'units': [
        {'id': 'sloc', 'variation': 0,
         'position': (float(p['start'][0]), float(p['start'][1]), ground_height),
         'rotation': 4.71238899230957, 'scale': (1.0, 1.0, 1.0), 'skin': 'sloc',
         'has_skin': True, 'flags': 2, 'owner': i, 'unknown_1': 0, 'unknown_2': 0,
         'hp': -1, 'mp': -1, 'item_table_id': -1, 'item_sets': [], 'gold': 0,
         'target_acquisition': 0.0, 'hero_level': 0, 'hero_stats': (0, 0, 0),
         'inventory': [], 'abilities': [], 'random_mode': 0,
         'random_data': {'level': 1, 'item_class': 0}, 'color': -1, 'waygate': -1,
         'creation_number': i}
        for i, p in enumerate(players)]}
    doodads = {'version': 8, 'subversion': 11, 'skins': True, 'doodads': [],
               'special_version': 0, 'specials': []}

    files = {
        'war3map.w3i': W3iFile().import_data(info).to_bytes(),
        'war3map.w3e': TerrainFile().import_data(terrain).to_bytes(),
        'war3mapUnits.doo': MapUnitsFile().import_data(units).to_bytes(),
        'war3map.doo': MapDoodadsFile().import_data(doodads).to_bytes(),
        'war3map.w3c': CameraFile().import_data(
            {'version': 0, 'has_local_rotation': True, 'cameras': []}).to_bytes(),
        'war3map.w3r': RegionFile().import_data({}).to_bytes(),
    }
    files['war3map.wpm'] = compute_pathing(terrain).to_bytes()
    files['war3map.shd'] = bytes(width * 4 * height * 4)
    files['war3map.wts'] = WtsFile().import_data(strings).to_bytes()
    files['war3map.j'] = map_script(files, triggers=MELEE_TRIGGER).encode('utf-8')

    wtg = {'format_version': 7, 'subversion': -2147483644,
           'item_counts': {1: 1, 2: 0, 4: 1, 8: 1, 16: 0, 32: 0, 64: 0, 128: 0},
           'deleted_items': [], 'game_version': 2, 'variables': [], 'items': [
               {'id': 0, 'name': 'war3map.w3x', 'is_comment': False, 'is_expanded': False,
                'parent_id': -1, 'item_type': 1},
               {'id': 33554432, 'name': 'Initialization', 'is_comment': False,
                'is_expanded': True, 'parent_id': 0, 'item_type': 4},
               {'name': 'Melee Initialization',
                'description': 'Default melee game initialization for all players',
                'is_comment': False, 'id': 50331648, 'is_enabled': True,
                'is_custom_text': False, 'is_initially_on': True, 'run_on_map_init': False,
                'parent_id': 33554432, 'item_type': 8, 'functions': [
                    {'type': 0, 'branch': None, 'name': 'MapInitializationEvent',
                     'enabled': True, 'parameters': [], 'children': []}] + [
                    {'type': 2, 'branch': None, 'name': action, 'enabled': True,
                     'parameters': [], 'children': []} for action in MELEE_ACTIONS]}]}
    files['war3map.wtg'] = MapTriggersFile().import_data(wtg).to_bytes()
    files['war3map.wct'] = MapCustomTextTriggersFile().import_data(
        {'format_version': 1, 'subversion': -2147483644, 'global_comment': GLOBAL_COMMENT,
         'global_code': '', 'triggers': ['']}).to_bytes()

    tiles, water = bundled_colours(terrain)
    rgba = render_minimap(terrain, info, (), tiles, water)
    files['war3mapMap.blp'] = minimap_blp(rgba)
    _, _, _, _, scale, mx, my = layout(terrain, info)
    icons = PreviewIconsFile()
    for i, p in enumerate(players):
        tx = (p['start'][0] - ox) / 128 - left
        ty = (p['start'][1] - oy) / 128 - bottom
        icons.add_icon(i, PreviewIcon(2, int(mx + tx * scale),
                                      int(my + (height - bottom - top - ty) * scale),
                                      PLAYER_COLOURS[i] + (255,)))
    files['war3map.mmp'] = icons.to_bytes()
    return files


def write_new_map(path, **settings):
    """Write new_map(**settings) to `path`, a .w3x; returns the files."""
    from .modes import _write_map
    files = new_map(**settings)
    _write_map(files, path)
    return files
