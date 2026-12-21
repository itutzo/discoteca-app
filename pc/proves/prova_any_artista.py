# -*- coding: utf-8 -*-
"""Prova tancada (21/12/2026, cas The Watchmen): una carpeta «(1994)  - In The Trees» no pot deixar l'any entre
parèntesis com a nom del grup. Fonts falses, dades en una carpeta temporal; no toca ni les dades ni el NAS ni internet.
Comprova que:
  1. el nom de la carpeta es llegeix amb l'any com a «sense artista» («(1994)», «[1989]», «1994»), però els grups que
     comencen amb parèntesis («(International) Noise Conspiracy») es queden igual;
  2. el guardià del format mai posa una carpeta «(1994) - 1994 - Títol»;
  3. un disc trobat a Discogs amb l'any com a artista passa a l'artista de Discogs («The Watchmen (2)» -> «The Watchmen»);
  4. les fitxes que ja tenen l'any com a artista es tornen a buscar i queden bé, i un artista escrit a mà no es toca.
Ús: python prova_any_artista.py <carpeta del codi>   (totes les línies han de dir OK)"""
import sys, os, tempfile
sys.path.insert(0, sys.argv[1])
import comu
tmp = tempfile.mkdtemp(prefix='anyartista_')
comu.DADES, comu.CARATULES, comu.COPIES, comu.REGISTRE = tmp, tmp, os.path.join(tmp, 'c'), os.path.join(tmp, 'r.txt')
os.makedirs(comu.COPIES)
comu.MB_ESTAT = os.path.join(tmp, 'musicbrainz.json')
comu.nas_connectat = lambda *a, **k: False
import fonts
import completar as C

TEMES = ['Brighter Day', 'Stereo', 'Any Day Now', 'Facing The Sun', 'Lifetime', 'Laughing Stock']


def dg_fals(art, titol, *a, **k):
    if C.NT(titol) != C.NT('In The Trees'):
        return None
    return {'id': 1, 'url': 'https://www.discogs.com/release/1100184', 'titol': 'In The Trees', 'artista': 'The Watchmen (2)',
            'segell': 'EMI', 'any': '1994', 'pais': 'Canada', 'generes': ['Rock'], 'estils': ['Alternative Rock'],
            'temes': [{'n': str(i + 1), 'titol': t, 'compositors': [], 'durada': '3:00'} for i, t in enumerate(TEMES)],
            'credits': []}


C.DG.cerca = dg_fals
C.DG.cerca_aprox = lambda *a, **k: None
C.DG.cerca_relacionat = lambda *a, **k: None
C.DG.artista_per_titol = lambda *a, **k: None
C.DG.cerca_per_temes = lambda *a, **k: None
C.DG.membres = lambda *a, **k: []
C.millor_edicio = lambda temes, dg: dg
fonts.musicbrainz = lambda *a, **k: None
fonts.descarrega = lambda url: None
C.caratula_apple = lambda d, *a, **k: False
C.recomana = lambda *a, **k: None
C.fonts_estil = lambda *a, **k: {}
C.bitrate_estimat = lambda *a, **k: None
C.corregeix_temes = lambda *a, **k: False
C.marca_falten = lambda *a, **k: None
C.time.sleep = lambda s: None
for nom in ('apple_identifica', 'identifica_apple'):
    if hasattr(C, nom):
        setattr(C, nom, lambda *a, **k: None)
import so
so.busca_per_temes = lambda *a, **k: None
so.busca_album = lambda *a, **k: None

mal = 0


def comprova(cond, text):
    global mal
    print(('OK    ' if cond else 'FALLA ') + text, flush=True)
    mal += 0 if cond else 1


# 1. lectura del nom de la carpeta
for c, art, any_, tit in [('(1994)  - In The Trees', '1994', '1994', 'In The Trees'),
                          ('[1989] - Magic Touch', '1989', '1989', 'Magic Touch'),
                          ('(1994) - 1994 - In The Trees', '1994', '1994', 'In The Trees'),
                          ('2009 - Cycle of Pain', '2009', '', 'Cycle of Pain'),
                          ('(International) Noise Conspiracy, The - 1999 - The First Conspiracy',
                           '(International) Noise Conspiracy, The', '1999', 'The First Conspiracy')]:
    r = C.parteix_carpeta(c)
    comprova(r == (art, any_, tit), f'carpeta «{c}» -> {r}')
comprova(C.sense_artista('(1994)  - In The Trees') == ('1994', 'In The Trees'), '«(1994)  - In The Trees» és una carpeta sense artista')
comprova(C.sense_artista('(1994) - 1994 - In The Trees') == ('1994', 'In The Trees'), '«(1994) - 1994 - In The Trees» és una carpeta sense artista')

# 2. el guardià no fa servir mai l'any com a artista
artistes = {'1': '(1994)', '2': '1994', '3': 'The Watchmen'}
for k in ('1', '2'):
    comprova(C.nom_esperat({'artista': k, 'any': '1994', 'titol': 'In The Trees'}, artistes) is None,
             f'el guardià no reanomena amb l\'artista «{artistes[k]}»')
comprova(C.nom_esperat({'artista': '3', 'any': '1994', 'titol': 'In The Trees'}, artistes) == 'Watchmen, The - 1994 - In The Trees',
         'amb l\'artista bo, la carpeta és «Watchmen, The - 1994 - In The Trees»')

# 3 i 4. fitxes ja creades amb l'any com a artista (una ja trobada a Discogs) i una amb l'artista escrit a mà
T = lambda: [[str(i + 1), t, '', '', 0, 0] for i, t in enumerate(TEMES)]
discs = [{'id': 'nas1', 'artista': '1', 'titol': 'In The Trees', 'any': '1994', 'carpeta': '(1994) - 1994 - In The Trees',
          'temes': T(), 'auto': ['titol', 'any', 'temes'], 'fonts': {'Discogs': 'https://www.discogs.com/release/1100184'}},
         {'id': 'nas2', 'artista': '2', 'titol': 'In The Trees', 'carpeta': '1994 - In The Trees', 'estat': 'pendent',
          'temes': T(), 'auto': ['titol', 'temes']},
         {'id': 'nas3', 'artista': '1', 'titol': 'In The Trees', 'carpeta': '(1994)  - In The Trees', 'temes': T(), 'auto': []}]
comu.desa('artistes.json', artistes)
comu.desa('discs.json', discs)
n = C.repara_artista_any()
comprova(n == 2, f'es tornen a buscar les 2 fitxes amb l\'any com a artista posat pel programa ({n})')
discs = comu.llegeix('discs.json', [])
artistes = comu.llegeix('artistes.json', {})
comprova(not discs[2].get('reintenta') and discs[2]['artista'] == '1', 'l\'artista escrit a mà no es toca')
comprova(C.repara_artista_any() == 0, 'la segona execució no hi torna (un cop cada 30 dies)')
for d in discs[:2]:
    C.completa(d, artistes, {})
    nom = artistes.get(str(d.get('artista')), '')
    comprova(nom == 'The Watchmen', f"{d['id']}: artista «{nom}» (ha de ser «The Watchmen»)")
    comprova(C.nom_esperat(d, artistes) == 'Watchmen, The - 1994 - In The Trees', f"{d['id']}: carpeta esperada «{C.nom_esperat(d, artistes)}»")

print('Tot bé' if not mal else f'{mal} FALLEN')
sys.exit(1 if mal else 0)
