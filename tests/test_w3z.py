import io
import json
import os
import struct
import sys
import tempfile
import unittest
import zlib
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from wc3files.cli.main import main
from wc3files.utils.misc import blizcomp
from wc3files.w3z import SaveGameFile
from wc3files.w3z.save_file import MAGIC

BLOCK = 4096


def payload(caches=(b'Campaigns.w3v',)):
    """A made-up payload with the start the real saves have, and an object
    image after it."""
    settings = bytes(13) + b'Maps/Download/Test.w3x\x00Host#1234\x00\x00'
    start = (b'C:/Users/me/Documents/Warcraft III/Maps/Download/Test.w3x\x00' + b'\x00'
             + b'\x00' + struct.pack('<i', -1) + b'Saved Game\x00' + b'\x00'
             + blizcomp(settings) + struct.pack('<I', 24))     # blizcomp ends with the 0
    image = b''.join(b'\x00\x00' + name + b'\x00espi' for name in caches)
    return start + image + b'oofh' * 3000


def save(data, extra=0x12345678):
    """A made-up .w3z of `data`: blocks of BLOCK bytes, the last padded, each
    flushed but not finished, as the game stores them."""
    padded = data + bytes(-len(data) % BLOCK)
    blocks = b''
    for at in range(0, len(padded), BLOCK):
        packer = zlib.compressobj()
        stored = packer.compress(padded[at:at + BLOCK]) + packer.flush(zlib.Z_SYNC_FLUSH)
        blocks += struct.pack('<III', len(stored), BLOCK, extra) + stored
    count = len(padded) // BLOCK
    head_size = len(MAGIC) + struct.calcsize('<5I4sIHHII')
    size = head_size + len(blocks)
    head = MAGIC + struct.pack('<5I4sIHHII', head_size, size, 1, len(data), count,
                               b'PX3W', 10200, 7000, 0, 213150, 0xDEADBEEF)
    return head + blocks


class TestSaveGame(unittest.TestCase):
    def test_read_and_write_back(self):
        data = payload()
        raw = save(data)
        game = SaveGameFile().read(raw)
        self.assertEqual(game.payload, data)
        self.assertEqual((game.header['version'], game.header['build'], game.header['blocks']),
                         (10200, 7000, len(game.blocks)))
        self.assertEqual(game.to_bytes(), raw)
        self.assertEqual(game.start['game_name'], 'Saved Game')
        self.assertEqual(game.start['settings_map'], 'Maps/Download/Test.w3x')
        self.assertEqual((game.start['host'], game.start['slots'], game.start['number']),
                         ('Host#1234', 24, -1))
        self.assertEqual(game.game_caches(), ['Campaigns.w3v'])
        self.assertNotIn('password', game.info())
        self.assertEqual(SaveGameFile().read(save(payload(caches=()))).game_caches(), [])

    def test_bad_files_raise(self):
        raw = save(payload())
        for bad in (b'not a save' + raw[10:], raw[:-5], raw + b'\x00',
                    raw[:len(MAGIC) + 8] + struct.pack('<I', 2) + raw[len(MAGIC) + 12:]):
            with self.assertRaises(ValueError):
                SaveGameFile().read(bad)

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'game.w3z')
            with open(path, 'wb') as handle:
                handle.write(save(payload()))
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(['save-info', path]), 0)
            self.assertIn('game caches : Campaigns.w3v', out.getvalue())
            target = os.path.join(tmp, 'info.json')
            main(['save-info', path, '--json', '--out', target])
            with open(target, encoding='utf-8') as handle:
                self.assertEqual(json.load(handle)['build'], 7000)
            unpacked = os.path.join(tmp, 'payload.bin')
            with redirect_stderr(io.StringIO()):
                self.assertEqual(main(['save-unpack', path, '-o', unpacked]), 0)
            with open(unpacked, 'rb') as handle:
                self.assertEqual(handle.read(), payload())


if __name__ == '__main__':
    unittest.main()
