"""
war3map.wpm computed from the terrain (#489), as the World Editor computes it
when it saves a map, without the pathing textures of doodads and buildings.

The rules were read from the pathing maps the editor saved into the
benchmark corpus, on cells at least five tiles from any doodad or unit:

- a tile whose bottom-left corner is a boundary (the boundary brush, or
  outside the camera bounds) is 0xCE in all its cells: no walking, flying
  or building, and none of the water bits; 0xEE when that corner is
  blighted;
- a tile whose corners are not all on one cliff level is a cliff, 0xCA,
  unless all four corners are ramp corners. A cell of a cliff whose
  nearest corner has water at least DEEP above the tile's lowest level is
  deep water instead;
- any other cell takes its nearest corner: water at least DEEP raw units
  deep is 0x0A, water at least SHALLOW deep is 0x08, and anything else is
  ground, 0x40. Ground whose texture is unbuildable in
  `TerrainArt\\Terrain.slk` adds 0x08, and blight 0x20. The table's
  walkable column is not used: the editor leaves the abyss walkable.

On the 264 distinct terrains of the corpus, 99.5% of those cells match, and
all of them on the median map. The misses are mostly maps that bring their
own terrain table, and cliffs under water.

The raw depth of a corner is `water_level - ground_height - (cliff level
- 2) * 512`, in the units war3map.w3e stores: four to a game unit, with the
water surface 89.6 game units above its stored level.
"""
from .pathing_file import PathingFile

BOUNDARY = 0xCE
CLIFF = 0xCA
GROUND = 0x40
NO_BUILD = 0x08
BLIGHT = 0x20
SHALLOW_WATER = 0x08
DEEP_WATER = 0x0A

# The cuts in raw depth that fit the corpus best: 567 and over is deep, and
# no cell under 384 is shallow water on a flat tile.
DEEP = 567
SHALLOW = 384

# Terrain.slk of the game (1.36): the tiles with buildable=0.
UNBUILDABLE = frozenset((
    'Arck Avin Bdrr Bflr Crck Cvin Dbrk Ddkr Dgrs Dlav Dlvc Drds Dsqd Frok Gbrk Gdkr '
    'Ggrs Glav Glvc Grds Gsqd Ibkb Ibsq Irbk Itbk Jblm Jbtl Jrtl Jsqd Jwmb Kdkt Klgb '
    'Ksqt Lrok Mcha Msco Nrck Nsnr Oaby Orok Pblm Pbtl Prtl Psqd Pwmb Qcbp Qcrp Qrck '
    'Qstp RC11 RC12 RCt0 RCt1 RCt2 RCt4 RCt6 RCt7 RCt8 Vcbp Vcrp Vrck Vstp Wrok Xblm '
    'Xbtl Xrtl Xsqd Xwmb Yblm Ybtl Yrtl Ysqd Ywmb Zbkl Zbks Ztil cDc1 cGc1 cIc2 cJc1 '
    'cKc2 cOc1 cXc1 cYc1 cZc1 eC11 eC12 eCt0 eCt1 eCt2 eCt4 eCt6 eCt7 eCt8 uCc2 uCc4 '
    'uCc5 uCc6 uCc7 uCc8 uCc9').split())


def raw_depth(corner):
    """The water depth at a tile corner in war3map.w3e's units."""
    return corner['water_level'] - corner['ground_height'] - (corner['layer_height'] - 2) * 512


def corner_flags(corner, ground_tilesets):
    """The pathing byte of the cells nearest a corner, on a tile that is
    neither boundary nor cliff."""
    if corner['is_water']:
        depth = raw_depth(corner)
        if depth >= DEEP:
            return DEEP_WATER
        if depth >= SHALLOW:
            return SHALLOW_WATER
    flags = GROUND
    index = corner['ground_texture']
    code = ground_tilesets[index] if index < len(ground_tilesets) else None
    if code in UNBUILDABLE:
        flags |= NO_BUILD
    if corner['is_blight']:
        flags |= BLIGHT
    return flags


def compute_pathing(terrain):
    """A PathingFile for `terrain` (the dict TerrainFile.get_data() gives):
    4 x 4 cells a tile, row-major from the bottom-left."""
    corners = terrain['width']
    rows = terrain['height']
    tiles = terrain['tiles']
    grounds = terrain.get('ground_tilesets', [])
    width, height = (corners - 1) * 4, (rows - 1) * 4
    flags = [corner_flags(t, grounds) for t in tiles]
    cells = bytearray(width * height)
    for tile_y in range(rows - 1):
        for tile_x in range(corners - 1):
            base = tile_y * corners + tile_x
            ks = (base, base + 1, base + corners, base + corners + 1)
            quad = [tiles[k] for k in ks]
            first = quad[0]
            if first['is_boundary'] or first['is_map_edge']:
                block = (BOUNDARY | (BLIGHT if first['is_blight'] else 0),) * 4
            elif (len({t['layer_height'] for t in quad}) > 1
                  and not all(t['is_ramp'] for t in quad)):
                low = min(t['layer_height'] for t in quad)
                block = tuple(DEEP_WATER if t['is_water']
                              and raw_depth(t) + (t['layer_height'] - low) * 512 >= DEEP
                              else CLIFF for t in quad)
            else:
                block = tuple(flags[k] for k in ks)
            for sub_y in range(4):
                row = (tile_y * 4 + sub_y) * width + tile_x * 4
                top = 2 if sub_y >= 2 else 0
                cells[row:row + 4] = bytes((block[top], block[top], block[top + 1], block[top + 1]))
    pathing = PathingFile()
    pathing.import_data({'version': 0, 'width': width, 'height': height, 'cells': bytes(cells)})
    return pathing
