# File manager microSD pe Arduino Uno

Gestionezi fișierele de pe card printr-un shell Python. Ecranul TFT afișează progresul operațiilor și imaginile de pe card.

## Cerințe

- Arduino Uno cu shield TFT MCUFRIEND de 2,4″, controler `0x5408` (SPFD5408).
- Card microSD de maximum 32 GB, formatat FAT16 sau FAT32.
- Arduino CLI și bibliotecile MCUFRIEND_kbv, Adafruit GFX și SdFat.

În `MCUFRIEND_kbv.cpp`, adaugă `INVERT_GS` în cazul `0x5408` ca să corectezi orientarea textului și dezactivează opțiunile `SUPPORT_` pentru controlerele nefolosite. În `SdFat/src/SdFatConfig.h`, setează `USE_FAT_FILE_FLAG_CONTIGUOUS` și `ENABLE_DEDICATED_SPI` la `0` ca firmware-ul să încapă în memoria flash. Reaplică modificările după actualizarea bibliotecilor.

## Pornire

Închide Serial Monitor și folosește portul plăcii în loc de `COM7`. Rulează comenzile din folderul cu acest README.

```sh
arduino-cli compile --fqbn arduino:avr:uno -u -p COM7 firmware
cd pc
python -m pip install pyserial pillow
python fm.py COM7
```

Pentru 250000 baud, adaugă `--build-property "build.extra_flags=-DBAUD=250000"` la comanda de compilare și pornește shell-ul cu `python fm.py COM7 250000`.

## Utilizare

- `help` listează comenzile, iar `help <comandă>` arată sintaxa.
- `put` și `get` transferă fișiere sau foldere între PC și card.
- `show poza.jpg` redimensionează imaginea la 320×240, păstrează proporțiile cu margini negre dacă e nevoie, salvează `poza.565` pe card și o afișează. Poți afișa direct și un fișier `.565` de pe card.
- Folosește căi fără spații pe card. Căile relative pornesc din folderul curent. Shell-ul cere confirmare la ștergerea recursivă și la suprascriere.

Din `pc`, rulează `python images.py` pentru verificarea conversiei sau `python test_link.py COM7` pentru testul pe placă. Testul creează și șterge folderul `/_test`.

## Protocol serial

Placa trimite `READY` după reset. Conexiunea folosește implicit 115200 baud, 8N1. Comenzile sunt linii ASCII, iar răspunsurile se termină cu `OK` sau `ERR <mesaj>`.

La `PUT`, placa trimite un `OK` înainte de transfer. La `GET`, trimite mai întâi `SIZE <octeți>`. Datele circulă în blocuri `[lungime 1–64][date][sumă mod 256]`, confirmate cu `A` sau respinse cu `N`.
