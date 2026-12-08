# -*- coding: utf-8 -*-
"""Prova tancada (08/12/2026): un disc arribat en dues carpetes, any enganxat al títol, discos incomplets i números de
pista entre guionets. NAS fals en una carpeta temporal; no toca dades, el NAS de debò ni internet.
Ús: python prova_carpetes_partides.py <carpeta del codi>   (totes les línies han de dir OK)"""
import sys, os, tempfile
sys.path.insert(0, sys.argv[1])
import comu
tmp = tempfile.mkdtemp(prefix='partides_')
comu.DADES, comu.CARATULES, comu.COPIES, comu.REGISTRE = tmp, tmp, os.path.join(tmp, 'c'), os.path.join(tmp, 'r.txt')
os.makedirs(comu.COPIES)
import completar as C
mal = 0


def comprova(cond, text):
    global mal
    print(('OK   ' if cond else 'MAL  ') + text)
    mal += 0 if cond else 1


nas = os.path.join(tmp, 'nas')


def carpeta(nom, arxius):
    os.makedirs(os.path.join(nas, nom), exist_ok=True)
    for a in arxius:
        open(os.path.join(nas, nom, a), 'wb').close()


# 1) disc partit: «Mojo Monkeys - 1999 - Hang» (2-5, 10, 11) i «Hang (1999)» (1, 6-9)
bo = ['Mojo Monkeys - Hang - %02d - %s.mp3' % (n, t) for n, t in
      [(2, 'Two'), (3, 'Three'), (4, 'Four'), (5, 'Five'), (10, 'Ten'), (11, 'Eleven')]]
nou = ['%02d %s.mp3' % (n, t) for n, t in [(1, 'One'), (6, 'Six'), (7, 'Seven'), (8, 'Eight'), (9, 'Nine')]] + ['cover.jpg']
carpeta('Mojo Monkeys - 1999 - Hang', bo)
carpeta('Hang (1999)', nou)
# 2) còpia més petita del mateix disc: «Stagger Lee» (4 dels 5 temes)
carpeta('Marc Broussard - 2026 - SOS V', ['Marc Broussard - SOS V - %02d - %s.mp3' % (i + 1, t) for i, t in
                                          enumerate(['Hallelujah I Love Her So', 'Dream Lover', 'Unchained Melody', 'Stagger Lee', 'Smile'])])
carpeta('Stagger Lee', ['01 Stagger Lee.m4a', '02 Dream Lover.m4a', '03 Smile.m4a', '04 Hallelujah, I Love Her So.m4a'])
# 3) dues carpetes que comparteixen una part dels temes: no es toquen
carpeta('Grup - 2000 - Disc', ['Grup - Disc - 01 - Alfa.mp3', 'Grup - Disc - 02 - Beta.mp3', 'Grup - Disc - 03 - Gamma.mp3'])
carpeta('Disc (2000)', ['01 Alfa.mp3', '04 Delta.mp3', '05 Epsilon.mp3'])
# 4) disc diferent amb el mateix artista: no es toca
carpeta('Mojo Monkeys - 2001 - Altre', ['Mojo Monkeys - Altre - 01 - Zeta.mp3'])

f = {'Discogs': 'x'}
T = lambda c: C.temes_de_noms(C.arxius_de(os.path.join(nas, c)))
discs = [
    {'id': 'a', 'artista': '1', 'titol': 'Hang', 'carpeta': 'Mojo Monkeys - 1999 - Hang', 'fonts': f, 'temes': T('Mojo Monkeys - 1999 - Hang'),
     'falten': ['One', 'Six', 'Seven', 'Eight', 'Nine'], 'classificacio': '8'},
    {'id': 'b', 'artista': '1', 'titol': 'Hang', 'carpeta': 'Hang (1999)', 'fonts': f, 'temes': T('Hang (1999)')},
    {'id': 'c', 'artista': '2', 'titol': 'SOS V', 'carpeta': 'Marc Broussard - 2026 - SOS V', 'fonts': f, 'temes': T('Marc Broussard - 2026 - SOS V')},
    {'id': 'd', 'artista': '2', 'titol': 'SOS V', 'carpeta': 'Stagger Lee', 'fonts': {'Apple Music': 'y'}, 'temes': T('Stagger Lee')},
    {'id': 'e', 'artista': '3', 'titol': 'Disc', 'carpeta': 'Grup - 2000 - Disc', 'fonts': f, 'temes': T('Grup - 2000 - Disc')},
    {'id': 'g', 'artista': '3', 'titol': 'Disc', 'carpeta': 'Disc (2000)', 'fonts': f, 'temes': T('Disc (2000)')},
    {'id': 'h', 'artista': '1', 'titol': 'Altre', 'carpeta': 'Mojo Monkeys - 2001 - Altre', 'fonts': f, 'temes': T('Mojo Monkeys - 2001 - Altre')},
]
mtimes = {e.name: e.stat().st_mtime for e in os.scandir(nas) if e.is_dir()}
informe = []
n = C.ajunta_carpetes_partides(discs, nas, mtimes, informe)
pap = os.path.join(nas, f'.Paperera duplicats {C.AVUI}')
ids = {d['id'] for d in discs}
musica = lambda c: sorted(x for x in os.listdir(os.path.join(nas, c)) if not x.endswith('.jpg'))
comprova(len(musica('Mojo Monkeys - 1999 - Hang')) == 11, 'Hang: els 5 temes que faltaven passen a la carpeta bona (11 temes)')
comprova(not os.path.exists(os.path.join(nas, 'Hang (1999)')) and os.path.isdir(os.path.join(pap, 'Hang (1999)')),
         'Hang: la carpeta nova, només amb la caràtula, va a la paperera de duplicats')
comprova('b' not in ids and 'a' in ids and discs[0].get('classificacio') == '8' and 'falten' not in discs[0],
         'Hang: queda una sola fitxa, amb la teva nota, i es tornarà a llegir')
comprova(os.path.isdir(os.path.join(pap, 'Stagger Lee')) and 'd' not in ids and len(musica('Marc Broussard - 2026 - SOS V')) == 5,
         'Stagger Lee: còpia més petita del mateix disc a la paperera; la bona no es toca')
comprova(os.path.isdir(os.path.join(nas, 'Disc (2000)')) and {'e', 'g'} <= ids and any('Disc (2000)' in x for x in informe),
         'temes en comú només en part: no es toca res i surt a l\'informe')
comprova(os.path.isdir(os.path.join(nas, 'Mojo Monkeys - 2001 - Altre')) and 'h' in ids, 'un altre disc del mateix grup: no es toca')
comprova(n == 2, 'dos canvis')

# any enganxat al títol, pista entre guionets
comprova(comu.sense_any_davant('1993 powertrippin') == ('powertrippin', '1993'), '«1993 powertrippin» -> «powertrippin» (1993)')
comprova(comu.sense_any_davant('1999')[1] == '' and comu.sense_any_davant('1984 Revisited')[0] == 'Revisited',
         '«1999» es queda igual (només és una variant de cerca, comprovada amb els temes)')
comprova(('The almighty', 'powertrippin') in C.variants_cerca('almighty, the', '1993 powertrippin', ''),
         'variant de cerca «The Almighty - powertrippin»')
comprova(C.num_titol('pod; Levee Walkers-12-Freedom Song (feat. Jaz Coleman)') == ('12', 'Freedom Song (feat. Jaz Coleman)'),
         '«pod; Levee Walkers-12-Freedom Song»: pista 12')
comprova(C.num_titol('Blink-182-Dammit')[0] == '' and C.num_titol('Catch-22-Live')[0] == '', '«Blink-182-…», «Catch-22-Live»: sense pista')
comprova(C.num_titol('Artista - Disc - 03 - Títol') == ('3', 'Títol') and C.num_titol('01 Stagger Lee') == ('1', 'Stagger Lee'),
         'noms normals: com abans')
print('\nTot correcte' if not mal else f'\n{mal} MAL')
sys.exit(1 if mal else 0)
