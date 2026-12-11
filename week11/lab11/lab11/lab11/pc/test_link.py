"""Test automat pe placa reala. Lucreaza doar in /_test, pe care il creeaza si il sterge.
Rulare: python test_link.py [COM7] [baud]"""
import hashlib
import os
import sys
import time

from arduino_link import Link, LinkError

T = '/_test'


def refused(link, *args):
    try:
        link.op(*args)
    except LinkError:
        return
    raise AssertionError(f'{args} trebuia sa dea ERR')


def main():
    link = Link(sys.argv[1] if len(sys.argv) > 1 else 'COM7', int(sys.argv[2]) if len(sys.argv) > 2 else 115200)
    print('INFO', link.info())
    assert '_test' not in [n for n, _, _ in link.ls('/')], '/_test exista deja: sterge-l manual inainte de test'
    link.op('MKDIR', T)
    try:
        link.status('Test automat')
        link.op('TOUCH', T + '/gol.txt')
        refused(link, 'TOUCH', T + '/gol.txt')
        link.op('MKDIR', T + '/sub')
        refused(link, 'MKDIR', T + '/sub')
        refused(link, 'RM', T + '/sub')
        link.op('TOUCH', T + '/sub/x.txt')
        refused(link, 'MV', T + '/gol.txt', T + '/sub/x.txt')
        link.op('RM', T + '/sub/x.txt')
        link.op('MV', T + '/gol.txt', T + '/sub/mutat.txt')
        assert link.ls(T + '/sub') == [('mutat.txt', False, 0)], link.ls(T + '/sub')
        refused(link, 'RMDIR', T + '/sub')
        link.op('RM', T + '/sub/mutat.txt')
        link.op('RMDIR', T + '/sub')

        for size in (0, 1, 64, 65, 10 * 1024, 100 * 1024):
            data = os.urandom(size)
            t = time.time()
            link.put(f'{T}/f{size}.bin', data)
            up = time.time() - t
            t = time.time()
            back = link.get(f'{T}/f{size}.bin')
            down = time.time() - t
            ok = hashlib.sha256(back).digest() == hashlib.sha256(data).digest()
            print(f'{size:>7} B  up {up:5.1f}s  down {down:5.1f}s  hash {"OK" if ok else "DIFERIT"}')
            assert ok
        link.op('CP', f'{T}/f10240.bin', f'{T}/copie.bin')
        assert link.get(f'{T}/copie.bin') == link.get(f'{T}/f10240.bin')
        print('CP OK')
        print('RAM liber dupa teste:', link.info()['ram'])
    finally:
        for name, is_dir, _ in link.ls(T):
            link.op('RMDIR' if is_dir else 'RM', f'{T}/{name}')
        link.op('RMDIR', T)
        link.close()
    print('TOATE TESTELE AU TRECUT')


if __name__ == '__main__':
    main()
