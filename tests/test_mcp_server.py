"""The MCP server (#179) through the MCP client of the `mcp` package: in
process, and as `python -m wc3files.mcp` over stdio. Skipped when `mcp` is
not installed (pip install "wc3files[mcp]"); CI installs it."""
import asyncio
import base64
import json
import os
import shutil
import sys
import tempfile
import unittest

import _helpers  # noqa: F401
from _helpers import sample_path

try:
    from mcp import Client, StdioServerParameters
except ImportError:  # pragma: no cover
    Client = None

TOOLS = ['check_script', 'check_strings', 'compare_maps', 'compile_script', 'desync_info', 'game_file',
         'game_files',
         'game_image', 'list_files', 'list_members', 'map_description', 'map_image', 'map_info',
         'map_overview', 'map_records', 'map_translation', 'missing_files', 'model_info', 'model_text',
         'object_data',
         'placed_code', 'placed_objects', 'read_member', 'replay_actions', 'replay_info', 'run_script',
         'save_info', 'script_to_triggers', 'trigger_text']
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Tools that return an image, which has no output schema.
IMAGE_TOOLS = ('game_image', 'map_image')
# A script with a compile error, which compile_script returns as data.
BROKEN = 'function F takes nothing returns nothing\ncall\nendfunction\n'


def _run(coroutine):
    return asyncio.run(coroutine)


def _json(result):
    if result.structured_content is not None:
        return result.structured_content
    return json.loads(result.content[0].text)


@unittest.skipIf(Client is None, 'the mcp package is not installed')
class TestMcpServer(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from wc3files.mcp import build_server
        cls.root = tempfile.mkdtemp()
        for name in ('sample.w3x', 'sample.mdx', 'sample.w3u', 'sample.j'):
            shutil.copy(sample_path(name), cls.root)
        from wc3files.w3x.w3x_file import W3xFile
        archive = W3xFile()
        archive.read(sample_path('sample.w3x'))
        files = dict(archive.files)
        with open(sample_path('sample.w3e'), 'rb') as handle:
            files['war3map.w3e'] = handle.read()
        archive.build_from_files(files, os.path.join(cls.root, 'terrain.w3x'))
        # Object data with strings the game shows wrong (#467).
        from test_map_strings import _files as string_files
        archive.build_from_files(dict(archive.files, **string_files()),
                                 os.path.join(cls.root, 'strings.w3x'))
        # A made-up desync folder of two players and a made-up save (#460).
        from test_desync import TestFolder, record
        from test_w3z import payload, save
        TestFolder().folder(cls.root, 'desync-one', record(80) + record(102))
        TestFolder().folder(cls.root, 'desync-two', record(80) + record(102, gwar_value=0x11))
        with open(os.path.join(cls.root, 'game.w3z'), 'wb') as handle:
            handle.write(save(payload()))
        cls.server = build_server([cls.root])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)

    def test_tools_and_a_call(self):
        async def go():
            async with Client(self.server) as client:
                names = sorted(tool.name for tool in (await client.list_tools()).tools)
                info = await client.call_tool('map_info', {'path': 'sample.w3x'})
                return names, info
        names, info = _run(go())
        self.assertEqual(names, TOOLS)
        self.assertFalse(info.is_error)
        self.assertEqual(_json(info)['name'], 'Sample Map')

    def test_tool_definitions(self):
        # Every tool says it only reads, has a title, and describes every
        # parameter, so a client can choose and call it (#265).
        async def go():
            async with Client(self.server) as client:
                return (await client.list_tools()).tools
        for tool in _run(go()):
            with self.subTest(tool=tool.name):
                notes = tool.annotations
                self.assertTrue(notes.read_only_hint)
                self.assertFalse(notes.destructive_hint)
                self.assertTrue(notes.idempotent_hint)
                self.assertFalse(notes.open_world_hint)
                self.assertTrue(tool.title)
                self.assertNotIn('\n', tool.description)
                self.assertTrue(tool.description.endswith('gives the same result.'))
                self.assertTrue(tool.description.split()[0][0].isupper())
                properties = tool.input_schema['properties']
                self.assertTrue(properties)
                for name, schema in properties.items():
                    self.assertTrue(schema.get('description'), name)

    def test_structured_results_equal_the_functions(self):
        # Every tool publishes an output schema, and its structured result is
        # exactly what the function in tools.py returns: a key missing from
        # the schema would be dropped without an error (#268).
        from wc3files.mcp import tools as T
        roots = T.Roots([self.root])
        calls = [
            ('list_files', {}, lambda: T.list_files(roots)),
            ('map_info', {'path': 'sample.w3x'}, lambda: T.map_info(roots, 'sample.w3x')),
            ('list_members', {'path': 'sample.w3x'}, lambda: T.list_members(roots, 'sample.w3x')),
            ('read_member', {'path': 'sample.w3x', 'member': 'war3map.w3i'},
             lambda: T.read_member(roots, 'sample.w3x', 'war3map.w3i')),
            ('read_member', {'path': 'sample.w3x', 'member': 'war3map.j'},
             lambda: T.read_member(roots, 'sample.w3x', 'war3map.j')),
            ('object_data', {'path': 'sample.w3u'}, lambda: T.object_data(roots, 'sample.w3u')),
            ('trigger_text', {'path': 'sample.w3x', 'names_only': True},
             lambda: T.trigger_text(roots, 'sample.w3x', names_only=True)),
            ('trigger_text', {'path': 'sample.w3x'}, lambda: T.trigger_text(roots, 'sample.w3x')),
            ('check_script', {'path': 'sample.j'}, lambda: T.check_script(roots, 'sample.j')),
            ('desync_info', {'path': 'desync-one', 'other': 'desync-two'},
             lambda: T.desync_info(roots, 'desync-one', 'desync-two')),
            ('save_info', {'path': 'game.w3z'}, lambda: T.save_info(roots, 'game.w3z')),
            ('check_strings', {'path': 'strings.w3x'}, lambda: T.check_strings(roots, 'strings.w3x')),
            ('map_description', {'path': 'sample.w3x', 'format': 'markdown'},
             lambda: T.map_description(roots, 'sample.w3x', 'markdown')),
            ('placed_code', {'path': 'sample.w3x', 'language': 'lua', 'parts': ['regions']},
             lambda: T.placed_code(roots, 'sample.w3x', 'lua', ['regions'])),
            ('script_to_triggers', {'path': 'sample.w3x'},
             lambda: T.script_to_triggers(roots, 'sample.w3x')),
            ('compile_script', {'path': 'sample.j'}, lambda: T.compile_script(roots, path='sample.j')),
            ('compile_script', {'code': BROKEN}, lambda: T.compile_script(roots, code=BROKEN)),
            ('compare_maps', {'old': 'sample.w3x', 'new': 'sample.w3x'},
             lambda: T.compare_maps(roots, 'sample.w3x', 'sample.w3x')),
            ('run_script', {'path': 'sample.w3x', 'seconds': 0},
             lambda: T.run_script(roots, 'sample.w3x', seconds=0)),
            ('model_info', {'path': 'sample.mdx'}, lambda: T.model_info(roots, 'sample.mdx')),
            ('map_overview', {'path': 'sample.w3x'}, lambda: T.map_overview(roots, 'sample.w3x')),
            ('placed_objects', {'path': 'sample.w3x'},
             lambda: T.placed_objects(roots, 'sample.w3x')),
            ('map_records', {'path': 'sample.w3x', 'kind': 'imports'},
             lambda: T.map_records(roots, 'sample.w3x', 'imports')),
            ('map_records', {'path': 'sample.w3x', 'kind': 'strings'},
             lambda: T.map_records(roots, 'sample.w3x', 'strings')),
        ]

        async def go():
            async with Client(self.server) as client:
                tools = {t.name: t for t in (await client.list_tools()).tools}
                return tools, [await client.call_tool(name, args) for name, args, _ in calls]
        tools, results = _run(go())
        for tool in tools.values():
            if tool.name in IMAGE_TOOLS:
                continue                  # an image has no output schema
            with self.subTest(schema=tool.name):
                self.assertEqual(tool.output_schema.get('type'), 'object')
                self.assertTrue(tool.output_schema.get('properties'))
        self.assertEqual(set(tools['object_data'].input_schema['properties']['object_type']['enum']),
                         {'', 'w3u', 'w3t', 'w3b', 'w3d', 'w3a', 'w3h', 'w3q'})
        for (name, args, expected), result in zip(calls, results):
            with self.subTest(call=name, args=args):
                self.assertFalse(result.is_error, result.content)
                self.assertEqual(result.structured_content, json.loads(json.dumps(expected())))

    def test_map_image(self):
        async def go():
            async with Client(self.server) as client:
                return await client.call_tool('map_image', {'path': 'terrain.w3x'})
        result = _run(go())
        self.assertFalse(result.is_error, result.content)
        text, image = result.content
        self.assertTrue(json.loads(text.text)['source'].startswith('rendered from war3map.w3e'))
        self.assertEqual((image.type, image.mime_type), ('image', 'image/png'))
        self.assertTrue(base64.b64decode(image.data).startswith(b'\x89PNG'))

    def test_edit_tools_only_with_allow_write(self):
        # Without --allow-write no edit tool is listed, so the server stays
        # read-only; with it, edit_objects is listed as writing and writes a
        # copy (#272).
        from wc3files.mcp import build_server
        writable = build_server([self.root], allow_write=True)

        async def go():
            async with Client(self.server) as client:
                plain_names = {t.name for t in (await client.list_tools()).tools}
            async with Client(writable) as client:
                tools = {t.name: t for t in (await client.list_tools()).tools}
                result = await client.call_tool('edit_objects', {
                    'path': 'sample.w3x', 'object_type': 'w3u', 'out': 'server-edit.w3x',
                    'changes': [{'id': 'h001', 'base': 'hfoo', 'set': {'goldcost': 175}}]})
                return plain_names, tools, result
        plain_names, tools, result = _run(go())
        self.assertEqual(sorted(plain_names), TOOLS)
        self.assertNotIn('edit_objects', plain_names)
        notes = tools['edit_objects'].annotations
        self.assertFalse(notes.read_only_hint)
        self.assertTrue(notes.destructive_hint)
        self.assertFalse(notes.idempotent_hint)
        for name in TOOLS:
            self.assertTrue(tools[name].annotations.read_only_hint, name)
        self.assertFalse(result.is_error, result.content)
        self.assertEqual(result.structured_content['created'], ['h001'])
        self.assertTrue(os.path.exists(os.path.join(self.root, 'server-edit.w3x')))

    def test_repair_map(self):
        # A dry run through the server reports the old unit tables (#456).
        from test_repair import old_tables
        from wc3files.mcp import build_server
        from wc3files.w3x.modes import _read_files, _write_map
        files = _read_files(os.path.join(self.root, 'sample.w3x'))
        files.update(old_tables())
        _write_map(files, os.path.join(self.root, 'old-tables.w3x'))
        writable = build_server([self.root], allow_write=True)

        async def go():
            async with Client(writable) as client:
                tools = {t.name: t for t in (await client.list_tools()).tools}
                result = await client.call_tool('repair_map', {
                    'path': 'old-tables.w3x', 'passes': ['unit_skins'], 'dry_run': True})
                return tools, result
        tools, result = _run(go())
        self.assertTrue(tools['repair_map'].annotations.destructive_hint)
        self.assertFalse(result.is_error, result.content)
        content = _json(result)
        self.assertIsNone(content['path'])
        self.assertEqual(content['changed'], ['Units\\UnitSkin.txt', 'Units\\UnitWeaponsSkin.txt'])

    def test_convert_map(self):
        # A dry run to Slk mode through the server (#474).
        from test_map_modes import TestModes
        from wc3files.mcp import build_server
        from wc3files.w3x.modes import _read_files, _write_map
        modes = TestModes()
        modes.setUp()
        self.addCleanup(modes.tearDown)
        target = os.path.join(self.root, 'objects.w3x')
        _write_map(dict(_read_files(os.path.join(self.root, 'sample.w3x')), **modes.files),
                   target)
        self.addCleanup(os.remove, target)
        writable = build_server([self.root], allow_write=True)

        async def go():
            async with Client(writable) as client:
                tools = {t.name: t for t in (await client.list_tools()).tools}
                result = await client.call_tool('convert_map', {
                    'path': 'objects.w3x', 'mode': 'slk', 'dry_run': True})
                return tools, result
        tools, result = _run(go())
        self.assertTrue(tools['convert_map'].annotations.destructive_hint)
        self.assertFalse(result.is_error, result.content)
        content = result.structured_content
        self.assertIsNone(content['path'])
        self.assertIn('Units\\UnitData.slk', content['added'])

    def test_split_campaign(self):
        # A made-up campaign split into its maps through the server (#475).
        from test_campaign_split import _campaign
        from wc3files.mcp import build_server
        from wc3files.w3x.modes import _write_map
        source = os.path.join(self.root, 'Test.w3n')
        folder = os.path.join(self.root, 'Test')
        _write_map(_campaign(), source)
        self.addCleanup(os.remove, source)
        self.addCleanup(lambda: shutil.rmtree(folder, ignore_errors=True))
        writable = build_server([self.root], allow_write=True)

        async def go():
            async with Client(writable) as client:
                tools = {t.name: t for t in (await client.list_tools()).tools}
                result = await client.call_tool('split_campaign', {'path': 'Test.w3n'})
                return tools, result
        tools, result = _run(go())
        self.assertTrue(tools['split_campaign'].annotations.destructive_hint)
        self.assertFalse(result.is_error, result.content)
        maps = result.structured_content['maps']
        self.assertEqual([(m['mission'], os.path.basename(m['path'])) for m in maps],
                         [(1, '01 Chapter One - The Gate.w3x'), (2, '02 The Last Stand.w3m')])
        self.assertTrue(all(os.path.isfile(m['path']) for m in maps))

    def test_set_loading_screen(self):
        # A made-up picture set as the loading screen through the server (#473).
        from wc3files.img import write_png
        from wc3files.mcp import build_server
        picture = os.path.join(self.root, 'screen.png')
        target = os.path.join(self.root, 'screen-out.w3x')
        with open(picture, 'wb') as handle:
            handle.write(write_png(64, 48, bytes([200, 120, 40, 255]) * (64 * 48)))
        for name in (picture, target):
            self.addCleanup(lambda p=name: os.path.exists(p) and os.remove(p))
        writable = build_server([self.root], allow_write=True)

        async def go():
            async with Client(writable) as client:
                tools = {t.name: t for t in (await client.list_tools()).tools}
                result = await client.call_tool('set_loading_screen', {
                    'path': 'sample.w3x', 'image': 'screen.png', 'layout': 'reforged',
                    'out': 'screen-out.w3x'})
                return tools, result
        tools, result = _run(go())
        self.assertTrue(tools['set_loading_screen'].annotations.destructive_hint)
        self.assertFalse(result.is_error, result.content)
        content = result.structured_content
        self.assertEqual(content['model'], 'war3mapImported\\LoadingScreen.mdx')
        self.assertIn('war3map.w3i', content['changed_members'])

    def test_update_minimap(self):
        # Both images written through the server, without --game (#472).
        from wc3files.mcp import build_server
        writable = build_server([self.root], allow_write=True)
        target = os.path.join(self.root, 'minimap-out.w3x')
        self.addCleanup(lambda: os.path.exists(target) and os.remove(target))

        async def go():
            async with Client(writable) as client:
                tools = {t.name: t for t in (await client.list_tools()).tools}
                result = await client.call_tool('update_minimap', {
                    'path': 'terrain.w3x', 'out': 'minimap-out.w3x'})
                return tools, result
        tools, result = _run(go())
        self.assertTrue(tools['update_minimap'].annotations.destructive_hint)
        self.assertFalse(result.is_error, result.content)
        content = result.structured_content
        self.assertEqual(content['changed_members'], ['war3mapMap.blp', 'war3mapPreview.tga'])
        self.assertFalse(content['game_colours'])

    def test_create_map(self):
        # A new map written through the server, and refused over an existing file (#491).
        from wc3files.mcp import build_server
        writable = build_server([self.root], allow_write=True)
        target = os.path.join(self.root, 'created.w3x')
        self.addCleanup(lambda: os.path.exists(target) and os.remove(target))

        async def go():
            async with Client(writable) as client:
                tools = {t.name: t for t in (await client.list_tools()).tools}
                result = await client.call_tool('create_map', {
                    'path': 'created.w3x', 'width': 96, 'tileset': 'A',
                    'players': [{'race': 'human'}, {'race': 'orc', 'controller': 'computer',
                                                    'start': [512, 0]}]})
                again = await client.call_tool('create_map', {'path': 'created.w3x'})
                return tools, result, again
        tools, result, again = _run(go())
        self.assertTrue(tools['create_map'].annotations.destructive_hint)
        self.assertFalse(result.is_error, result.content)
        content = result.structured_content
        self.assertEqual(content['size'], [96, 64])
        self.assertEqual(content['playable'], [84, 52])
        self.assertIn('war3map.j', content['members'])
        self.assertEqual(content['players'][1],
                         {'race': 'orc', 'controller': 'computer', 'start': [512.0, 0.0]})
        self.assertTrue(again.is_error)
        self.assertIn('overwrite', again.content[0].text)

    def test_add_ui(self):
        # A layout through the server adds its trigger; a broken one is an
        # error with the check's message (#471).
        from test_ui import _reforged_with_root
        from wc3files import MapTriggersFile, W3xFile
        from wc3files.mcp import build_server
        archive = W3xFile()
        archive.read(os.path.join(self.root, 'sample.w3x'))
        wtg = MapTriggersFile()
        wtg.read(archive.files['war3map.wtg'])
        archive.files['war3map.wtg'] = wtg.import_data(
            _reforged_with_root(wtg.get_data())).to_bytes()
        for name in ('ui.w3x', 'ui-out.w3x'):
            self.addCleanup(lambda p=os.path.join(self.root, name):
                            os.path.exists(p) and os.remove(p))
        archive.build_from_files(archive.files, os.path.join(self.root, 'ui.w3x'))
        with open(sample_path('sample_ui.json'), encoding='utf-8') as handle:
            layout = handle.read()
        writable = build_server([self.root], allow_write=True)

        async def go():
            async with Client(writable) as client:
                tools = {t.name: t for t in (await client.list_tools()).tools}
                result = await client.call_tool('add_ui', {
                    'path': 'ui.w3x', 'layout': layout, 'out': 'ui-out.w3x'})
                broken = await client.call_tool('add_ui', {
                    'path': 'ui.w3x', 'layout': '{"frames": [{"name": "Panel"}]}'})
                return tools, result, broken
        tools, result, broken = _run(go())
        self.assertTrue(tools['add_ui'].annotations.destructive_hint)
        self.assertFalse(result.is_error, result.content)
        self.assertEqual(result.structured_content['frames'], 4)
        self.assertTrue(broken.is_error)
        self.assertIn('needs a type', broken.content[0].text)

    def test_add_locale_tables(self):
        # A dry run through the server reports the table of each locale (#470).
        from test_translation import NEW
        from wc3files.mcp import build_server
        from wc3files.w3x.modes import _write_map
        _write_map(NEW, os.path.join(self.root, 'translation.w3x'))
        self.addCleanup(os.remove, os.path.join(self.root, 'translation.w3x'))
        writable = build_server([self.root], allow_write=True)

        async def go():
            async with Client(writable) as client:
                tools = {t.name: t for t in (await client.list_tools()).tools}
                result = await client.call_tool('add_locale_tables', {
                    'path': 'translation.w3x', 'dry_run': True,
                    'tables': {'frFR': {'w3u/h001/Name': 'Chevalier'}}})
                refused = await client.call_tool('add_locale_tables', {
                    'path': 'translation.w3x', 'tables': {'fr': {'w3u/h001/Name': 'x'}}})
                return tools, result, refused
        tools, result, refused = _run(go())
        self.assertTrue(tools['add_locale_tables'].annotations.destructive_hint)
        self.assertFalse(result.is_error, result.content)
        content = _json(result)
        self.assertIsNone(content['path'])
        self.assertEqual(content['locales']['frFR']['applied'], 1)
        self.assertIn('_Locales\\frFR.w3mod\\war3map.wts', content['changed'])
        self.assertTrue(refused.is_error)

    def test_transfer_objects(self):
        # A dry run through the server reports the objects it would copy (#458).
        from test_transfer import _units
        from wc3files.mcp import build_server
        from wc3files.w3x.modes import _read_files, _write_map
        files = _read_files(os.path.join(self.root, 'sample.w3x'))
        _write_map(dict(files, **{'war3map.w3u': _units({'h000': {'ID': 'hfoo'}})}),
                   os.path.join(self.root, 'with-units.w3x'))
        writable = build_server([self.root], allow_write=True)

        async def go():
            async with Client(writable) as client:
                tools = {t.name: t for t in (await client.list_tools()).tools}
                result = await client.call_tool('transfer_objects', {
                    'source': 'with-units.w3x', 'path': 'sample.w3x', 'dry_run': True})
                return tools, result
        tools, result = _run(go())
        self.assertTrue(tools['transfer_objects'].annotations.destructive_hint)
        self.assertFalse(result.is_error, result.content)
        content = _json(result)
        self.assertIsNone(content['path'])
        self.assertEqual(content['objects'][0]['added'], 1)
        self.assertEqual(content['changed'], ['war3map.w3u'])

    def test_model_text_and_edit_model(self):
        # MDL text through the server, then a replacement in it (#457).
        from wc3files.mcp import build_server
        writable = build_server([self.root], allow_write=True)

        async def go():
            async with Client(writable) as client:
                text = await client.call_tool('model_text', {'path': 'sample.mdx'})
                edit = await client.call_tool('edit_model', {
                    'path': 'sample.mdx', 'out': 'server-model.mdx',
                    'replace': [{'old': 'Interval { 0, 1000 }', 'new': 'Interval { 0, 2000 }'}]})
                return text, edit
        text, edit = _run(go())
        self.assertFalse(text.is_error, text.content)
        self.assertIn('Anim "Stand"', _json(text)['text'])
        self.assertFalse(edit.is_error, edit.content)
        self.assertEqual(_json(edit)['after']['sequences'][0]['end'], 2000)
        self.assertTrue(os.path.exists(os.path.join(self.root, 'server-model.mdx')))

    def test_the_command_takes_allow_write(self):
        from wc3files.mcp.server import build_parser
        self.assertFalse(build_parser().parse_args(['--root', '.']).allow_write)
        self.assertTrue(build_parser().parse_args(['--root', '.', '--allow-write']).allow_write)

    def test_an_expected_failure_reaches_the_client_with_its_message(self):
        async def go():
            async with Client(self.server) as client:
                return await client.call_tool('map_info', {'path': sample_path('sample.w3x')})
        result = _run(go())
        self.assertTrue(result.is_error)
        self.assertIn('outside the folders this server may read', result.content[0].text)

    def test_stdio(self):
        env = dict(os.environ)
        env['PYTHONPATH'] = os.pathsep.join(
            [os.path.join(ROOT, 'src')] + ([env['PYTHONPATH']] if env.get('PYTHONPATH') else []))
        params = StdioServerParameters(command=sys.executable,
                                       args=['-m', 'wc3files.mcp', '--root', self.root], env=env)

        async def go():
            async with Client(params) as client:
                return await client.call_tool('list_members', {'path': 'sample.w3x'})
        result = _run(go())
        self.assertFalse(result.is_error)
        self.assertIn('war3map.w3i', [m['name'] for m in _json(result)['members']])


class TestWithoutMcp(unittest.TestCase):

    def test_the_tools_import_without_mcp(self):
        import wc3files.mcp.tools  # noqa: F401

    def test_the_command_needs_a_root(self):
        from wc3files.mcp import build_parser
        with self.assertRaises(SystemExit):
            build_parser().parse_args([])


if __name__ == '__main__':
    unittest.main()
