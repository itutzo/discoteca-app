# -*- coding: utf-8 -*-
"""Prova tancada (28/12/2026): un disc incomplet descarregat de nou sencer substitueix la carpeta vella. NAS fals en
una carpeta temporal; no toca dades, el NAS de debò ni internet.
Ús: python prova_substitueix.py <carpeta del codi>   (totes les línies han de dir OK)
    python prova_substitueix.py <carpeta del codi> <carpeta dades> <carpeta NAS>   (simulació amb les dades reals:
    llista què es substituiria ara, sense moure res ni desar res)"""
import sys, os, tempfile
sys.path.insert(0, sys.argv[1])
import comu
tmp = tempfile.mkdtemp(prefix='substitueix_')
comu.DADES, comu.CARATULES, comu.COPIES, comu.REGISTRE = tmp, tmp, os.path.join(tmp, 'c'), os.path.join(tmp, 'r.txt')
os.makedirs(comu.COPIES)
import completar as C
mal = 0
if len(sys.argv) > 3:
    import json, shutil
    for a in ('discs.json', 'artistes.json', 'ignorats.json'):
        shutil.copy2(os.path.join(sys.argv[2], a), os.path.join(tmp, a))
    nas_real = sys.argv[3]
    moguts = []
    C.os.rename = lambda a, b: moguts.append(a)          # no es mou res
    C.os.makedirs = lambda *a, **k: None
    C.desa = lambda *a, **k: None                          # no es desa res
    discs = C.llegeix('discs.json', [])
    mtimes = {e.name: e.stat().st_mtime for e in os.scandir(nas_real) if e.is_dir()}
    informe = []
    n = C.substitueix_incomplets(discs, nas_real, mtimes, informe)
    print(f'Simulació: {n} discos incomplets es substituirien; {len(moguts)} carpetes anirien a la paperera')
    for x in informe:
        print('  ' + x)
    sys.exit(0)


def comprova(cond, text):
    global mal
    print(('OK   ' if cond else 'MAL  ') + text)
    mal += 0 if cond else 1


nas = os.path.join(tmp, 'nas')


def carpeta(nom, arxius):
    os.makedirs(os.path.join(nas, nom), exist_ok=True)
    for a in arxius:
        open(os.path.join(nas, nom, a), 'wb').close()


T10 = ['Alpha Song', 'Bravo Song', 'Charlie Song', 'Delta Song', 'Echo Song', 'Foxtrot Song', 'Golf Song', 'Hotel Song', 'India Song', 'Juliet Song']
f = {'Discogs': 'https://www.discogs.com/release/111'}
T = lambda c: C.temes_de_noms(C.arxius_de(os.path.join(nas, c)))
# 1) fitxa vella amb 7 de 10 temes; la nova, sencera, sense fitxa (ignorada després d'ajuntar les fitxes)
carpeta('Grup U - 1999 - Disc U', ['Grup U - Disc U - %02d - %s.mp3' % (i + 1, t) for i, t in enumerate(T10) if i not in (1, 4, 8)])
carpeta('Disc U (1999) [FLAC]', ['%02d - %s.flac' % (i + 1, t) for i, t in enumerate(T10)])
# 2) fitxa vella 5 de 10; la nova té fitxa pròpia, la mateixa edició de Discogs
carpeta('Grup D - 2005 - Disc D', ['Grup D - Disc D - %02d - %s.mp3' % (i + 1, t) for i, t in enumerate(T10[:5])])
carpeta('Grup D - Disc D', ['Grup D - Disc D - %02d - %s.mp3' % (i + 1, t) for i, t in enumerate(T10)])
# 3) la nova no porta un tema de la vella: no es toca
carpeta('Grup E - 2001 - Disc E', ['Grup E - Disc E - %02d - %s.mp3' % (i + 1, t) for i, t in enumerate(T10[:6] + ['Bonus Rarity'])])
carpeta('Disc E (2001)', ['%02d %s.mp3' % (i + 1, t) for i, t in enumerate(T10)])
# 4) un altre disc del grup amb tots els temes (un recopilatori) però sense els que falten: no es toca
carpeta('Grup F - 2002 - Disc F', ['Grup F - Disc F - %02d - %s.mp3' % (i + 1, t) for i, t in enumerate(T10[:4])])
carpeta('Grup F - 2010 - Best Of', ['Grup F - Best Of - %02d - %s.mp3' % (i + 1, t) for i, t in enumerate(T10[:4] + ['Zulu', 'Yankee', 'Xray'])])
# 5) una còpia igual de petita: no és la descàrrega nova
carpeta('Grup G - 2003 - Disc G', ['Grup G - Disc G - %02d - %s.mp3' % (i + 1, t) for i, t in enumerate(T10[:6])])
carpeta('Disc G (copia)', ['%02d %s.mp3' % (i + 1, t) for i, t in enumerate(T10[:6])])
C.desa('artistes.json', {'1': 'Grup U', '2': 'Grup D', '3': 'Grup E', '4': 'Grup F', '5': 'Grup G'})
C.desa('ignorats.json', {'artistes': [], 'discos': [], 'carpetes': ['Disc U (1999) [FLAC]']})
discs = [
    {'id': '652', 'artista': '1', 'titol': 'Disc U', 'carpeta': 'Grup U - 1999 - Disc U', 'fonts': f, 'temes': T('Grup U - 1999 - Disc U'),
     'falten': ['Bravo Song', 'Echo Song', 'India Song'], 'classificacio': '8.5', 'suport': 'mp3, cd', 'auto': ['temes', 'bitrate', 'suport'],
     'bitrate': '192', 'br': 3, 'nas_m': 1, 'fmt_m': 1},
    {'id': 'd1', 'artista': '2', 'titol': 'Disc D', 'carpeta': 'Grup D - 2005 - Disc D', 'fonts': {'Discogs': 'https://www.discogs.com/release/222'},
     'temes': T('Grup D - 2005 - Disc D'), 'notes': 'meva'},
    {'id': 'nasd2', 'artista': '2', 'titol': 'Disc D', 'carpeta': 'Grup D - Disc D', 'fonts': {'Discogs': 'https://www.discogs.com/release/222'},
     'temes': T('Grup D - Disc D'), 'estat': 'pendent'},
    {'id': 'e1', 'artista': '3', 'titol': 'Disc E', 'carpeta': 'Grup E - 2001 - Disc E', 'fonts': f, 'temes': T('Grup E - 2001 - Disc E'),
     'falten': T10[6:]},
    {'id': 'f1', 'artista': '4', 'titol': 'Disc F', 'carpeta': 'Grup F - 2002 - Disc F', 'fonts': f, 'temes': T('Grup F - 2002 - Disc F'),
     'falten': T10[4:]},
    {'id': 'f2', 'artista': '4', 'titol': 'Best Of', 'carpeta': 'Grup F - 2010 - Best Of', 'fonts': {'Discogs': 'x'}, 'temes': T('Grup F - 2010 - Best Of')},
    {'id': 'g1', 'artista': '5', 'titol': 'Disc G', 'carpeta': 'Grup G - 2003 - Disc G', 'fonts': f, 'temes': T('Grup G - 2003 - Disc G'),
     'falten': T10[6:]},
]
mtimes = {e.name: e.stat().st_mtime for e in os.scandir(nas) if e.is_dir()}
informe = []
n = C.substitueix_incomplets(discs, nas, mtimes, informe)
pap = os.path.join(nas, f'.Paperera duplicats {C.AVUI}')
ids = {d['id']: d for d in discs}
u = ids['652']
comprova(os.path.isdir(os.path.join(pap, 'Grup U - 1999 - Disc U')) and not os.path.exists(os.path.join(nas, 'Grup U - 1999 - Disc U')),
         'Disc U: la carpeta vella (7 temes) va a la paperera de duplicats')
comprova(u['carpeta'] == 'Disc U (1999) [FLAC]' and u.get('classificacio') == '8.5' and 'cd' in C.suports(u)
         and 'falten' not in u and 'bitrate' not in u and u.get('rellegeix') and u.get('reintenta'),
         'Disc U: la fitxa vella (nota i CD) passa a la carpeta nova; temes, bitrate i cançons que falten es tornen a calcular')
comprova('Disc U (1999) [FLAC]' not in C.llegeix('ignorats.json', {}).get('carpetes', []), 'Disc U: la carpeta nova ja no és ignorada')
comprova(os.path.isdir(os.path.join(pap, 'Grup D - 2005 - Disc D')) and 'nasd2' not in ids and ids['d1']['carpeta'] == 'Grup D - Disc D'
         and ids['d1'].get('notes') == 'meva', 'Disc D (mateixa edició de Discogs): una sola fitxa, amb les teves notes, a la carpeta nova')
comprova(os.path.isdir(os.path.join(nas, 'Grup E - 2001 - Disc E')) and ids['e1']['carpeta'] == 'Grup E - 2001 - Disc E',
         'Disc E: la vella té un tema que la nova no té: no es toca')
comprova(os.path.isdir(os.path.join(nas, 'Grup F - 2002 - Disc F')) and 'f2' in ids, 'Disc F: un recopilatori del grup no substitueix el disc')
comprova(os.path.isdir(os.path.join(nas, 'Grup G - 2003 - Disc G')) and os.path.isdir(os.path.join(nas, 'Disc G (copia)')),
         'Disc G: una còpia igual de petita no és la descàrrega nova (no es toca aquí)')
comprova(n == 2, f'dos canvis ({n})')
reg = open(os.path.join(tmp, f'duplicats_moguts_{C.AVUI}.txt'), encoding='utf-8').read()
comprova(reg.count('disc incomplet substituït') == 2, 'registre a duplicats_moguts_<data>.txt')
print('\n' + ('TOT OK' if not mal else f'{mal} MAL'))
sys.exit(1 if mal else 0)
