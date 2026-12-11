"""Protocolul serial cu file manager-ul de pe Arduino (vezi README.md)."""
import time

import serial

CHUNK, ACK_TIMEOUT = 64, 2.0
CMD_TIMEOUT = 30  # MKDIR/PUT pe un card aproape plin cauta clustere libere prin FAT: secunde


class LinkError(Exception):
    pass


def check_path(p):
    if not p.startswith('/') or ' ' in p or len(p) > 45:  # 2 cai + comanda incap in linia de 100 B
        raise LinkError(f'cale invalida (trebuie absoluta, fara spatii, max 45 caractere): {p}')
    return p


class Link:
    def __init__(self, port='COM7', baud=115200):
        try:
            self.s = serial.Serial(port, baud, timeout=0.1)
        except serial.SerialException as e:
            raise LinkError(f'nu pot deschide {port} (e deschis in Serial Monitor?): {e}')
        end = time.time() + 5  # deschiderea portului reseteaza placa
        while time.time() < end:
            if self.s.readline().strip() == b'READY':
                self.ping()  # ecranul trece pe COM OK
                return
        self.s.close()
        raise LinkError('placa nu a trimis READY in 5 s (firmware-ul e urcat?)')

    def close(self):
        self.s.close()

    # Nu schimbam niciodata s.timeout: pe Windows asta reconfigureaza portul (SetCommState),
    # iar adaptorul USB-serial strica octetii aflati in tranzit. Termenele le tinem noi.
    def _read(self, n, timeout=ACK_TIMEOUT):
        end, out = time.time() + timeout, b''
        while len(out) < n and time.time() < end:
            out += self.s.read(n - len(out))
        return out

    def _line(self, timeout=CMD_TIMEOUT):
        end, raw = time.time() + timeout, b''
        while not raw.endswith(b'\n'):
            if time.time() > end:
                raise LinkError('timeout: placa nu raspunde')
            raw += self.s.readline()
        return raw.decode('ascii', 'replace').strip()

    def _finish(self, line=None, timeout=CMD_TIMEOUT):
        """Citeste linii pana la OK/ERR; intoarce liniile de date."""
        data = []
        while (line := line or self._line(timeout)) != 'OK':
            if line.startswith('ERR'):
                raise LinkError(line[4:] or 'eroare')
            data.append(line)
            line = None
        return data

    def _fail(self, first):
        """Un octet neasteptat in transfer e inceputul unei linii ERR."""
        if first:
            self._finish(first.decode('ascii', 'replace') + self._line())
        raise LinkError('timeout la transfer' if not first else 'raspuns neasteptat la transfer')

    def cmd(self, *parts, timeout=CMD_TIMEOUT):
        self.s.reset_input_buffer()
        self.s.write((' '.join(parts) + '\n').encode('ascii'))
        return self._finish(timeout=timeout)

    def op(self, name, *paths, timeout=CMD_TIMEOUT):
        """MKDIR, TOUCH, RM, RMDIR, MV, CP, SHOW: comenzi care primesc doar cai."""
        return self.cmd(name, *map(check_path, paths), timeout=timeout)

    def ping(self):
        self.cmd('PING')

    def info(self):  # freeClusterCount scaneaza tot FAT-ul: cateva secunde pe un card mare
        d = dict(l.split(' ', 1) for l in self.cmd('INFO', timeout=60))
        total, free = map(int, d['CARD'].split())
        return {'total_mb': total, 'free_mb': free, 'ram': int(d['RAM'])}

    def ls(self, path):
        """Lista de (nume, este_folder, dimensiune)."""
        out = []
        for l in self.op('LS', path):
            name, _, size = l[2:].rpartition(' ') if l[0] == 'F' else (l[2:], '', '0')
            out.append((name, l[0] == 'D', int(size)))
        return out

    def status(self, text):
        self.cmd('STATUS', text.encode('ascii', 'replace').decode()[:40])

    def put(self, path, data, progress=None):
        """Urca bytes. Chunk: [len][date][suma mod 256] -> A / N; dupa 3 N placa trimite ERR."""
        self.cmd('PUT', check_path(path), str(len(data)))  # OK imediat, apoi chunk-urile
        for i in range(0, len(data), CHUNK):
            c = data[i:i + CHUNK]
            frame, r = bytes([len(c)]) + c + bytes([sum(c) & 0xFF]), b'N'
            while r == b'N':
                self.s.write(frame)
                r = self._read(1)
            if r != b'A':
                self._fail(r)
            if progress:
                progress(i + len(c), len(data))
        self._finish()

    def get(self, path, progress=None):
        """Descarca un fisier si intoarce bytes."""
        self.s.reset_input_buffer()
        self.s.write(f'GET {check_path(path)}\n'.encode())
        first = self._line()
        if not first.startswith('SIZE '):
            self._finish(first)
            raise LinkError(f'raspuns neasteptat: {first}')
        total, out = int(first[5:]), bytearray()
        while len(out) < total:
            n = self._read(1)
            if not n or n[0] > CHUNK:
                self._fail(n)
            body = self._read(n[0] + 1)
            good = len(body) == n[0] + 1 and sum(body[:-1]) & 0xFF == body[-1]
            if good:
                out += body[:-1]
            else:
                time.sleep(0.05)
                self.s.reset_input_buffer()
            self.s.write(b'A' if good else b'N')
            if good and progress:
                progress(len(out), total)
        self._finish()
        return bytes(out)
