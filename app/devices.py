"""Geräteschlüssel verwalten:  python -m app.devices add <name> | list | remove <name>"""
import sys
import time

from .store import Store, db_path


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ('add', 'list', 'remove') or (argv[0] != 'list' and len(argv) != 2):
        print(__doc__)
        return 2
    path = db_path()
    if path == ':memory:':
        print('DATA_DIR ist nicht gesetzt, der Schlüssel würde nicht gespeichert.', file=sys.stderr)
        return 1
    st = Store(path)
    try:
        if argv[0] == 'add':
            key = st.device_add(argv[1])
            print(f'Schlüssel für «{argv[1]}» (wird nur dieses eine Mal angezeigt):\n{key}')
        elif argv[0] == 'remove':
            if not st.device_remove(argv[1]):
                print(f'Kein Gerät «{argv[1]}»', file=sys.stderr)
                return 1
            print(f'«{argv[1]}» ist gesperrt.')
        else:
            for d in st.devices():
                seen = time.strftime('%Y-%m-%d %H:%M', time.localtime(d['last_seen'])) if d['last_seen'] else 'noch nie'
                print(f"{d['name']:32} zuletzt gesehen: {seen}")
    except ValueError as e:
        print(e, file=sys.stderr)
        return 1
    finally:
        st.close()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
