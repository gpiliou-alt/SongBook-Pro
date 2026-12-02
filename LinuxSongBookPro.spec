# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['main.py'],
    pathex=['/home/george/ΠΡΟΓΡΑΜΜΑΤΑ/linux_songbook'],
    binaries=[('/usr/bin/fluidsynth', '.')],
    datas=[('icon.png', '.'), ('/home/george/my_env/lib/python3.12/site-packages/verovio/data', 'verovio/data'), ('/usr/share/sounds/sf2/FluidR3_GM.sf2', '.')],
    hiddenimports=['mido.backends.rtmidi', 'xml_score_utils', 'mxl_editor_dialog', 'settings_and_bulk'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='LinuxSongBookPro',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['icon.png'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='LinuxSongBookPro',
)
