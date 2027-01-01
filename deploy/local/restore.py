"""Put a backup made by `local backup` back into this computer's copy.

scripts/local.sh and scripts/local.ps1 run this as root in a throwaway container of the app image, with the
data volume at /data and the backup copied in at /restore, while the app is stopped. Root is needed because
the copied files belong to root, not to the app's user (uid 10001).
"""
import os
import shutil
import sys
import time
from pathlib import Path

APP_UID = 10001


def restore(data: Path, source: Path) -> Path:
    if not (source / "app.db").is_file():
        sys.exit("That folder isn't a Job Search HQ backup: it has no app.db.")
    keep = data / f"replaced-{time.strftime('%Y%m%d-%H%M%S')}"  # what it replaces, in case the wrong backup was picked
    keep.mkdir()
    moved, copying = [], False
    try:
        for name in ("app.db", "app.db-wal", "app.db-shm", "files"):
            if (data / name).exists():
                (data / name).rename(keep / name)  # all or nothing, unlike shutil.move, so `moved` is exact
                moved.append(name)
        copying = True
        shutil.copyfile(source / "app.db", data / "app.db")
        if (source / "files").is_dir():
            shutil.copytree(source / "files", data / "files")
        if os.geteuid() == 0:
            for path in [data, *data.rglob("*")]:
                os.chown(path, APP_UID, APP_UID, follow_symlinks=False)
    except BaseException:  # a full disk, say: put everything back, then fail as before
        if copying:  # the originals are all in `keep` by now, so these can only be the backup's
            (data / "app.db").unlink(missing_ok=True)
            if (data / "files").exists():
                shutil.rmtree(data / "files")
        for name in moved:
            (keep / name).rename(data / name)
        keep.rmdir()  # only removes an empty folder
        raise
    return keep


if __name__ == "__main__":
    data, source = (Path(a) for a in (sys.argv[1:3] if len(sys.argv) > 2 else ("/data", "/restore")))
    kept = restore(data, source)
    print(f"Restored. What it replaced is kept inside the app's data as {kept.name}.")
