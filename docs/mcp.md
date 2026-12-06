# MCP server

`wc3files-mcp` serves wc3files to an AI assistant over the Model Context
Protocol (MCP). An assistant such as Claude can then open your maps, models
and replays and answer questions from their parsed contents: which units a
map adds, what an ability costs, what a trigger does, whether the script
calls a function the game does not have.

By default every tool only reads. Started with `--allow-write`, the server
also edits maps, writing each result as a new map (see "Editing maps"). It
opens files under the folders you give it and nothing else, and it refuses
a protected map, as the command line does.

## Install

```bash
pip install "wc3files[mcp]"
```

The extra adds the official `mcp` package (2.3 or newer, under 3), which
needs Python 3.10. `import wc3files` itself still needs only loguru.

## Run

```bash
wc3files-mcp --root D:/Maps
wc3files-mcp --root D:/Maps --root "C:/Users/me/Documents/Warcraft III/BattleNet"
```

`--game` gives the installed Warcraft III (1.32 or later, the folder with
`.build.info`): the `game_` tools read its files, and `map_image` draws a
minimap in the colours of its textures. Without it, those tools say so, and
the minimap takes the colours bundled with wc3files.

```bash
wc3files-mcp --root D:/Maps --game "C:/Program Files/Warcraft III"
```

The server talks over stdin and stdout, so it is started by the client, not
by hand. `--root` can be given more than once; a relative path in a tool
call is taken from the first root. `python -m wc3files.mcp` is the same
command.

### Claude Code

```bash
claude mcp add wc3files -- wc3files-mcp --root D:/Maps
```

### Claude Desktop

In `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "wc3files": {
      "command": "wc3files-mcp",
      "args": ["--root", "D:/Maps"]
    }
  }
}
```

If `wc3files-mcp` is not on the client's `PATH`, give the full path to it,
or use `"command": "python"` with `"args": ["-m", "wc3files.mcp", "--root", "D:/Maps"]`.

### Without installing it first

With [uv](https://docs.astral.sh/uv/), a client can start the server
without a separate `pip install`:

```bash
uvx --from "wc3files[mcp]" wc3files-mcp --root D:/Maps
```

### Docker

The `Dockerfile` at the top of the repository builds an image that runs the
server on `/data`. Mount the folder of maps there:

```bash
docker build -t wc3files-mcp .
docker run -i --rm -v D:/Maps:/data:ro wc3files-mcp
```

For a client, the command is `docker` with the arguments
`["run", "-i", "--rm", "-v", "D:/Maps:/data:ro", "wc3files-mcp"]`.

### MCP Registry

The server is described for the official MCP Registry
(registry.modelcontextprotocol.io) as `io.github.Bekhouche/wc3files`, by
`server.json` at the top of the repository. The registry checks the line
`mcp-name: io.github.Bekhouche/wc3files` in the README, which is the PyPI
description, to confirm that the package belongs to the publisher. A new
release is published there with
[mcp-publisher](https://github.com/modelcontextprotocol/registry), after it
is on PyPI:

```bash
mcp-publisher login github
mcp-publisher publish
```

### Directories

The server is also listed on [Glama](https://glama.ai/mcp/servers/Bekhouche/wc3files)
and [MCP Rush](https://mcprush.com/bekhouche/wc3files-mcp).

## Tools

| Tool | What it returns |
|---|---|
| `list_files(folder, pattern)` | Maps, campaigns, models and replays under the roots, with their sizes (at most 1000) |
| `map_info(path)` | Name, author, description, size, script language, game version, players and forces, from `war3map.w3i` with the map's strings resolved |
| `list_members(path)` | The files inside a map, with unpacked and stored sizes, read from the archive tables without unpacking anything |
| `read_member(path, member)` | One file inside a map: the data `wc3files dump` gives for its format, the text of a script or text file, or only its size |
| `object_data(path, object_type, ids)` | The objects a map changes or adds (units, items, destructables, doodads, abilities, buffs, upgrades), with readable field names, for the whole map or one object type or some ids |
| `trigger_text(path, name, names_only)` | GUI triggers as the World Editor shows them; `names_only` lists the trigger names first, which is the way to start on a large map |
| `script_to_triggers(path, name, names_only)` | GUI triggers recovered from the JASS the World Editor generated, as `wc3files script-to-triggers` gives them, for a map whose `war3map.wtg` was stripped. Each trigger comes as the World Editor shows it, with how many of its events, conditions and actions were recovered and the script lines kept as custom script. The GUI variables come too. Categories and triggers written as custom text do not survive into the script, and Lua maps are not covered. The recovered triggers are not written back into a map |
| `check_script(path)` | JASS or Lua findings for the map's script, as `wc3files jass --check` reports them |
| `map_image(path, kind, render)` | A picture of the map as a PNG image, which the assistant sees: the map's own minimap (`war3mapMap.blp`) or lobby preview (`war3mapPreview.tga`, else the minimap), or a minimap drawn from the terrain when the map has none or `render` asks for it, with water, trees and doodads, the ground in the game's tileset colours, from `--game` or else bundled. A text part names the source. It returns an image, so it has no output schema |
| `game_files(pattern, limit)` | Files of the installed game (`--game`) whose path contains the text, or matches a pattern with `*` and `?`, with their size and locale, such as `War3.w3mod:Units/UnitData.slk` |
| `game_file(path)` | One file of the installed game: a table or object file as data, a model's name, sequences and textures, or a text file as text |
| `game_image(path)` | A texture of the installed game (`.blp`, `.dds`, `.tga`), such as an icon, as a PNG image |
| `compare_maps(old, new, part)` | What changed between two versions of a map: members added, removed and changed; objects added, removed and changed, with each field's old and new value; strings added, removed and changed by the stable keys of `map-translate`, which do not depend on `TRIGSTR_` numbers. `summary` has the counts, and `part` asks for `members`, `objects` or `strings` alone when the whole is too large. Between two versions of Balanced Hero Survival in the corpus it takes 3.5 s |
| `compile_script(code, path, language, include_jass)` | vJass, Zinc, cJass or Luck compiled to plain JASS, as `wc3files vjass`, `cjass` and `luck` do, with the compile error and its line, and the JASS checker's findings on the result (leaks included). `code` is source text; `path` a source file, a folder of Luck sources or a map. `language: jass` only checks JASS. A compile error is part of the result, so an assistant can fix the code and try again |
| `run_script(path, seconds, players, max_steps)` | A map's script, or a `.lua` or `.j` file, run without the game against stubs of the game API, as `wc3files run-map` does: config and main, then up to 600 seconds of game time with its timers and triggers. Returns the runtime errors with their Lua positions, argument warnings, the messages the map displayed and how far the clock got. A JASS script is translated to Lua first; `max_steps` stops a script that never ends |
| `map_translation(path, keys)` | The text of the map under keys that stay the same between versions (`w3u/h000/Name`, `w3a/A000/Ubertip/2`, `w3i/map_name`, `script/Trig_Intro_Actions/1`), as `wc3files map-translate keys` gives it, for an assistant to translate and give to `apply_translation`. `keys` keeps the keys starting with the prefixes given |
| `map_description(path, format, template)` | A description of the map from its own data, as `wc3files map-description` writes it: name, author, description, players and forces, playable size and tileset, and for a melee map its start locations and gold mines. `text` is BBCode for the Hive Workshop or Markdown, filled into `template` when one is given, and `summary` is the data it is written from |
| `placed_code(path, language, parts, function, classic)` | The units and items, destructables and regions placed on the map as a JASS or Lua function that creates them at run time, as `wc3files placed-code` writes it, with the statements the World Editor writes for them. The counts give what was created, and `not_created` what was left out: doodads, start locations, random units and items, and item drop tables. `classic` uses the natives without skins, for patches before 1.32 |
| `check_strings(path, severity, kind, limit)` | The strings of the map the game shows wrong, as `wc3files map-strings --check` finds them: a `TRIGSTR_` reference with no entry in war3map.wts, a `<A000,DataA1>` reference to an object or field that does not exist, and, as notes, tooltips that name another object of the map. `issues` and `notes` count them all; `severity` and `kind` choose the ones listed |
| `missing_files(path)` | The textures the map's models use that neither the map nor, with `--game`, the installed game has (green or black in game), and the imports nothing in the map names: no model, object data, script, trigger or other file. A model counts as named with any extension (maps name `X.mdx` as `X.mdl`), and `X_Portrait.mdx` counts as used with `X.mdx`. A map with thousands of imports takes a minute or more |
| `model_info(path, member)` | A model's name, format, version, geoset count, sequences with their start and end frames, and textures with their replaceable ids; `member` names a model inside a map |
| `model_text(path, member, start_line, max_lines)` | A model as MDL text: an MDX is converted, and MDL back to MDX gives its original bytes, with what MDL has no field for in `// wc3files:` comment lines. `start_line` and `max_lines` give part of a long model, and `total_lines` says how long it is |
| `replay_info(path, chat, max_chars)` | What happened in a replay: game name, map, host and length, players with team, colour, race and handicap, who left and when, the chat with timestamps (`chat` false leaves it out), and the W3MMD winners and losers when the map records them |
| `desync_info(path, other, all_turns)` | A desync folder (as the game writes under `Documents/Warcraft III/Errors`) summarized as `wc3files desync-info` does: map, build, game and desync turn from `Desync.txt`, the records of the `.log` file, whether each checksum is in the log at the desync turn, and the players and leaves of the replay. With `other`, another player's folder or `.log` file of the same game, it gives the blocks whose checksum differs and the first value apart in each, as `wc3files desync-diff` does: those of the first turn where the logs part, or every turn with `all_turns` |
| `save_info(path)` | A saved game (`.w3z`) summarized as `wc3files save-info` does: map, game name, host, version and build, size, whether it has a password (never the password), and the game caches it names |
| `replay_actions(path, player, action, rawcode, limit)` | What the players of a replay did, as `wc3files replay-actions` counts it: actions and APM per player and the most frequent kinds of action; with a filter (a player, an action by name or id, an object id) the matching actions with their game time. Also the stats the map recorded with W3MMD (players, variables, winners, losers), when it did |
| `map_overview(path)` | What a map holds in one call: info, script, terrain size and tileset, and the number of placed units, doodads, regions, cameras, sounds, imports, strings, triggers and custom objects |
| `placed_objects(path, kind, id, owner, limit)` | The units or doodads placed on a map, with type, position, facing in degrees, scale, owner and editor numbers, filtered by type or owner |
| `map_records(path, kind, max_chars)` | A map's regions, cameras, sounds, imports or strings as records, or a terrain summary: tilesets, size, cliff levels and ground texture use |

Every tool is declared read-only, not destructive, idempotent and closed-world
in its MCP annotations, and every parameter has a description in the tool's
input schema, so a client can tell what a call does before making it.
Each tool also publishes an output schema, the TypedDicts in
`wc3files.mcp.results`, which gives every field of its result.

A result longer than `max_chars` characters (200,000 by default) is refused
with a message that says how to ask for less, so a whole map's terrain or
trigger text does not fill the assistant's context by accident.

Bytes come back as `{"base64": ...}`, and a NaN or infinite float as the
string `"nan"`, `"inf"` or `"-inf"`, so every result is plain JSON.

## Editing maps

```bash
wc3files-mcp --root D:/Maps --allow-write
```

Without `--allow-write` the edit tools are not registered at all, so a
client cannot call them. With it:

- every edit writes a new map, `<name>.edited.w3x` beside the source,
  unless `out` names another path under the roots. The source changes only
  when `out` is the source itself;
- the new map is read back and the changed files are compared with what
  was written before the tool reports success; every other file of the map
  is copied unchanged;
- a protected map is refused, and so is any change that cannot be applied
  exactly, before anything is written;
- the edit tools are annotated as writing and destructive (since `out` may
  be the source), and every reading tool stays read-only;
- `create_map` has no source: it writes a new map at `path`, and replaces a
  file there only with `overwrite`.

Close the map in the World Editor before editing it, and open the written
map to see the changes.

| Tool | What it does |
|---|---|
| `edit_objects(path, object_type, changes, out)` | Creates custom units, items, abilities and the other objects from a standard one (`{"id": "h000", "base": "hfoo"}`), changes fields of new or standard objects, takes fields back to their default (`reset`) or deletes objects. Fields are named as `object_data` shows them (`goldcost`, `Name`) or by their four-character id (`ugol`); an ability field with levels takes `{"1": 7, "2": 9}`. Values are checked against each field's type; a value past the World Editor's limits is written and reported in `warnings`, since real maps go past them on purpose |
| `edit_placed(path, kind, add, change, delete, out)` | Places, moves, changes or deletes units (war3mapUnits.doo) or doodads (war3map.doo). `change` and `delete` pick records by `index`, type `id`, `creation_number` (units) or `editor_id` (doodads), with indices of the file before the call; `add` needs `id`, `x` and `y`. A type id must be standard or defined by the map, and a position must be on the map. New records get the next free editor number |
| `edit_records(path, kind, add, change, delete, out)` | Adds, changes or deletes regions or cameras, and adds or changes strings. A region or camera that the script or GUI triggers use (`gg_rct_...`, `gg_cam_...`) cannot be deleted or renamed, names stay unique, and regions must lie on the map. A new camera starts as the game's default camera (the `bj_CAMERA_DEFAULT_*` values of blizzard.j). A new string gets the next id and its `TRIGSTR_` reference is returned; strings are never deleted. Rewriting war3map.wts keeps every string but drops its comment lines |
| `edit_script(path, code, init_function, replace, out)` | Adds JASS or Lua code to the map script, before `main`, and with `init_function` a call to it at the top of `main` (after its `local` lines in JASS). A JASS `globals` block in the code is merged into the script's own. With `replace` the code replaces the script and needs its own `main` and `config`. The edited script is parsed and checked as `check_script` does, and refused if it has an issue the original did not have. The World Editor rebuilds the script from the triggers when it saves the map, which drops code added here |
| `import_file(path, member, source, out)` | Adds a file to the map, or replaces one, and lists it in war3map.imp so the World Editor keeps it. A new entry takes the flags the map's other entries use most, or 13, which 42,786 of the 48,487 entries in the corpus maps use. Map data files and the script are refused |
| `apply_translation(path, translations, out)` | Writes translated texts by the keys `map_translation` gives (`{"w3u/h000/Name": "Fantassin"}`): into war3map.wts for the strings kept there, or into the object data and map info for text kept inline. A key the map does not have refuses the call before anything is written |
| `create_map(path, width, height, tileset, ground, ground_height, players, name, author, description, overwrite)` | Writes a new melee map as `wc3files new-map` does: flat ground of one tile, the World Editor's margins and camera bounds, a start location for each player (`race`, `controller`, `start`, `name`), the Melee Initialization trigger and every file the editor writes. The result lists the files, the size, the playable area and each player's start |
| `update_minimap(path, parts, icons, out)` | Writes the map's minimap (`war3mapMap.blp`, drawn from the terrain and doodads, as `wc3files minimap` does) and its lobby preview (`war3mapPreview.tga`, the minimap with the icons of war3map.mmp, as `wc3files map-preview` does), or one of them. With `--game` the ground takes the tileset colours of the installed game; without it the ground takes the colours bundled with wc3files and the icons are plain squares, and `notes` says so |
| `add_ui(path, layout, trigger_name, function, toc, out)` | Adds the frames of a UI layout to the map as a custom-text trigger, as `wc3files ui-build --map` does. `layout` is the JSON of a layout ([ui.md](ui.md)) or the text of an `.fdf`. The layout is checked first, and a problem refuses the call before anything is written; `warnings` lists what is legal but usually a mistake. The code is in the map's script language and runs once the map is saved in the World Editor |
| `add_locale_tables(path, tables, dry_run, out)` | Writes a string table for each locale, as `wc3files map-translate locales` does: `_Locales\<locale>.w3mod\war3map.wts`, listed in war3map.imp, so the game shows each player the texts of their own language. `tables` gives `{locale: {key: text}}` with the keys `map_translation` gives; a key not given keeps the map's text in that table, and a key the map does not have refuses the call. Inline texts are moved into war3map.wts first. The report gives, per locale, the strings written and the empty ones. `dry_run` only reports |
| `convert_map(path, mode, dry_run, out)` | Moves the whole map between Obj mode (object data in war3map.w3u and the other object files) and Slk mode (the SLK tables the game reads), as `wc3files slk` and `wc3files obj` do. An object file is converted only when the tables bring every field back as it was, and kept otherwise; `files` says what was done with each, and `added`, `removed` and `changed` list the members. `dry_run` only reports |
| `split_campaign(path, out_dir, parts, keep_names)` | Writes each map of a `.w3n` campaign as a map that runs on its own, as `wc3files campaign-split` does: the campaign's object data merged under the map's own, its interface and gameplay constants where the map has none, its imports, and the strings those use. The maps go to `out_dir` (default a folder named after the campaign), named after their mission index and campaign button; `maps` gives each one's mission index, title, the files copied and the strings renumbered |
| `optimize_map(path, passes, dry_run, out)` | Runs the passes of `wc3files optimize`: `remove_unused_objects`, `computed_text`, `mdx_squeeze` and `remove_we_only`, in that order, and reports what each removed or changed, the unpacked size of the members before and after, and the map file sizes. `dry_run` only reports. After `remove_we_only` the map no longer opens in the World Editor with its triggers, so the source is the one to keep editing |
| `edit_model(path, member, text, replace, out)` | Writes a model from MDL text: the whole text, or `replace`, a list of `{old, new}` changes to the text `model_text` gives, each `old` found exactly once, which suits a long model. The model is written in its own format (an MDX in a map stays MDX); for a model file, `out` is a `.mdx` or `.mdl` and says which. Text without MDL's `Version` and `Model` blocks is refused, and since the reader skips words it does not know, the result gives the model's summary before and after |
| `repair_map(path, passes, dry_run, out)` | Runs the passes of `wc3files map-repair` on an old map for the current game (Reforged). `unit_skins` writes the art columns of an imported old-layout `Units\UnitUI.slk` or `Units\UnitWeapons.slk` (models, sounds, scale, tint, shadows, weapon sounds, missile points) into `Units\UnitSkin.txt` and `Units\UnitWeaponsSkin.txt`, where the game reads them now; a value the game's own skin file has is left out, and what the map's skin file sets is kept. `ability_levels` gives the levels of an ability above what its row of the game's ability table fills (when that row stops before level 4, as for `AHnt`) the value of the last level the row fills, where the game would read 0. The report gives, per pass, what it read and what it wrote. `dry_run` only reports, and a map no pass changes is not written |
| `transfer_objects(source, path, types, on_conflict, dry_run, out)` | Copies the object data of the map `source` into the map `path`, as `wc3files transfer` does with its `objects` part: all types, or those `types` names. A rawcode both maps use goes to the source (`on_conflict` `source`), stays the target's (`target`), or keeps both (`remap`: the source object takes a free rawcode, and its ability, build and train lists follow; an edit of a default object becomes a new custom object). The strings the copied objects use are added to the target's `war3map.wts`, renumbered where the target uses the number. The report gives, per type, the objects added, replaced, kept and remapped. Triggers are not copied. `dry_run` only reports |
| `set_loading_screen(path, image, layout, quality, prefix, out)` | Gives the map a loading screen made from one picture, as `wc3files loading-screen` does: the picture is cut into textures (`classic`, the game's four tiles, or `reforged`, one full-screen texture), the model that shows them is written, both are imported, and the map info points at the model. The report lists the files added and replaced and the map info fields set |
| `set_icon(path, object_type, object_id, image, name, kind, style, out)` | Gives a unit, item, ability or buff a new icon from a picture in one call: cut to 64 by 64 with the border of its kind (classic, reforged or none), written as BLP at `ReplaceableTextures/CommandButtons/BTN<name>.blp` (or `PassiveButtons/PAS`, `ATC` for autocast) with its disabled version in `CommandButtonsDisabled`, where the game looks for it, imported and listed in war3map.imp, and set on the object's icon field (`uico`, `iico`, `aart`, `fart`). An ability counts as passive or autocast when the map gives it such an icon; for a standard passive ability, give `kind` |

```json
{"path": "MyMap.w3x", "object_type": "w3u", "changes": [
  {"id": "h000", "base": "hfoo", "set": {"Name": "Knight of the Hill", "goldcost": 175, "HP": 600}},
  {"id": "hfoo", "set": {"goldcost": 140}}
]}
```

## Use without MCP

The tools are plain functions in `wc3files.mcp.tools`, and work without the
`mcp` package:

```python
from wc3files.mcp import tools

roots = tools.Roots(['D:/Maps'])
print(tools.map_info(roots, 'MyMap.w3x')['name'])
```
