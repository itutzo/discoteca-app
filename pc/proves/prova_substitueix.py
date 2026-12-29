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
# 3) la nova no porta un tema de la vella (1 de 7): l'arxiu passa a la nova i la vella a la paperera
carpeta('Grup E - 2001 - Disc E', ['Grup E - Disc E - %02d - %s.mp3' % (i + 1, t) for i, t in enumerate(T10[:6])] + ['Grup E - Disc E - 11 - Bonus Rarity.mp3'])
carpeta('Disc E (2001)', ['%02d %s.mp3' % (i + 1, t) for i, t in enumerate(T10)])
# 3b) The Bones: «03 - Not Another Lovesong» a la vella i «03 - not a lovesong» a la nova: el mateix tema, no hi passa
carpeta('Grup B - 2004 - Disc B', ['Grup B - Disc B - %02d - %s.mp3' % (i + 1, t) for i, t in enumerate(['Alpha Song', 'Bravo Song', 'Not Another Lovesong', 'Delta Song', 'Echo Song'])])
carpeta('grup b - disc b', ['%02d - %s.mp3' % (i + 1, t) for i, t in enumerate(['alpha song', 'bravo song', 'not a lovesong', 'delta song', 'echo song', 'foxtrot song', 'golf song'])])
# 3c) NORMA 29/12 09:26: el tema que només és a la vella ÉS del disc original (la nova és incompleta): no es toca, avís
carpeta('Grup M - 2001 - Disc M', ['Grup M - Disc M - %02d - %s.mp3' % (i + 1, t) for i, t in enumerate(T10[:6] + ['Original Seven'])])
carpeta('Disc M (2001)', ['%02d %s.mp3' % (i + 1, t) for i, t in enumerate(T10)])
# 3d) Bowie: la nova (disc original sencer, 9) té menys temes que la vella (8 del disc + 4 extres): no es toca, avís amb el motiu
BW = ['Width Of A Circle', 'All The Madmen', 'Black Country Rock', 'After All', 'Running Gun Blues', 'Saviour Machine', 'She Shook Me Cold', 'Man Who Sold', 'The Supermen']
carpeta('Grup N - 1970 - Disc N', ['Grup N - Disc N - %02d - %s.mp3' % (i + 1, t) for i, t in enumerate(BW[:8] + ['Lightning Frightning', 'Holy Holy', 'Moonage Daydream', 'Hang On To Yourself'])])
carpeta('1970 - Disc N', ['%02d %s.mp3' % (i + 1, t) for i, t in enumerate(BW)])
# 4) un altre disc del grup amb tots els temes (un recopilatori) però sense els que falten: no es toca
carpeta('Grup F - 2002 - Disc F', ['Grup F - Disc F - %02d - %s.mp3' % (i + 1, t) for i, t in enumerate(T10[:4])])
carpeta('Grup F - 2010 - Best Of', ['Grup F - Best Of - %02d - %s.mp3' % (i + 1, t) for i, t in enumerate(T10[:4] + ['Zulu', 'Yankee', 'Xray'])])
# 5) una còpia igual de petita: no és la descàrrega nova
# 6) «Le Roi» a la vella i «Roi» a la nova, arxius sense número; 7) CD amb pistes de silenci i un tema només a la vella
carpeta('Breeders, The - 1993 - Last Splash', ['The Breeders - Last Splash - %02d - %s.mp3' % (i + 1, t) for i, t in
                                                enumerate(['New Year', 'Cannonball', 'Invisible Man', 'No Aloha', 'Le Roi', 'Do You Love Me Now'])])
carpeta('Last Splash', ['%s.mp3' % t for t in ['New Year', 'Cannonball', 'Invisible Man', 'No Aloha', 'Roi', 'Do You Love Me Now-', 'Roi (Reprise)']])
carpeta('Cracker - 1993 - Kerosene Hat', ['Cracker - Kerosene Hat - %02d - %s.mp3' % (i + 1, t) for i, t in
                                          enumerate(['Low', 'Movie Star', 'Get Off This', 'Kerosene Hat', 'Sweet Potato'])] + ['Cracker - Kerosene Hat - 88 - Take Me Back To You.mp3'])
carpeta('Kerosene Hat (1993)', ['%02d - %s.mp3' % (i + 1, t) for i, t in enumerate(['Low', 'Movie Star', 'Get Off This', 'Kerosene Hat', 'Sweet Potato'] + ['[silence]'] * 8 + ['[Euro-Trash Girl]'])]
        + ['88 - [I Ride My Bike].mp3'])
# 9) Arctic Monkeys: un arxiu vell sense títol («10 - -.mp3») no passa a la nova
carpeta('Arctic Monkeys - 2006 - Whatever', ['Arctic Monkeys - Whatever - %02d - %s.mp3' % (i + 1, t) for i, t in enumerate(T10[:9])] + ['10 - -.mp3'])
carpeta('Arctic Monkeys - 2005 - Whatever', ['%02d - %s.mp3' % (i + 1, t) for i, t in enumerate(T10 + ['Kilo Song'])])
# 8) en falten 2 de 6 a la nova: no es toca i va a l'informe
carpeta('Grup H - 2004 - Disc H', ['Grup H - Disc H - %02d - %s.mp3' % (i + 1, t) for i, t in enumerate(T10[:4] + ['Rare One', 'Rare Two'])])
carpeta('Disc H (2004)', ['%02d %s.mp3' % (i + 1, t) for i, t in enumerate(T10)])
carpeta('Grup G - 2003 - Disc G', ['Grup G - Disc G - %02d - %s.mp3' % (i + 1, t) for i, t in enumerate(T10[:6])])
carpeta('Disc G (copia)', ['%02d %s.mp3' % (i + 1, t) for i, t in enumerate(T10[:6])])
# 10) Chesterfield Kings (29/12/2026): dues fitxes de la mateixa edició de Discogs; la nova és sencera (no hi falta res)
# i la vella té 3 de 13 temes escrits diferent: la vella va sencera a la paperera
CK = ['Alpha Song', 'Bravo Song', 'Charlie Song', 'Delta Song', 'Echo Song', 'Foxtrot Song', 'Golf Song', 'Hotel Song', 'India Song', 'Juliet Song']
carpeta('Grup K - 1982 - Here Are', ['Grup K - Here Are - %02d - %s.mp3' % (i + 1, t) for i, t in
                                     enumerate(CK + ['Little White Lies', "I'm Coming Home", 'Expo 2000 No Way Out'])])
carpeta('Grup K [1982] Here Are', ['%02d - %s.mp3' % (i + 1, t) for i, t in
                                   enumerate(CK + ['I Told Those Little White Lies', 'Im Going Home', 'Expo 2000', 'No Way Out'])])
# 10b) el mateix, però la fitxa nova encara no s'ha comprovat sencera: no es toca
carpeta('Grup L - 1982 - Here Are', ['Grup L - Here Are - %02d - %s.mp3' % (i + 1, t) for i, t in
                                     enumerate(CK + ['Little White Lies', "I'm Coming Home", 'Expo 2000 No Way Out'])])
carpeta('Grup L [1982] Here Are', ['%02d - %s.mp3' % (i + 1, t) for i, t in
                                   enumerate(CK + ['I Told Those Little White Lies', 'Im Going Home', 'Expo 2000', 'No Way Out'])])
C.desa('artistes.json', {'1': 'Grup U', '2': 'Grup D', '3': 'Grup E', '4': 'Grup F', '5': 'Grup G', '6': 'Breeders, The', '7': 'Cracker', '8': 'Grup H', '9': 'Arctic Monkeys', '10': 'Grup B', '11': 'Grup K', '12': 'Grup L', '13': 'Grup M', '14': 'Grup N', '15': 'Grup O'})
C.desa('ignorats.json', {'artistes': [], 'discos': [], 'carpetes': ['Disc U (1999) [FLAC]', 'Last Splash']})
discs = [
    {'id': '652', 'artista': '1', 'titol': 'Disc U', 'carpeta': 'Grup U - 1999 - Disc U', 'fonts': f, 'temes': T('Grup U - 1999 - Disc U'),
     'falten': ['Bravo Song', 'Echo Song', 'India Song'], 'classificacio': '8.5', 'suport': 'mp3, cd', 'auto': ['temes', 'bitrate', 'suport'],
     'bitrate': '192', 'br': 3, 'nas_m': 1, 'fmt_m': 1},
    {'id': 'd1', 'artista': '2', 'titol': 'Disc D', 'carpeta': 'Grup D - 2005 - Disc D', 'fonts': {'Discogs': 'https://www.discogs.com/release/222'},
     'temes': T('Grup D - 2005 - Disc D'), 'notes': 'meva'},
    {'id': 'nasd2', 'artista': '2', 'titol': 'Disc D', 'carpeta': 'Grup D - Disc D', 'fonts': {'Discogs': 'https://www.discogs.com/release/222'},
     'temes': T('Grup D - Disc D'), 'estat': 'pendent'},
    {'id': 'b1', 'artista': '10', 'titol': 'Disc B', 'carpeta': 'Grup B - 2004 - Disc B', 'fonts': f, 'temes': T('Grup B - 2004 - Disc B'),
     'falten': ['Foxtrot Song', 'Golf Song']},
    {'id': 'e1', 'artista': '3', 'titol': 'Disc E', 'carpeta': 'Grup E - 2001 - Disc E', 'fonts': f,
     'temes': [t[:6] + [1 if 'Bonus' in t[1] else 0] for t in T('Grup E - 2001 - Disc E')[:6]] + [['07', 'Bonus Rarity', '', '', 0, 0, 1]],
     'falten': T10[6:]},
    {'id': 'f1', 'artista': '4', 'titol': 'Disc F', 'carpeta': 'Grup F - 2002 - Disc F', 'fonts': f, 'temes': T('Grup F - 2002 - Disc F'),
     'falten': T10[4:]},
    {'id': 'f2', 'artista': '4', 'titol': 'Best Of', 'carpeta': 'Grup F - 2010 - Best Of', 'fonts': {'Discogs': 'x'}, 'temes': T('Grup F - 2010 - Best Of')},
    {'id': 'ls', 'artista': '6', 'titol': 'Last Splash', 'carpeta': 'Breeders, The - 1993 - Last Splash', 'fonts': f,
     'temes': T('Breeders, The - 1993 - Last Splash'), 'falten': ['Roi', 'Roi (Reprise)'], 'classificacio': '9'},
    {'id': 'kh', 'artista': '7', 'titol': 'Kerosene Hat', 'carpeta': 'Cracker - 1993 - Kerosene Hat', 'fonts': {'Discogs': 'https://www.discogs.com/release/1957934'},
     'temes': T('Cracker - 1993 - Kerosene Hat'), 'falten': ['[No Song]', '(no audio)'], 'classificacio': '8'},
    {'id': 'nask', 'artista': '7', 'titol': 'Kerosene Hat', 'carpeta': 'Kerosene Hat (1993)', 'temes': T('Kerosene Hat (1993)'),
     'fonts': {'Discogs': 'https://www.discogs.com/release/13997874'}},
    {'id': 'am', 'artista': '9', 'titol': 'Whatever', 'carpeta': 'Arctic Monkeys - 2006 - Whatever', 'fonts': f,
     'temes': T('Arctic Monkeys - 2006 - Whatever'), 'falten': ['Juliet Song', 'Kilo Song']},
    {'id': 'h1', 'artista': '8', 'titol': 'Disc H', 'carpeta': 'Grup H - 2004 - Disc H', 'fonts': f, 'temes': T('Grup H - 2004 - Disc H'),
     'falten': T10[4:]},
    {'id': 'k1', 'artista': '11', 'titol': 'Here Are', 'carpeta': 'Grup K - 1982 - Here Are', 'fonts': {'Discogs': 'https://www.discogs.com/release/486365'},
     'temes': T('Grup K - 1982 - Here Are'), 'falten': ['I Told Those Little White Lies', 'No Way Out']},
    {'id': 'nask2', 'artista': '11', 'titol': 'Here Are', 'carpeta': 'Grup K [1982] Here Are', 'fonts': {'Discogs': 'https://www.discogs.com/release/486365'},
     'temes': T('Grup K [1982] Here Are'), 'falt_c': 'Grup K [1982] Here Are', 'falt_v': C.FALT_VERSIO, 'falt_rev': C.AVUI},
    {'id': 'l1', 'artista': '12', 'titol': 'Here Are', 'carpeta': 'Grup L - 1982 - Here Are', 'fonts': {'Discogs': 'https://www.discogs.com/release/999'},
     'temes': T('Grup L - 1982 - Here Are'), 'falten': ['I Told Those Little White Lies', 'No Way Out']},
    {'id': 'nasl2', 'artista': '12', 'titol': 'Here Are', 'carpeta': 'Grup L [1982] Here Are', 'fonts': {'Discogs': 'https://www.discogs.com/release/999'},
     'temes': T('Grup L [1982] Here Are')},
    {'id': 'g1', 'artista': '5', 'titol': 'Disc G', 'carpeta': 'Grup G - 2003 - Disc G', 'fonts': f, 'temes': T('Grup G - 2003 - Disc G'),
     'falten': T10[6:]},
    {'id': 'm1', 'artista': '13', 'titol': 'Disc M', 'carpeta': 'Grup M - 2001 - Disc M', 'fonts': f, 'temes': T('Grup M - 2001 - Disc M'), 'falten': T10[6:]},
    {'id': 'n1', 'artista': '14', 'titol': 'Disc N', 'carpeta': 'Grup N - 1970 - Disc N', 'fonts': f, 'temes': T('Grup N - 1970 - Disc N'),
     'classificacio': '7'},
    {'id': 'nasn2', 'artista': '14', 'titol': 'Disc N', 'carpeta': '1970 - Disc N', 'fonts': {'Discogs': 'https://www.discogs.com/release/710468'}, 'temes': T('1970 - Disc N')},
    {'id': 'gd', 'artista': '15', 'titol': 'Disc O (Deluxe Edition)', 'carpeta': 'Grup O - 1989 - Disc O (Deluxe Edition)', 'fonts': f,
     'temes': [['01', 'Bonus One']], 'falten': T10[:5] + ['Bonus Two'], 'falt_c': 'Grup O - 1989 - Disc O (Deluxe Edition)'},
    {'id': 'go', 'artista': '15', 'titol': 'Disc O', 'carpeta': 'Grup O - 1989 - Disc O', 'fonts': f, 'temes': [['%02d' % (i + 1), t] for i, t in enumerate(T10[:5])]},
]
ORIG = {'e1': T10, 'kh': ['Low', 'Movie Star', 'Get Off This', 'Kerosene Hat', 'Sweet Potato', 'Euro-Trash Girl', 'I Ride My Bike'],
        'b1': ['Alpha Song', 'Bravo Song', 'Not A Lovesong', 'Delta Song', 'Echo Song', 'Foxtrot Song', 'Golf Song'],
        'm1': T10[:6] + ['Original Seven'] + T10[6:], 'n1': BW}
C.originals_de_fitxa = lambda b: ORIG.get(b['id'])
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
         and ids['d1'].get('notes') == 'meva' and len(ids['d1']['temes']) == 10, 'Disc D (mateixa edició de Discogs): una sola fitxa, amb les teves notes, a la carpeta nova')
comprova(os.path.isdir(os.path.join(pap, 'Grup E - 2001 - Disc E')) and ids['e1']['carpeta'] == 'Disc E (2001)'
         and len(os.listdir(os.path.join(nas, 'Disc E (2001)'))) == 10 and any('Bonus Rarity' in x for x in informe),
         'Disc E: el tema que només era a la vella NO passa a la nova (cap barreja); es queda a la paperera i l\'informe ho diu')
comprova(ids['b1']['carpeta'] == 'grup b - disc b' and len(os.listdir(os.path.join(nas, 'grup b - disc b'))) == 7,
         'The Bones: mateix número i títol semblant («Not Another Lovesong» / «not a lovesong»): no queda repetit')
comprova(os.path.isdir(os.path.join(pap, 'Breeders, The - 1993 - Last Splash')) and ids['ls']['carpeta'] == 'Last Splash'
         and len(os.listdir(os.path.join(nas, 'Last Splash'))) == 7, 'Last Splash: «Le Roi» = «Roi», «Do You Love Me Now-» = «Do You Love Me Now»; la vella a la paperera, cap tema repetit')
comprova(ids['kh']['carpeta'] == 'Kerosene Hat (1993)' and 'nask' not in ids and ids['kh'].get('classificacio') == '8'
         and not any('Take Me Back' in x for x in os.listdir(os.path.join(nas, 'Kerosene Hat (1993)'))),
         'Kerosene Hat: els silencis no compten; «Take Me Back To You» no passa a la nova (cap barreja); una sola fitxa')
comprova(ids['am']['carpeta'] == 'Arctic Monkeys - 2005 - Whatever' and len(os.listdir(os.path.join(nas, 'Arctic Monkeys - 2005 - Whatever'))) == 11,
         'Arctic Monkeys: l\'arxiu vell sense títol no passa a la nova (no queden dos «10»)')
comprova(os.path.isdir(os.path.join(nas, 'Grup H - 2004 - Disc H')) and any('Rare One' in x for x in informe),
         'Disc H: en falten 2 de 6 a la nova: no es toca i l\'informe diu quins')
dg = {'temes': [{'titol': t} for t in ['Low', 'Movie Star', 'Get Off This', 'Kerosene Hat'] + ['(no audio)'] * 80 + ['Euro-Trash Girl']]}
comprova(C.dg_encaixa(dg, [t[1] for t in T('Kerosene Hat (1993)')]), 'Kerosene Hat: Discogs encaixa sense comptar els silencis')
comprova(C.tema_de_farciment('[No Song]') and C.tema_de_farciment('(no audio)') and C.tema_de_farciment('[silence]')
         and not C.tema_de_farciment('No Song For You'), 'silencis de Discogs i de la carpeta')
comprova(os.path.isdir(os.path.join(nas, 'Grup M - 2001 - Disc M')) and ids['m1']['carpeta'] == 'Grup M - 2001 - Disc M'
         and 'Original Seven' in (ids['m1'].get('nova_dif') or {}).get('motiu', '') and 'falten' in ids['m1']['nova_dif']['motiu'] + 'falta',
         'Disc M: el tema que només és a la vella és del disc original (la nova és incompleta): no es toca i la fitxa ho avisa')
nd = ids['n1'].get('nova_dif') or {}
comprova(os.path.isdir(os.path.join(nas, 'Grup N - 1970 - Disc N')) and os.path.isdir(os.path.join(nas, '1970 - Disc N')) and nd.get('c') == '1970 - Disc N'
         and nd.get('nn') == 9 and nd.get('nv') == 12 and '4 temes extra' in nd.get('motiu', '') and 'original sencer' in nd.get('motiu', '')
         and 'The Supermen' in nd.get('motiu', '') and 'nasn2' in ids and 'nova_dif' not in ids['nasn2'],
         'Bowie (dues fitxes d\'edicions diferents, la vella amb nota i sense «falten»): la nova té menys temes (9 de 12): no es mou res; avís amb el motiu (4 extres de reedició, la nova és l\'original sencer, a la vella falta 1)')
comprova('nova_dif' not in ids['e1'] and 'nova_dif' not in ids['kh'], 'Disc E i Kerosene Hat: el tema de la vella és un extra de reedició: se substitueix, sense avís')
C.falten_en_altra_carpeta(discs, dict(mtimes, **{'Grup O - 1989 - Disc O (Deluxe Edition)': 1, 'Grup O - 1989 - Disc O': 1}))
comprova(ids['gd'].get('falten') == ['Bonus Two'] and ids['gd'].get('falten_altra', {}).get('c') == 'Grup O - 1989 - Disc O'
         and len(ids['gd']['falten_altra']['t']) == 5, 'Gun: els temes del disc que són a la carpeta del costat no «falten» al CD de bonus')
comprova(C.tema_de_farciment('(Alabama Ass Whuppin Banter)') and C.tema_de_farciment('Untitled 2') and C.tema_de_farciment('DDBDD [Unlisted]')
         and not C.tema_de_farciment('Hidden Place') and not C.tema_de_farciment('Untitled Love Song'), 'xerrades, «Untitled 2» i temes «[Unlisted]» no són cançons que falten')
comprova(os.path.isdir(os.path.join(nas, 'Grup F - 2002 - Disc F')) and 'f2' in ids, 'Disc F: un recopilatori del grup no substitueix el disc')
comprova(os.path.isdir(os.path.join(nas, 'Grup G - 2003 - Disc G')) and os.path.isdir(os.path.join(nas, 'Disc G (copia)')),
         'Disc G: una còpia igual de petita no és la descàrrega nova (no es toca aquí)')
comprova(not any('Bonus Rarity' in str(t[1]) for t in ids['e1']['temes']) and len(ids['e1']['temes']) == 10
         and any('Bonus Rarity' in str(t[1]) for t in ids['e1'].get('temes_vella', [])),
         'Disc E: el tema que no és a la carpeta nova surt de la fitxa i es guarda a temes_vella')
comprova(any(str(t[0]).lstrip('0') == '7' and len(t) > 6 and t[6] == 1 for t in ids['e1']['temes']), 'Disc E: l\'estrella del tema tret es queda a la pista 7')
comprova(os.path.isdir(os.path.join(pap, 'Grup K - 1982 - Here Are')) and ids['k1']['carpeta'] == 'Grup K [1982] Here Are' and 'nask2' not in ids
         and len(os.listdir(os.path.join(nas, 'Grup K [1982] Here Are'))) == 14,
         'Chesterfield Kings: mateixa edició, la nova sencera: la vella (títols escrits diferent) a la paperera, una sola fitxa, cap barreja')
comprova(os.path.isdir(os.path.join(nas, 'Grup L - 1982 - Here Are')) and 'nasl2' in ids,
         'El mateix sense haver comprovat que la nova és sencera: no es toca')
comprova(n >= 8 and sum(1 for x in open(os.path.join(tmp, f'duplicats_moguts_{C.AVUI}.txt'), encoding='utf-8') if 'disc incomplet substituït' in x) == 8,
         f'vuit substitucions (i els avisos també compten com a canvis perquè es desin: {n})')
reg = open(os.path.join(tmp, f'duplicats_moguts_{C.AVUI}.txt'), encoding='utf-8').read()
comprova(reg.count('disc incomplet substituït') == 8, 'registre a duplicats_moguts_<data>.txt')
print('\n' + ('TOT OK' if not mal else f'{mal} MAL'))
sys.exit(1 if mal else 0)
