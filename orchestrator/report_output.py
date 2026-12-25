"""Publish a complete report bundle, without reusing an existing destination."""
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory


def publish_directory(out, build):
    """Stage ordinary writes; roll back a new destination on publication errors.

    This is not a crash-recovery protocol. Concurrent callers using this helper
    cannot share the same destination; they must choose different directories.
    """
    out = Path(out)
    if out.exists() or out.is_symlink():
        raise FileExistsError(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.ppca-stage-', dir=out.parent) as tmp:
        stage = Path(tmp) / 'bundle'
        build(stage)
        if not stage.is_dir() or stage.is_symlink() or not any(stage.iterdir()):
            raise ValueError('report builder did not produce a bundle')
        # Reserve the destination exclusively, after all report writers succeed.
        out.mkdir(exist_ok=False)
        try:
            for entry in stage.iterdir():
                entry.rename(out / entry.name)
        except BaseException:
            shutil.rmtree(out)
            raise
