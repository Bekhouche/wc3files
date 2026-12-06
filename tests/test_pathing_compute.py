"""war3map.wpm computed from war3map.w3e (#489)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from wc3files.cli.main import main
from wc3files.w3e import TerrainFile
from wc3files.wpm.compute import compute_pathing


def _terrain(tiles=8, corner=None):
    """A flat terrain of `tiles` x `tiles` on Ldrt, with `corner(x, y, tile)`
    to change a corner's fields."""
    width = height = tiles + 1
    out = []
    for y in range(height):
        for x in range(width):
            tile = {'ground_height': 8192, 'water_level': 0, 'is_map_edge': False,
                    'ground_texture': 0, 'is_ramp': False, 'is_blight': False, 'is_water': False,
                    'is_boundary': False, 'ground_variation': 0, 'cliff_variation': 0,
                    'layer_height': 2, 'cliff_texture': 0}
            if corner:
                corner(x, y, tile)
            out.append(tile)
    return {'version': 11, 'main_tileset': 'L', 'custom_tileset': False,
            'ground_tilesets': ['Ldrt', 'Lrok'], 'cliff_tilesets': ['CLdi'], 'width': width,
            'height': height, 'offset_x': 0.0, 'offset_y': 0.0, 'tiles': out}


def _cell(pathing, x, y):
    data = pathing.get_data()
    return data['cells'][y * data['width'] + x]


class TestComputePathing(unittest.TestCase):
    def test_flat_ground(self):
        pathing = compute_pathing(_terrain())
        data = pathing.get_data()
        self.assertEqual((data['width'], data['height']), (32, 32))
        self.assertEqual(set(data['cells']), {0x40})

    def test_boundary_takes_the_bottom_left_corner(self):
        def corner(x, y, tile):
            tile['is_map_edge'] = x == 0
            tile['is_boundary'] = (x, y) == (5, 5)
            tile['is_blight'] = (x, y) == (5, 5)
        pathing = compute_pathing(_terrain(corner=corner))
        self.assertEqual(_cell(pathing, 0, 10), 0xCE)
        self.assertEqual(_cell(pathing, 3, 10), 0xCE)
        self.assertEqual(_cell(pathing, 4, 10), 0x40)
        # The tile to the right of a boundary corner's tile is not boundary.
        self.assertEqual(_cell(pathing, 20, 20), 0xEE)
        self.assertEqual(_cell(pathing, 23, 23), 0xEE)
        self.assertEqual(_cell(pathing, 17, 20), 0x40)

    def test_cliff_and_ramp(self):
        def corner(x, y, tile):
            tile['layer_height'] = 3 if x >= 4 else 2
            tile['is_ramp'] = y >= 6 and x in (3, 4)
        pathing = compute_pathing(_terrain(corner=corner))
        # Tile 3 has corners on levels 2 and 3: a cliff in all 16 cells.
        self.assertEqual({_cell(pathing, x, y) for x in range(12, 16) for y in range(4)}, {0xCA})
        self.assertEqual(_cell(pathing, 11, 0), 0x40)
        self.assertEqual(_cell(pathing, 16, 0), 0x40)
        # The same step with two ramp corners is still a cliff; with all four
        # it is a ramp.
        self.assertEqual(_cell(pathing, 12, 20), 0xCA)
        self.assertEqual(_cell(pathing, 12, 24), 0x40)

    def test_water_depth(self):
        def corner(x, y, tile):
            tile['is_water'] = x >= 2
            # Raw depth: water_level - ground_height at cliff level 2.
            tile['water_level'] = 8192 + {2: 383, 3: 384, 4: 566, 5: 567}.get(x, 1000)
        pathing = compute_pathing(_terrain(corner=corner))
        # A cell takes its nearest corner: corner x covers cells 4x - 2 to 4x + 1.
        self.assertEqual(_cell(pathing, 8, 0), 0x40)
        self.assertEqual(_cell(pathing, 12, 0), 0x08)
        self.assertEqual(_cell(pathing, 11, 0), 0x08)
        self.assertEqual(_cell(pathing, 16, 0), 0x08)
        self.assertEqual(_cell(pathing, 20, 0), 0x0A)

    def test_texture_and_blight(self):
        def corner(x, y, tile):
            tile['ground_texture'] = 1 if x == 2 else 0
            tile['is_blight'] = x == 4
        pathing = compute_pathing(_terrain(corner=corner))
        self.assertEqual(_cell(pathing, 8, 0), 0x48)
        self.assertEqual(_cell(pathing, 9, 0), 0x48)
        self.assertEqual(_cell(pathing, 10, 0), 0x40)
        self.assertEqual(_cell(pathing, 16, 0), 0x60)

    def test_file_round_trips(self):
        pathing = compute_pathing(_terrain())
        data = pathing.to_bytes()
        self.assertEqual(data[:4], b'MP3W')
        self.assertEqual(len(data), 16 + 32 * 32)


class TestPathingComputeCli(unittest.TestCase):
    def test_writes_the_map(self):
        from wc3files.w3x.modes import _write_map
        from wc3files.w3x.w3x_file import read_map
        terrain = TerrainFile().import_data(_terrain(corner=lambda x, y, t: t.update(is_map_edge=x == 0)))
        with tempfile.TemporaryDirectory() as tmp:
            source = os.path.join(tmp, 'in.w3x')
            _write_map({'war3map.w3e': terrain.to_bytes(), 'war3map.j': b'//'}, source)
            out = os.path.join(tmp, 'out.w3x')
            self.assertEqual(main(['pathing-compute', source, out]), 0)
            wpm = read_map(out).files['war3map.wpm']
            self.assertEqual(len(wpm), 16 + 32 * 32)
            self.assertEqual(wpm[16], 0xCE)
            self.assertEqual(wpm[16 + 4], 0x40)


if __name__ == '__main__':
    unittest.main()
