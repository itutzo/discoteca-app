# -*- coding: utf-8 -*-
"""Prova tancada de les caràtules no quadrades (27/12/2026, Matthew Good Band «Underdogs»: la caràtula de l'edició
en casset de Discogs, escanejada de costat, sortia girada a la fitxa). Fonts falses, dades a una carpeta temporal;
no toca ni les dades ni el NAS ni internet. Comprova que:
  1. d'entre les imatges de les fonts es tria la primera quadrada, encara que n'hi hagi una de no quadrada abans;
  2. si l'edició només en té de no quadrades, es busca a la versió principal de Discogs;
  3. si cap no és quadrada, la no quadrada queda com a reserva (millor que cap);
  4. la revisió de les caràtules ja posades canvia les no quadrades del programa per una de quadrada, no toca les
     quadrades, ni les posades a mà, i cada caràtula es mira un sol cop.
Ús: python prova_caratules.py <carpeta del codi>   (totes les línies han de dir OK)"""
import sys, os, io, struct, tempfile
sys.path.insert(0, sys.argv[1])
import comu
tmp = tempfile.mkdtemp(prefix='caratules_')
comu.DADES, comu.CARATULES, comu.COPIES, comu.REGISTRE = tmp, tmp, os.path.join(tmp, 'c'), os.path.join(tmp, 'r.txt')
os.makedirs(comu.COPIES)
comu.MB_ESTAT = os.path.join(tmp, 'musicbrainz.json')
comu.nas_connectat = lambda *a, **k: False
import fonts
import completar as C


def jpg(w, h, marca=b''):
    """Un JPEG mínim amb la mida a la capçalera (SOF0), com els de veritat."""
    sof = b'\xff\xc0' + struct.pack('>HBHHB', 11, 8, h, w, 1) + b'\x01\x11\x00'
    return b'\xff\xd8\xff\xe0' + struct.pack('>H', 16) + b'JFIF\0' + b'\0' * 9 + sof + b'\xff\xda' + marca


IMG = {'https://dg/casset.jpg': jpg(375, 599, b'casset'), 'https://dg/darrere.jpg': jpg(600, 375, b'darrere'),
       'https://dg/cd.jpg': jpg(600, 600, b'cd'), 'https://dg/master.jpg': jpg(500, 520, b'master'),
       'https://dg/casset2.jpg': jpg(380, 600, b'casset2')}
fonts.descarrega = lambda url: IMG.get(url)
C.DG.caratules_master = lambda mid: ['https://dg/master.jpg'] if mid == 7 else []
REL = {1: {'caratules': ['https://dg/casset.jpg', 'https://dg/cd.jpg'], 'master_id': 7},
       2: {'caratules': ['https://dg/casset.jpg'], 'master_id': 7},
       3: {'caratules': ['https://dg/casset2.jpg'], 'master_id': None}}
C.DG.release = lambda rid: REL.get(rid)
C.caratula_apple = lambda *a, **k: False
mal = 0


def ok(cond, txt):
    global mal
    print(('OK   ' if cond else 'MAL  ') + txt)
    mal += not cond


ok(comu.mida_jpeg(IMG['https://dg/casset.jpg']) == (375, 599), '0. la mida es llegeix de la capçalera del JPEG')
b, res, mot, n = C.tria_caratula(['https://dg/casset.jpg', 'https://dg/cd.jpg'], 7)
ok(b and b.endswith(b'cd'), "1. la quadrada de l'edició, encara que la de casset vagi primer")
b, res, mot, n = C.tria_caratula(['https://dg/casset.jpg', 'https://dg/darrere.jpg'], 7)
ok(b and b.endswith(b'master'), '2. sense cap de quadrada a l\'edició: la de la versió principal')
b, res, mot, n = C.tria_caratula(['https://dg/casset2.jpg'], None)
ok(not b and res and res.endswith(b'casset2'), '3. cap de quadrada: la no quadrada queda de reserva')
b, res, mot, n = C.tria_caratula(['https://dg/no-hi-es.jpg', 'https://dg/cd.jpg'], None)
ok(b and b.endswith(b'cd') and len(mot) == 1, "3b. una que no es baixa no impedeix triar la següent")

# 4. revisió de les ja posades
discs = [
    {'id': 'g1', 'artista': 'a', 'titol': 'Underdogs', 'caratula': True, 'cv': 1798372763, 'auto': ['caratula'], 'discogs_release': 1},
    {'id': 'g2', 'artista': 'a', 'titol': 'Quadrat', 'caratula': True, 'cv': 1798372763, 'auto': ['caratula'], 'discogs_release': 1},
    {'id': 'g3', 'artista': 'a', 'titol': 'A mà', 'caratula': True, 'cv': 1798372763123, 'auto': ['caratula'], 'discogs_release': 1},
    {'id': 'g4', 'artista': 'a', 'titol': 'Meva', 'caratula': True, 'cv': 1798372763, 'auto': [], 'discogs_release': 1},
    {'id': 'g5', 'artista': 'a', 'titol': 'Sense quadrada', 'caratula': True, 'cv': 1798372763, 'auto': ['caratula'], 'discogs_release': 3},
]
for d, img in zip(discs, ['casset', 'cd', 'casset', 'casset', 'casset2']):
    with open(os.path.join(tmp, d['id'] + '.jpg'), 'wb') as f:
        f.write(IMG[f'https://dg/{img}.jpg'])
comu.desa('discs.json', discs)
comu.desa('artistes.json', {'a': 'Matthew Good Band'})
n = C.revisa_caratules_girades(100)
D = {d['id']: d for d in comu.llegeix('discs.json', [])}
llegeix = lambda i: open(os.path.join(tmp, i + '.jpg'), 'rb').read()
ok(n == 1 and llegeix('g1').endswith(b'cd') and D['g1']['cv'] != 1798372763, '4a. la de casset del programa passa a la portada quadrada')
ok(llegeix('g2').endswith(b'cd') and D['g2'].get('cv_q') == D['g2']['cv'], '4b. la quadrada no es toca i queda mirada')
ok(llegeix('g3').endswith(b'casset') and D['g3']['cv'] == 1798372763123, '4c. la posada a mà des de la pàgina no es toca')
ok(llegeix('g4').endswith(b'casset'), '4d. la que no és del programa no es toca')
ok(llegeix('g5').endswith(b'casset2') and D['g5'].get('cv_qr'), '4e. sense cap de quadrada, es queda la que hi ha (es torna a provar al cap de 90 dies)')
crides = []
C.DG.release = lambda rid: crides.append(rid) or REL.get(rid)
C.revisa_caratules_girades(100)
ok(not crides, '4f. la passada següent no torna a preguntar a Discogs per les ja mirades')
C.revisa_caratules_girades(1, 'g5')
ok(crides == [3], '4g. «Completa aquest disc» la torna a mirar sempre')
print('\nTot OK' if not mal else f'\n{mal} MALAMENT')
