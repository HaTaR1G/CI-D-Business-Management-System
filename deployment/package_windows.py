"""Build once, test on a restored database, and replace the Windows release."""
import argparse
import csv
from hashlib import file_digest
from datetime import datetime
import os
from pathlib import Path
import re
from runpy import run_path
import shutil
import subprocess
import sys
import tempfile
from time import sleep
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
VERSION = run_path(str(ROOT/"backend/version.py"))["VERSION"]
EXE = "CI&D BOQ.exe"
BUNDLE = "CI-D-BOQ-Shared-Windows.zip"


def check_app_closed():
    result = subprocess.run(
        ["tasklist.exe","/FI",f"IMAGENAME eq {EXE}","/FO","CSV","/NH"],
        check=True,text=True,capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if any(row and row[0].casefold()==EXE.casefold() for row in csv.reader(result.stdout.splitlines())):
        raise RuntimeError("CI&D BOQ is open. Close the program before replacing its executable.")


def verified_zip(path):
    with ZipFile(path) as archive:
        if archive.testzip() is not None:
            raise RuntimeError(f"ZIP verification failed for {path.name}")


def archive_previous(output, files):
    if not files:
        return
    folder = output/"backups"/"releases"
    folder.mkdir(parents=True,exist_ok=True)
    previous = folder/f"windows-before-{datetime.now():%Y%m%d-%H%M%S-%f}.zip"
    with ZipFile(previous,"x",compression=ZIP_DEFLATED) as archive:
        for item in files:
            archive.write(item,item.relative_to(output).as_posix())
    verified_zip(previous)
    print("Verified archive of previous Windows artifacts:",previous,flush=True)


def replace_artifact(source,target):
    for delay in (.1,.2,.4,.8,0):
        try:
            os.replace(source,target)
            return
        except OSError as error:
            if not delay or getattr(error,"winerror",None) not in (5,32,33):
                raise
            sleep(delay)


def publish(output,stage):
    check_app_closed()
    release=output/"Release"
    release.mkdir(parents=True,exist_ok=True)
    if release.resolve().parent!=output:
        raise RuntimeError("Release directory is outside the project")
    targets=(output/EXE,release/BUNDLE)
    legacy=[]
    for folder in release.iterdir():
        if (folder.is_dir() and not folder.is_symlink() and not folder.is_junction()
                and folder.resolve().parent==release and re.fullmatch(r"v\d+\.\d+\.\d+",folder.name)):
            legacy.extend(path for path in (folder/EXE,folder/BUNDLE) if path.is_file() and not path.is_symlink())
    originals=[path for path in (*targets,*legacy) if path.is_file()]
    archive_previous(output,originals)
    prior=stage/"previous.exe"
    if targets[0].is_file():
        shutil.copy2(targets[0],prior)
    check_app_closed()
    replace_artifact(stage/EXE,targets[0])
    try:
        replace_artifact(stage/BUNDLE,targets[1])
    except OSError:
        if prior.is_file():
            replace_artifact(prior,targets[0])
        else:
            targets[0].unlink()
        raise
    for path in legacy:
        path.unlink()
    for folder in {path.parent for path in legacy}:
        if not any(folder.iterdir()):
            folder.rmdir()
    with targets[0].open("rb") as exe:
        print("Published",targets[0],file_digest(exe,"sha256").hexdigest(),flush=True)


def build(backup,key=None,stage_only=False):
    if not stage_only:
        check_app_closed()
    output=ROOT
    staging=output/"build"
    staging.mkdir(exist_ok=True)
    if staging.resolve().parent!=output:
        raise RuntimeError("Build directory is outside the project")
    candidate=staging/f"verified-v{VERSION}"
    if stage_only and (candidate.exists() or candidate.is_symlink()):
        raise RuntimeError(f"A candidate already exists at {candidate}")
    with tempfile.TemporaryDirectory(prefix="boq-",dir=staging) as tmp:
        stage=Path(tmp)
        subprocess.run([sys.executable,"-m","PyInstaller","--noconfirm","--distpath",str(stage),
                        "--workpath",str(stage/"work"),str(ROOT/"deployment"/"CI&D BOQ.spec")],cwd=ROOT,check=True)
        exe=stage/EXE
        bundle=stage/BUNDLE
        with ZipFile(bundle,"x",compression=ZIP_DEFLATED) as archive:
            archive.write(exe,EXE)
            archive.write(ROOT/"config"/"company-server.json","cid-server.json")
        verified_zip(bundle)
        command=[sys.executable,"-m","tests.restore_copy",str(backup)]
        if key:
            command.append(str(key))
        subprocess.run(command,cwd=ROOT,env={**os.environ,"BOQ_QA_EXE":str(exe)},timeout=480,check=True)
        if stage_only:
            verified=stage/"verified"
            verified.mkdir()
            for file in (exe,bundle):
                file.rename(verified/file.name)
            verified.rename(candidate)
            with (candidate/EXE).open("rb") as verified_exe:
                print("Staged",candidate,file_digest(verified_exe,"sha256").hexdigest(),flush=True)
        else:
            publish(output,stage)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backup",type=Path,help="Encrypted MySQL backup to restore in isolation for the release test")
    parser.add_argument("--key",type=Path,help="Backup key when it cannot be unlocked by this Windows account")
    parser.add_argument("--stage-only",action="store_true",help="Keep verified artifacts in build without publishing")
    options=parser.parse_args()
    source=options.backup
    if source is None:
        source=max((ROOT/"backups"/"mysql").rglob("*.cidsql"),key=lambda file:file.stat().st_mtime,default=None)
    if source is None or not source.is_file():
        parser.error("Select a valid encrypted MySQL backup with --backup")
    try:
        build(source.resolve(),options.key.resolve() if options.key else None,options.stage_only)
    except (OSError,RuntimeError,subprocess.SubprocessError) as error:
        parser.exit(1,f"{error}\n")


if __name__=="__main__":
    main()
