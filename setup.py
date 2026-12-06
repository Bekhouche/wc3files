import os
import re
from setuptools import setup, find_namespace_packages

current = os.path.abspath(os.path.dirname(__file__))
with open(os.path.join(current, 'README.md'), encoding='utf-8') as f:
    long_description = f.read()

# Read the version rather than repeating it. It was declared in both places
# before and they had drifted - setup.py said 0.0.1 while the package itself
# reported 0.02 - so `pip show` and `wc3files.__version__` disagreed.
with open(os.path.join(current, 'src', 'wc3files', 'version.py'),
          encoding='utf-8') as f:
    version = re.search(r"__version__\s*=\s*'([^']+)'", f.read()).group(1)

setup(
    name='wc3files',
    version=version,
    package_dir={'': 'src'},
    # The data folders (gamedata/, reference/) hold no __init__.py, so
    # find_packages() left them out and setuptools warned about each one on
    # every build (#171). As namespace packages they are listed, and their
    # files still come from package_data below.
    packages=find_namespace_packages(where='src', include=['wc3files', 'wc3files.*'],
                                     exclude=['*.__pycache__']),
    package_data={'wc3files.data': ['reference/*.txt'],
                   'wc3files.wtg': ['gamedata/*.txt'],
                   'wc3files.w3o': ['gamedata/*.slk', 'gamedata/*.txt', 'gamedata/*.json',
                                    'gamedata/strings/*.txt'],
                   # common.ai as well as the .j scripts: *.j alone left it
                   # out of the wheel.
                   'wc3files.scripts': ['gamedata/*.j', 'gamedata/*.ai', 'gamedata/*.json'],
                   # The bundled icon-border art, which borders.py loads at
                   # runtime. It had no entry at all, so border_path() could
                   # not find anything in an installed copy.
                   'wc3files.img': ['gamedata/borders/*.png'],
                   # The cj_*.j libraries cJass includes (#227).
                   'wc3files.cjass': ['lib/*.j'],
                   # The autocast orders placed_code.py writes (#251), and the
                   # sound label values map_script.py compares with (#488).
                   'wc3files.w3x': ['autocast_orders.json', 'sound_labels.json'],
                   # The game's tile and water minimap colours (#490).
                   'wc3files.w3e': ['minimap_colours.json']},
    include_package_data=True,
    install_requires=[
        # Imported at module import time, so the package cannot even be
        # imported without them. This list was empty, which made an
        # installed copy fail on `import wc3files` with ModuleNotFoundError.
        'loguru',
    ],
    extras_require={
        # Progress bars for the minutes-long scan of a protected map
        # (wc3files.mpq.progress). Without it the scan runs silently.
        'progress': ['tqdm'],
        # The MCP server, wc3files-mcp (wc3files.mcp, #179).
        'mcp': ['mcp>=2.3,<3'],
    },
    entry_points={
        'console_scripts': ['wc3files=wc3files.cli.main:main',
                            'wc3files-mcp=wc3files.mcp:main',
                            # The language server, standard library only (#387).
                            'wc3files-lsp=wc3files.lsp:main'],
    },
    author='Salah Eddine Bekhouche',
    author_email='bekhouchesalah@gmail.com',
    description='Warcraft III maps files [reader/writer]',
    long_description=long_description,
    long_description_content_type='text/markdown',
    url='https://github.com/Bekhouche/wc3files',
    project_urls={
        'Changelog': 'https://github.com/Bekhouche/wc3files/blob/main/CHANGELOG.md',
        'Documentation': 'https://github.com/Bekhouche/wc3files/tree/main/docs',
        'Issues': 'https://github.com/Bekhouche/wc3files/issues',
    },
    # The README has always claimed MIT and pointed at a LICENSE file that
    # did not exist; both the file and this declaration close that gap.
    license='MIT',
    license_files=['LICENSE'],
    # 3.9 reached its end of life in October 2025 (#178), and the MCP
    # server's `mcp` package needs 3.10 (#179).
    python_requires='>=3.10',
    classifiers=[
        'Development Status :: 4 - Beta',
        'Intended Audience :: Developers',
        'Operating System :: OS Independent',
        'Programming Language :: Python :: 3',
        'Programming Language :: Python :: 3.10',
        'Programming Language :: Python :: 3.11',
        'Programming Language :: Python :: 3.12',
        'Programming Language :: Python :: 3.13',
        'Programming Language :: Python :: 3.14',
        'Topic :: Games/Entertainment',
        'Topic :: Software Development :: Libraries :: Python Modules',
    ],
)