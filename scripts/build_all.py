#!/usr/bin/env python3
"""Generate search index from member JSON. Preserve every distinct performance entry."""
import json
import re
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'assets' / 'data'
OUTPUT = DATA / 'all.json'
FILES = ('original.json', 'cover.json', 'collabo.json', 'playlist.json', 'mashup.json', 'concerts.json', 'medley.json')



def read_entries(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)

    except json.JSONDecodeError as e:
        print(f"❌ JSON 문법 오류: {path}", flush=True)
        print(
            f"   위치: {e.lineno}번째 줄, {e.colno}번째 문자",
            flush=True
        )
        print(f"   원인: {e.msg}", flush=True)
        raise

    if isinstance(data, list):
        return data

    return []

                

def build():
    results = []
    # Source path and item position define a performance, NOT title/artist.
    for folder in sorted(p for p in DATA.iterdir() if p.is_dir()):
        for filename in FILES:
            path = folder / filename
            if not path.is_file():
                continue
            category = path.stem
            for i, entry in enumerate(read_entries(path)):
                if not isinstance(entry, dict):
                    continue

                def add(song, location):
                    if not isinstance(song, dict) or not str(song.get('title') or '').strip():
                        return
                    record = dict(song)
                    record['_source'] = {
                        'member': folder.name,
                        'category': category,
                        'file': str(path.relative_to(ROOT)).replace('\\', '/'),
                        'location': location,
                    }
                    results.append(record)

                if category in ('original', 'cover', 'collabo'):
                    add(entry, [i])
                elif category == 'concerts':
                    for j, part in enumerate(entry.get('parts') or []):
                        if not isinstance(part, dict):
                            continue
                        for k, song in enumerate(part.get('songs') or []):
                            add(song, [i, j, k])
                else:
                    key = 'tracks' if category == 'mashup' else 'songs'
                    for j, song in enumerate(entry.get(key) or []):
                        add(song, [i, j])

    OUTPUT.write_text(json.dumps(results, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'Generated {OUTPUT}: {len(results)} entries (including distinct covers and categories)')


def list_at(value, path):
    if not isinstance(value, list):
        raise ValueError(f'{path}: expected an array')
    return value


def validate_member_list(path, entries, song_ids):
    def check_ids(ids):
        for song_id in list_at(ids, path):
            if not isinstance(song_id, str) or song_id not in song_ids:
                raise ValueError(f'{path}: unknown song ID {song_id!r}')

    def group(value, title_key, entries_key):
        if not isinstance(value, dict) or not isinstance(value.get(title_key), str):
            raise ValueError(f'{path}: expected {title_key}')
        return list_at(value.get(entries_key), path)

    group_keys = {
        'mashup_ID.json': ('mashupTitle', 'tracks'),
        'playlist_ID.json': ('playlistTitle', 'songs'),
        'medley_ID.json': ('MedleyTitle', 'songs'),
    }
    if path.name == 'concerts_ID.json':
        for concert in entries:
            for part in group(concert, 'concertTitle', 'parts'):
                check_ids(group(part, 'partTitle', 'songs'))
    elif path.name in group_keys:
        for entry in entries:
            check_ids(group(entry, *group_keys[path.name]))
    else:
        check_ids(entries)


def write_catalog_metadata():
    member_paths = sorted(DATA.glob('*/*_ID.json'), key=lambda path: path.as_posix())
    if not member_paths:
        raise ValueError('No member ID lists found')
    archive_path = DATA / 'archive.json'
    hashes = {}

    def read(path):
        contents = path.read_bytes()
        hashes[path.relative_to(ROOT).as_posix()] = {'sha256': sha256(contents).hexdigest()}
        return list_at(json.loads(contents.decode('utf-8')), path)

    song_ids = set()
    for song in read(archive_path):
        fields = ('song_ID', 'title', 'originalArtist')
        if not isinstance(song, dict) or any(not isinstance(song.get(key), str) for key in fields):
            raise ValueError(f'{archive_path}: expected string fields {fields}')
        song_id = song['song_ID']
        if not song_id.strip() or not song['title'].strip() or song_id in song_ids:
            raise ValueError(f'{archive_path}: empty title or invalid/duplicate ID {song_id!r}')
        song_ids.add(song_id)
    if not song_ids:
        raise ValueError(f'{archive_path}: empty archive')

    for path in member_paths:
        if not re.fullmatch(r'[a-zA-Z0-9]+/[a-zA-Z0-9]+_ID\.json', path.relative_to(DATA).as_posix()):
            raise ValueError(f'{path}: invalid member list path')
        validate_member_list(path, read(path), song_ids)

    meta_path = DATA / 'meta.json'
    previous = json.loads(meta_path.read_text(encoding='utf-8')) if meta_path.exists() else {}
    if previous.get('files') == hashes:
        metadata = previous
    else:
        metadata = {
            'dataVersion': previous.get('dataVersion', 1) + 1,
            'updatedAt': datetime.now(timezone.utc).isoformat(timespec='seconds'),
            'files': hashes,
        }

    outputs = {
        meta_path: metadata,
        DATA / 'catalog.json': {
            'version': metadata['dataVersion'],
            'files': [path.relative_to(DATA).as_posix() for path in member_paths],
        },
    }
    for path, payload in outputs.items():
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                        encoding='utf-8', newline='\n')


if __name__ == '__main__':
    write_catalog_metadata()
    build()
