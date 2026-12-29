# -*- coding: utf-8 -*-
"""Prova tancada (28/12/2026): (1) carpetes bessones (els mateixos arxius, nom i mida, que la carpeta d'una fitxa)
van a la paperera; (2) no es canvia cap nom si el Synology Drive està tancat. NAS i registre del Synology falsos en
una carpeta temporal; no toca dades, el NAS de debò ni internet.
Ús: python prova_bessones.py <carpeta del codi>   (totes les línies han de dir OK)"""
import sys, os, tempfile
sys.path.insert(0, sys.argv[1])
import comu
tmp = tempfile.mkdtemp(prefix='bessones_')
comu.DADES, comu.CARATULES, comu.COPIES, comu.REGISTRE = tmp, tmp, os.path.join(tmp, 'c'), os.path.join(tmp, 'r.txt')
os.makedirs(comu.COPIES)
import completar as C
mal = 0


def comprova(cond, text):
    global mal
    print(('OK   ' if cond else 'MAL  ') + text)
    mal += 0 if cond else 1


nas = os.path.join(tmp, 'nas')


def carpeta(nom, arxius, mida=100):
    os.makedirs(os.path.join(nas, nom), exist_ok=True)
    for i, a in enumerate(arxius):
        with open(os.path.join(nas, nom, a), 'wb') as f:
            f.write(b'x' * (mida + i))


A = ['Grup A - Disc A - %02d - Tema %d.mp3' % (i, i) for i in range(1, 12)]
# 1) carpeta de la fitxa i la mateixa amb el nom d'abans del canvi d'any (el Synology l'ha tornat a baixar)
carpeta('Grup A - 2004 - Disc A', A)
carpeta('Grup A - 2005 - Disc A', A)
# 2) mateixos noms, una mida diferent: no és una còpia exacta
B = ['Grup B - Disc B - %02d - Tema %d.mp3' % (i, i) for i in range(1, 9)]
carpeta('Grup B - 1990 - Disc B', B)
carpeta('Grup B - 1991 - Disc B', B, mida=101)
# 3) dues bessones sense fitxa
D = ['Grup D - Disc D - %02d - Tema %d.mp3' % (i, i) for i in range(1, 6)]
carpeta('Grup D - 2001 - Disc D', D)
carpeta('Grup D - 2002 - Disc D', D)
# 4) totes dues amb fitxa
E2 = ['Grup E - Disc E - %02d - Tema %d.mp3' % (i, i) for i in range(1, 6)]
carpeta('Grup E - 2001 - Disc E', E2)
carpeta('Grup E - 2002 - Disc E', E2)
# 4b) totes dues amb fitxa i la mateixa edició de Discogs (Buckcherry «Fifteen» 2005/2006): una sola fitxa, la de la nota
H = ['Grup H - Disc H - %02d - Cançó %d.mp3' % (i, i) for i in range(1, 7)]
carpeta('Grup H - 2005 - Disc H', H)
carpeta('Grup H - 2006 - Disc H', H)
# 5) només 2 arxius
F = ['Grup F - Single - 01 - Un.mp3', 'Grup F - Single - 02 - Dos.mp3']
carpeta('Grup F - 2010 - Single', F)
carpeta('Grup F - 2011 - Single', F)
# 6) disc doble amb subcarpetes, igual
for nom in ('Grup G - 1999 - Doble', 'Grup G - 2000 - Doble'):
    os.makedirs(os.path.join(nas, nom, 'CD1')); os.makedirs(os.path.join(nas, nom, 'CD2'))
    for cd in ('CD1', 'CD2'):
        for i in range(1, 4):
            with open(os.path.join(nas, nom, cd, '%02d - T%s%d.mp3' % (i, cd, i)), 'wb') as f:
                f.write(b'y' * (50 + i))
C.desa('ignorats.json', {'artistes': [], 'discos': [], 'carpetes': ['Grup A - 2005 - Disc A']})
discs = [{'id': 'a', 'carpeta': 'Grup A - 2004 - Disc A'}, {'id': 'b', 'carpeta': 'Grup B - 1990 - Disc B'},
         {'id': 'e1', 'carpeta': 'Grup E - 2001 - Disc E'}, {'id': 'e2', 'carpeta': 'Grup E - 2002 - Disc E'},
         {'id': 'h1', 'carpeta': 'Grup H - 2005 - Disc H', 'discogs_release': 11, 'titol': 'Disc H', 'temes': [[1, 'Cançó 1', '', '', 0, 0, 1]]},
         {'id': 'h2', 'carpeta': 'Grup H - 2006 - Disc H', 'discogs_release': 11, 'titol': 'Disc H', 'classificacio': '9', 'temes': [[1, 'Cançó 1', '', '', 0, 0, 0]]},
         {'id': 'f', 'carpeta': 'Grup F - 2010 - Single'}, {'id': 'g', 'carpeta': 'Grup G - 2000 - Doble'}]
mtimes = {e.name: e.stat().st_mtime for e in os.scandir(nas) if e.is_dir()}
informe = []
n = C.treu_carpetes_bessones(discs, nas, mtimes, informe)
pap = os.path.join(nas, f'.Paperera duplicats {C.AVUI}')
hi = lambda c: os.path.isdir(os.path.join(nas, c))
comprova(n == 3, f'3 carpetes bessones mogudes (n={n})')
comprova(not hi('Grup H - 2005 - Disc H') and hi('Grup H - 2006 - Disc H') and [d['id'] for d in discs if d['id'].startswith('h')] == ['h2'],
         'dues fitxes de la mateixa edició amb carpetes idèntiques: es queda la fitxa amb la nota i la seva carpeta')
comprova(next(d for d in discs if d['id'] == 'h2')['temes'][0][6] == 1, 'la ★ de la fitxa que marxa passa a la que es queda')
comprova(not hi('Grup A - 2005 - Disc A') and os.path.isdir(os.path.join(pap, 'Grup A - 2005 - Disc A')) and hi('Grup A - 2004 - Disc A'),
         'la còpia amb el nom vell va a la paperera i es queda la de la fitxa')
comprova('Grup A - 2005 - Disc A' not in C.llegeix('ignorats.json', {}).get('carpetes', []), 'treta d\'ignorats.carpetes')
comprova(hi('Grup B - 1991 - Disc B'), 'mida diferent: no es toca')
comprova(hi('Grup D - 2001 - Disc D') and hi('Grup D - 2002 - Disc D') and any('cap té fitxa' in x for x in informe),
         'cap amb fitxa: no es toca i va a l\'informe')
comprova(hi('Grup E - 2001 - Disc E') and hi('Grup E - 2002 - Disc E') and any('totes tenen fitxa' in x for x in informe),
         'totes dues amb fitxa: no es toca i va a l\'informe')
comprova(hi('Grup F - 2011 - Single'), 'menys de 3 arxius: no es toca')
comprova(not hi('Grup G - 1999 - Doble') and hi('Grup G - 2000 - Doble'), 'disc doble amb subcarpetes iguals: la còpia a la paperera')
comprova(os.path.exists(os.path.join(tmp, f'duplicats_moguts_{C.AVUI}.txt')), 'registre a duplicats_moguts_<data>.txt')

# --- el Synology Drive en marxa? -----------------------------------------------------------------------
syno = os.path.join(tmp, 'syno')
os.makedirs(os.path.join(syno, 'log'))
comu.SYNO = syno
lg = os.path.join(syno, 'log', 'daemon.log')
ENGEGA = f"2026-12-28T15:41:24 ({os.getpid()}:36380) [NOTE] main.cpp(502): ===== Synology Drive Client Daemon (build-17894, x64 build) is now running in the background =====\n"
FEINA = f"2026-12-28T15:51:14 ({os.getpid()}:23316) [INFO] download-remote-handler.cpp(1073): Worker (25598): Prepare placeholder\n"
PARA = ("2026-12-28T15:01:52 (38216:39756) [INFO] daemon-impl.cpp(849): unlink daemon\n"
        "2026-12-28T15:01:52 (38216:39756) [INFO] worker_mgr.cpp(57): WorkerManager: stop all worker\n"
        "2026-12-28T15:01:52 (38216:39756) [INFO] filter-db.cpp(142): FilterDB has been deinitialzed\n")
open(lg, 'w', encoding='utf-8').write(FEINA.replace('15:51', '14:57') + PARA)
comprova(comu.syno_en_marxa()[0] is False, 'Synology Drive tancat (registre acabat en «unlink daemon»): no es reanomena')
comu._nas.update(t=0, ok=True)
comprova(comu.nas_connectat(cache=0) is False, 'nas_connectat() diu que no amb el Synology Drive tancat')
open(lg, 'w', encoding='utf-8').write(PARA + ENGEGA + FEINA * 3)
comprova(comu.syno_en_marxa()[0] is True, 'Synology Drive tornat a obrir: sí que es pot reanomenar')
os.remove(lg)
comprova(comu.syno_en_marxa()[0] is True, 'sense registre del Synology (un altre PC): com abans')
# formata_tots no fa res amb el Synology tancat
open(lg, 'w', encoding='utf-8').write(ENGEGA + PARA)
comu._nas.update(t=0, ok=True)
C.CFG['carpeta_musica'] = nas
cridat = []
C.treu_carpetes_bessones = lambda *a, **k: cridat.append(1) or 0
C.formata_tots()
comprova(not cridat, 'formata_tots() no toca res del NAS amb el Synology Drive tancat')
print('TOT OK' if not mal else f'{mal} MAL')
sys.exit(1 if mal else 0)
