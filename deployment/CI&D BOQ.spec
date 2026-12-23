# -*- mode: python ; coding: utf-8 -*-


from pathlib import Path
from runpy import run_path
from PyInstaller.utils.hooks import collect_data_files
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
)

root = Path(SPECPATH).resolve().parent
metadata = run_path(str(root / "backend/version.py"))
version = metadata["VERSION"]
app_name = metadata["APP_NAME"]
version_tuple = (*map(int, version.split(".")), 0)
version_info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=version_tuple, prodvers=version_tuple, OS=0x40004, fileType=1),
    kids=[
        StringFileInfo([StringTable("040904B0", [
            StringStruct("FileDescription", app_name),
            StringStruct("FileVersion", version),
            StringStruct("ProductName", app_name),
            StringStruct("ProductVersion", version),
        ])]),
        VarFileInfo([VarStruct("Translation", [1033, 1200])]),
    ],
)
resources = [
    (str(root / "assets"), "assets"),
    (str(root / "frontend" / "templates"), "frontend/templates"),
    *[(str(path), "frontend") for path in sorted((root / "frontend").glob("*.js"))],
    *[(str(path), "frontend") for path in sorted((root / "frontend").glob("*.css"))],
    (str(root / "config" / "company-server.json"), "config"),
    (str(root / "config" / "transfer-public.txt"), "config"),
    *collect_data_files("ezdxf"),
]

a = Analysis(
    [str(root / 'desktop.py')],
    pathex=[],
    binaries=[],
    datas=resources,
    hiddenimports=[],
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
    a.binaries,
    a.datas,
    [],
    name='CI&D BOQ',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=[str(root / 'assets' / 'company.ico')],
    version=version_info,
)
