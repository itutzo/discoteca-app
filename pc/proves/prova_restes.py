# -*- coding: utf-8 -*-
"""Prova tancada (29/12/2026): carpetes sobrants. Una carpeta sense cançons (només la caràtula i la llista d'una
descàrrega) i el mateix disc copiat de nou amb més qualitat sense fitxa. NAS fals en una carpeta temporal; no toca
dades, el NAS de debò ni internet.
Ús: python prova_restes.py <carpeta del codi>   (totes les línies han de dir OK)"""
import sys, os, tempfile, time
sys.path.insert(0, sys.argv[1])
import comu
tmp = tempfile.mkdtemp(prefix='restes_')
comu.DADES, comu.CARATULES, comu.COPIES, comu.REGISTRE = tmp, tmp, os.path.join(tmp, 'c'), os.path.join(tmp, 'r.txt')
os.makedirs(comu.COPIES)
import completar as C
mal = 0


def comprova(cond, text):
    global mal
    print(('OK   ' if cond else 'MAL  ') + text)
    mal += 0 if cond else 1


nas = os.path.join(tmp, 'nas')
VELL = time.time() - 7200


def carpeta(nom, arxius, mida=10, vell=True):
    os.makedirs(os.path.join(nas, nom), exist_ok=True)
    for a in arxius:
        with open(os.path.join(nas, nom, a), 'wb') as f:
            f.write(b'x' * mida)
    if vell:
        os.utime(os.path.join(nas, nom), (VELL, VELL))


T = ['Loaded', 'Party Girl', 'So Fine', 'Red Sun Rising', 'Commit A Crime']
carpeta('Grup S - 2016 - Second Sun', ['Grup S - Second Sun - %02d - %s.mp3' % (i + 1, t) for i, t in enumerate(T)])
carpeta('GRUP S - SECOND SUN (2016)', ['Cover.jpg', 'Playlist.m3u'])
carpeta('Carpeta buida vella', [])
carpeta('Descarrega en curs', ['Cover.jpg'], vell=False)
carpeta('Amb un video', ['Cover.jpg', 'concert.mkv'])
carpeta('Grup T - 2001 - Amb fitxa sense arxius', ['Folder.jpg'])
carpeta('Grup C - 2007 - Disc C', ['Grup C - Disc C - %02d - %s.mp3' % (i + 1, t + ' Uno') for i, t in enumerate(T)], mida=100)
carpeta('Disc C', ['%02d %s.mp3' % (i + 1, t + ' Uno') for i, t in enumerate(T)] + ['Folder.jpg'], mida=200)
carpeta('Grup P - 2003 - Disc P', ['Grup P - Disc P - %02d - %s.mp3' % (i + 1, t + ' Dos') for i, t in enumerate(T)], mida=200)
carpeta('Disc P', ['%02d %s.mp3' % (i + 1, t + ' Dos') for i, t in enumerate(T)], mida=100)
carpeta('Grup R - 2004 - Disc R', ['Grup R - Disc R - %02d - %s.mp3' % (i + 1, t + ' Tres') for i, t in enumerate(T)], mida=100)
carpeta('Disc R', ['%02d %s.mp3' % (i + 1, t + ' Tres') for i, t in enumerate(T)], mida=200, vell=False)
C.desa('artistes.json', {'1': 'Grup S', '2': 'Grup C', '3': 'Grup P', '4': 'Grup T', '5': 'Grup R'})
C.desa('ignorats.json', {'artistes': [], 'discos': [], 'carpetes': []})
f = {'Discogs': 'https://www.discogs.com/release/1'}
TT = lambda c: C.temes_de_noms(C.arxius_de(os.path.join(nas, c)))
discs = [
    {'id': 's', 'artista': '1', 'titol': 'Second Sun', 'any': '2016', 'carpeta': 'Grup S - 2016 - Second Sun', 'fonts': f, 'temes': TT('Grup S - 2016 - Second Sun')},
    {'id': 'c', 'artista': '2', 'titol': 'Disc C', 'any': '2007', 'carpeta': 'Grup C - 2007 - Disc C', 'fonts': f, 'temes': TT('Grup C - 2007 - Disc C'), 'classificacio': '8'},
    {'id': 'p', 'artista': '3', 'titol': 'Disc P', 'any': '2003', 'carpeta': 'Grup P - 2003 - Disc P', 'fonts': f, 'temes': TT('Grup P - 2003 - Disc P')},
    {'id': 't', 'artista': '4', 'titol': 'Amb fitxa sense arxius', 'any': '2001', 'carpeta': 'Grup T - 2001 - Amb fitxa sense arxius', 'fonts': f, 'temes': []},
    {'id': 'r', 'artista': '5', 'titol': 'Disc R', 'any': '2004', 'carpeta': 'Grup R - 2004 - Disc R', 'fonts': f, 'temes': TT('Grup R - 2004 - Disc R')},
]
mtimes = {e.name: e.stat().st_mtime for e in os.scandir(nas) if e.is_dir()}
informe = []
n = C.treu_carpetes_buides(discs, nas, mtimes, informe)
pap = os.path.join(nas, f'.Paperera duplicats {C.AVUI}')
comprova(os.path.isdir(os.path.join(pap, 'GRUP S - SECOND SUN (2016)')) and os.path.isdir(os.path.join(nas, 'Grup S - 2016 - Second Sun')),
         'Carpeta amb només la caràtula i la llista: a la paperera de duplicats; el disc es queda')
comprova(os.path.isdir(os.path.join(pap, 'Carpeta buida vella')), 'Carpeta buida: a la paperera')
comprova(os.path.isdir(os.path.join(nas, 'Descarrega en curs')), 'Carpeta de fa menys d\'una hora (còpia en curs): no es toca')
comprova(os.path.isdir(os.path.join(nas, 'Amb un video')), 'Carpeta amb un altre tipus d\'arxiu (vídeo): no es toca')
comprova(os.path.isdir(os.path.join(nas, 'Grup T - 2001 - Amb fitxa sense arxius')), 'Carpeta d\'una fitxa: no es toca mai')
comprova(n == 2, f'dues carpetes sense cançons ({n})')
n = C.treu_carpetes_repetides(discs, nas, mtimes, informe)
ids = {d['id']: d for d in discs}
comprova(os.path.isdir(os.path.join(pap, 'Grup C - 2007 - Disc C')) and ids['c']['carpeta'] == 'Disc C' and ids['c'].get('classificacio') == '8',
         'Circus Diablo: el mateix disc sense fitxa amb més qualitat: es queda el de més qualitat i la fitxa (amb la nota) hi passa')
comprova(os.path.isdir(os.path.join(pap, 'Disc P')) and ids['p']['carpeta'] == 'Grup P - 2003 - Disc P',
         'El mateix disc sense fitxa amb menys qualitat: a la paperera; es queda el de la fitxa')
comprova(os.path.isdir(os.path.join(nas, 'Disc R')) and os.path.isdir(os.path.join(nas, 'Grup R - 2004 - Disc R')),
         'Carpeta sense fitxa acabada de copiar (menys de 10 minuts): encara no es toca')
comprova(n == 2, f'dues carpetes repetides ({n})')
reg = open(os.path.join(tmp, f'duplicats_moguts_{C.AVUI}.txt'), encoding='utf-8').read()
comprova(reg.count('carpeta sense cançons') == 2 and reg.count('carpeta repetida') == 2, 'registre a duplicats_moguts_<data>.txt')
print('\n' + ('TOT OK' if not mal else f'{mal} MAL'))
sys.exit(1 if mal else 0)
