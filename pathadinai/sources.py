"""Shared file selection and identity rules for local slide consumers."""
import os
from pathlib import Path
from stat import S_ISREG


RASTERS = ('.jpg','.jpeg','.png','.bmp','.webp')
ISYNTAX = '.isyntax'
OPENSLIDE = ('.svs','.mrxs','.ndpi','.scn','.tif','.tiff','.bif','.vms','.vmu','.svslide')
EXTENSIONS = RASTERS + OPENSLIDE + (ISYNTAX,)


def resolve_path(path):
    value = str(path or '').strip().strip('"')
    if not value:
        raise ValueError('Enter a file or folder path.')
    return Path(value).expanduser().resolve()


def path_key(path):
    """Match Windows case aliases while preserving distinct names on Linux."""
    value = str(path)
    return value.casefold() if os.name == 'nt' else value


def primary_signature(path):
    stat = path.stat()
    return [stat.st_size, stat.st_mtime_ns]


def source_signature(path):
    """Return a JSON-stable signature compatible with existing registrations."""
    source = Path(path)
    stamp = primary_signature(source)
    if source.suffix.lower() == '.mrxs':
        folder = source.with_suffix('')
        if not folder.is_dir():
            raise FileNotFoundError('Mirax requires its same-named sibling folder of .dat files')
        companions = []
        for f in folder.rglob('*'):
            stat = f.stat()
            if S_ISREG(stat.st_mode):
                companions.append([str(f.relative_to(folder)), stat.st_size, stat.st_mtime_ns])
        stamp.append(sorted(companions))
    return stamp


def source_digest(slide):
    from .protocol import digest
    return digest(source_signature(slide.path)) if slide.path else None
