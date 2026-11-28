r"""
Saved games, `.w3z` (#248).

The container is the replay one with larger blocks, measured on 84 Reforged
saves (builds 6117 and 7000):

- the replay header: `Warcraft III recorded game\x1a\0`, header size,
  file size, header version (1), unpacked size, block count, then the
  sub-header (`PX3W`, version, build, flags, length, checksum);
- blocks of: compressed size (u32), unpacked size (u32), 4 bytes of unknown
  use, zlib data that is not a finished stream. The last block is padded
  with zeros past the unpacked size.

The payload starts with the map path, a byte, a string, an int, the game
name, the password and the settings string encoded as a replay encodes it
(`blizdecomp`: the map path again and the host's name), then the slot
count. The rest is an image of the game's objects (type tags such as
`espi`, rawcodes in reversed byte order) and is kept as bytes.

The blocks are kept as stored, so `to_bytes()` gives back an unchanged save
byte for byte; a save is not written from an edited payload. Anything that
does not match the above raises ValueError.
"""

import re
import struct
import zlib

from wc3files.utils.misc import blizdecomp

MAGIC = b'Warcraft III recorded game\x1a\x00'
_HEADER = struct.Struct('<5I4sIHHII')
_BLOCK = struct.Struct('<III')
_CACHE_NAME = re.compile(rb'\x00([\x20-\x7e]{1,60}\.w3v)\x00')


class SaveGameFile(object):
    """Reader of a `.w3z` saved game: `header`, `blocks` (as stored),
    `payload` and `start` (the parsed start of the payload)."""

    def __init__(self):
        self.header, self.blocks, self.payload, self.start = {}, [], b'', {}

    def read(self, source):
        """Read a path or the file's bytes."""
        if isinstance(source, (bytes, bytearray)):
            data = bytes(source)
        else:
            with open(source, 'rb') as handle:
                data = handle.read()
        if data[:len(MAGIC)] != MAGIC:
            raise ValueError('not a saved game: no "Warcraft III recorded game" header')
        if len(data) < len(MAGIC) + _HEADER.size:
            raise ValueError('saved game: the header is cut short')
        (offset, size, header_version, unpacked, count, ident, version, build, flags,
         length, checksum) = _HEADER.unpack_from(data, len(MAGIC))
        if header_version != 1 or ident != b'PX3W':
            raise ValueError(f'saved game: header version {header_version}, {ident!r}: '
                             'only version 1 with PX3W is known')
        self.header = {'header_size': offset, 'size': size, 'header_version': header_version,
                       'unpacked_size': unpacked, 'blocks': count, 'game': 'W3XP',
                       'version': version, 'build': build, 'flags': flags, 'length': length,
                       'checksum': checksum}
        self._head = data[:offset]
        pos, out, self.blocks = offset, bytearray(), []
        for number in range(count):
            if pos + _BLOCK.size > len(data):
                raise ValueError(f'saved game: block {number} is cut short')
            compressed, block_size, extra = _BLOCK.unpack_from(data, pos)
            stored = data[pos + _BLOCK.size:pos + _BLOCK.size + compressed]
            if len(stored) != compressed:
                raise ValueError(f'saved game: block {number} is cut short')
            try:
                block = zlib.decompressobj().decompress(stored)
            except zlib.error as error:
                raise ValueError(f'saved game: block {number} is damaged: {error}') from error
            if len(block) != block_size:
                raise ValueError(f'saved game: block {number} unpacks to {len(block)} bytes, '
                                 f'not {block_size}')
            self.blocks.append({'size': block_size, 'extra': extra, 'data': stored})
            out += block
            pos += _BLOCK.size + compressed
        if pos != len(data):
            raise ValueError(f'saved game: {len(data) - pos} bytes after the last block')
        if unpacked > len(out):
            raise ValueError('saved game: the blocks hold less than the unpacked size')
        self._padding = bytes(out[unpacked:])
        self.payload = bytes(out[:unpacked])
        self.start = self._parse_start(self.payload)
        return self

    @staticmethod
    def _parse_start(payload):
        def cstring(at):
            end = payload.find(b'\x00', at)
            if end < 0:
                raise ValueError('saved game: a string of the payload start is not ended')
            return payload[at:end].decode('utf-8', 'replace'), end + 1

        map_path, at = cstring(0)
        flag = payload[at]
        text, at = cstring(at + 1)
        number = struct.unpack_from('<i', payload, at)[0]
        game_name, at = cstring(at + 4)
        password, at = cstring(at)
        settings, used = blizdecomp(payload[at:])
        at += used + 1
        names = settings[13:].split(b'\x00')
        slots = struct.unpack_from('<I', payload, at)[0]
        return {'map_path': map_path, 'flag': flag, 'text': text, 'number': number,
                'game_name': game_name, 'password': password,
                'settings_map': names[0].decode('utf-8', 'replace') if names else None,
                'host': names[1].decode('utf-8', 'replace') if len(names) > 1 else None,
                'slots': slots, 'end': at + 4}

    def game_caches(self):
        """The names of the game caches the payload holds (`Campaigns.w3v`),
        found by name: the entries are part of the object image and are not
        read."""
        return sorted({m.decode('ascii') for m in _CACHE_NAME.findall(self.payload)})

    def to_bytes(self):
        """The saved game's bytes, as read: blocks are written as stored."""
        out = bytearray(self._head)
        for block in self.blocks:
            out += _BLOCK.pack(len(block['data']), block['size'], block['extra'])
            out += block['data']
        return bytes(out)

    def write(self, path):
        with open(path, 'wb') as handle:
            handle.write(self.to_bytes())

    def info(self):
        """A summary: header, payload start (without the password) and the
        game cache names."""
        start = {k: v for k, v in self.start.items() if k not in ('password', 'end')}
        return {'version': self.header['version'], 'build': self.header['build'],
                'length': self.header['length'], 'unpacked_size': self.header['unpacked_size'],
                'blocks': self.header['blocks'], 'has_password': bool(self.start['password']),
                **start, 'game_caches': self.game_caches()}
