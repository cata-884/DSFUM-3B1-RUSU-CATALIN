"""File manager interactiv pentru cardul microSD de pe Arduino.
Pornire: python fm.py [COM7] [baud]"""
import cmd
import os
import posixpath
import shlex
import sys
import time

from arduino_link import Link, LinkError
from images import to_rgb565, W, H


def confirm(q):
    return input(f'{q} [d/N] ').strip().lower() in ('d', 'da', 'y', 'yes')


def progress(label):
    start = last = time.time()

    def cb(done, total):
        nonlocal last
        now = time.time()
        if done < total and now - last < 0.25:
            return
        last = now
        kbs = done / 1024 / max(now - start, 1e-3)
        print(f'\r{label}  {done * 100 // total:3d}%  {kbs:5.1f} KB/s', end='' if done < total else '\n', flush=True)
    return cb


class FM(cmd.Cmd):
    intro = 'File manager microSD. Scrie "help" pentru comenzi.'

    def __init__(self, link):
        super().__init__()
        self.link, self.cwd = link, '/'

    @property
    def prompt(self):
        return f'sd:{self.cwd}> '

    def abs(self, p):
        return '/' + posixpath.normpath(posixpath.join(self.cwd, p)).lstrip('/') if p else self.cwd

    def stat(self, p):
        """None daca nu exista, altfel (este_folder, dimensiune)."""
        if p == '/':
            return True, 0
        parent, name = posixpath.split(p)
        try:
            return next(((d, s) for n, d, s in self.link.ls(parent) if n.lower() == name.lower()), None)
        except LinkError:
            return None

    def walk(self, p):
        """Tot arborele de sub p, parintii inaintea copiilor: [(cale, este_folder)]."""
        out = []
        for name, is_dir, _ in self.link.ls(p):
            out.append((posixpath.join(p, name), is_dir))
            if is_dir:
                out += self.walk(out[-1][0])
        return out

    def dest_for(self, dest, src):
        """Ca la cp: daca destinatia e un folder existent, punem sursa in el."""
        st = self.stat(dest)
        return posixpath.join(dest, posixpath.basename(src.replace('\\', '/'))) if st and st[0] else dest

    def make_room(self, dest):
        """Cere confirmare si sterge fisierul existent. False = renuntam."""
        st = self.stat(dest)
        if st and st[0]:
            raise LinkError(f'destinatia e un folder existent: {dest}')
        if st and not confirm(f'{dest} exista. Suprascriu?'):
            return False
        if st:
            self.link.op('RM', dest)
        return True

    def args(self, line, n_min, n_max, usage):
        a = [x.strip('"\'') for x in shlex.split(line, posix=False)]
        flags = {x for x in a if x.startswith('-') and len(x) > 1}
        a = [x for x in a if x not in flags]
        if not n_min <= len(a) <= n_max:
            raise LinkError(f'utilizare: {usage}')
        return a, flags

    def precmd(self, line):
        return line.lstrip('﻿')  # BOM-ul pus de PowerShell cand trimiti comenzi pe stdin

    def onecmd(self, line):
        try:
            return super().onecmd(line)
        except LinkError as e:
            print(f'Eroare: {e}')
        except OSError as e:
            print(f'Eroare locala: {e}')
        except KeyboardInterrupt:  # placa abandoneaza singura transferul dupa 2 s fara date
            print('\nIntrerupt. Astept resincronizarea cu placa...')
            time.sleep(2.5)
            self.link.s.reset_input_buffer()

    def emptyline(self):
        pass

    def do_ls(self, line):
        """ls [cale] - listeaza un folder de pe card"""
        a, _ = self.args(line, 0, 1, 'ls [cale]')
        for name, is_dir, size in self.link.ls(self.abs(a[0] if a else '')):
            print(f'{"<DIR>":>10}  {name}/' if is_dir else f'{size:>10}  {name}')

    def do_cd(self, line):
        """cd <cale> - schimba folderul curent"""
        a, _ = self.args(line, 1, 1, 'cd <cale>')
        p = self.abs(a[0])
        st = self.stat(p)
        if not st or not st[0]:
            raise LinkError(f'nu e folder: {p}')
        self.cwd = p

    def do_pwd(self, line):
        """pwd - afiseaza folderul curent"""
        print(self.cwd)

    def do_mkdir(self, line):
        """mkdir <cale> - creeaza un folder"""
        self.link.op('MKDIR', self.abs(self.args(line, 1, 1, 'mkdir <cale>')[0][0]))

    def do_touch(self, line):
        """touch <cale> - creeaza un fisier gol"""
        self.link.op('TOUCH', self.abs(self.args(line, 1, 1, 'touch <cale>')[0][0]))

    def do_rm(self, line):
        """rm [-r] <cale> - sterge un fisier (cu -r: si foldere, recursiv)"""
        a, f = self.args(line, 1, 1, 'rm [-r] <cale>')
        p = self.abs(a[0])
        st = self.stat(p)
        if not st:
            raise LinkError(f'nu exista: {p}')
        if not st[0]:
            self.link.op('RM', p)
            return
        if '-r' not in f:
            raise LinkError(f'{p} e folder: foloseste rm -r sau rmdir')
        if p != '/' and confirm(f'Sterg recursiv {p}?'):
            for q, is_dir in reversed([(p, True)] + self.walk(p)):
                print(('rmdir ' if is_dir else 'rm ') + q)
                self.link.op('RMDIR' if is_dir else 'RM', q)

    def do_rmdir(self, line):
        """rmdir [-r] <cale> - sterge un folder gol (cu -r: si continutul)"""
        a, f = self.args(line, 1, 1, 'rmdir [-r] <cale>')
        if '-r' in f:
            self.do_rm('-r ' + a[0])
        else:
            self.link.op('RMDIR', self.abs(a[0]))

    def do_mv(self, line):
        """mv <sursa> <dest> - redenumeste/muta un fisier sau folder"""
        a, _ = self.args(line, 2, 2, 'mv <sursa> <dest>')
        src = self.abs(a[0])
        dest = self.dest_for(self.abs(a[1]), src)
        if self.make_room(dest):
            self.link.op('MV', src, dest)

    def do_cp(self, line):
        """cp [-r] <sursa> <dest> - copiaza pe card (cu -r: foldere)"""
        a, f = self.args(line, 2, 2, 'cp [-r] <sursa> <dest>')
        src = self.abs(a[0])
        st = self.stat(src)
        if not st:
            raise LinkError(f'nu exista: {src}')
        dest = self.dest_for(self.abs(a[1]), src)
        if not st[0]:
            if self.make_room(dest):
                self.link.op('CP', src, dest, timeout=600)
            return
        if '-r' not in f:
            raise LinkError(f'{src} e folder: foloseste cp -r')
        if (dest + '/').startswith(src + '/'):
            raise LinkError('nu pot copia un folder in el insusi')
        if self.stat(dest):
            raise LinkError(f'destinatia exista deja: {dest}')
        for q, is_dir in [(src, True)] + self.walk(src):
            target = dest + q[len(src):]
            print(('mkdir ' if is_dir else f'cp {q} -> ') + target)
            self.link.op('MKDIR', target) if is_dir else self.link.op('CP', q, target, timeout=600)

    def do_put(self, line):
        """put <local> [dest] - urca un fisier sau folder pe card"""
        a, _ = self.args(line, 1, 2, 'put <local> [dest]')
        local = os.path.normpath(a[0])
        if not os.path.exists(local):
            raise LinkError(f'nu exista local: {local}')
        dest = self.dest_for(self.abs(a[1] if len(a) > 1 else ''), local)
        files = [(local, dest)]
        if os.path.isdir(local):
            files = []
            for root, dirs, names in os.walk(local):
                rel = os.path.relpath(root, local)
                rdir = dest if rel == '.' else posixpath.join(dest, rel.replace('\\', '/'))
                if not self.stat(rdir):
                    self.link.op('MKDIR', rdir)
                files += [(os.path.join(root, n), posixpath.join(rdir, n)) for n in sorted(names)]
        for lp, rp in files:
            if self.make_room(rp):
                with open(lp, 'rb') as fh:
                    self.link.put(rp, fh.read(), progress(f'put {rp}'))

    def do_get(self, line):
        """get <remote> [local] - descarca un fisier sau folder de pe card"""
        a, _ = self.args(line, 1, 2, 'get <remote> [local]')
        remote = self.abs(a[0])
        st = self.stat(remote)
        if not st:
            raise LinkError(f'nu exista: {remote}')
        local = a[1] if len(a) > 1 else '.'
        if os.path.isdir(local):
            local = os.path.join(local, posixpath.basename(remote) or 'card')
        for q, is_dir in [(remote, st[0])] + (self.walk(remote) if st[0] else []):
            lp = os.path.join(local, *q[len(remote):].split('/'))
            if is_dir:
                os.makedirs(lp, exist_ok=True)
            elif not os.path.exists(lp) or confirm(f'{lp} exista local. Suprascriu?'):
                data = self.link.get(q, progress(f'get {q}'))
                with open(lp, 'wb') as fh:
                    fh.write(data)

    def do_show(self, line):
        """show <imagine locala | fisier .565 de pe card> - afiseaza pe ecran"""
        a, _ = self.args(line, 1, 1, 'show <imagine>')
        if not os.path.isfile(a[0]):
            self.link.op('SHOW', self.abs(a[0]), timeout=60)
            return
        stem, ext = os.path.splitext(os.path.basename(a[0]))
        if ext.lower() == '.565' and os.path.getsize(a[0]) == W * H * 2:
            with open(a[0], 'rb') as fh:
                data = fh.read()
        else:
            data = to_rgb565(a[0])
        dest = self.abs(stem + '.565')
        if self.make_room(dest):
            print('Transferul unei imagini dureaza ~31 s la 115200 baud.')
            self.link.put(dest, data, progress(f'put {dest}'))
            self.link.op('SHOW', dest, timeout=60)

    def do_info(self, line):
        """info - spatiul de pe card si RAM-ul liber pe Arduino"""
        print('Calculez spatiul liber (cateva secunde)...')
        i = self.link.info()
        print(f'Card: {i["total_mb"]} MB, liber {i["free_mb"]} MB. RAM liber Arduino: {i["ram"]} B')

    def do_status(self, line):
        """status <text> - scrie un mesaj pe ecran"""
        self.link.status(line)

    def do_exit(self, line):
        """exit - iesire"""
        return True

    do_EOF = do_exit


def main():
    try:
        link = Link(sys.argv[1] if len(sys.argv) > 1 else 'COM7', int(sys.argv[2]) if len(sys.argv) > 2 else 115200)
    except LinkError as e:
        sys.exit(f'Eroare: {e}')
    try:
        FM(link).cmdloop()
    finally:
        link.close()


if __name__ == '__main__':
    main()
