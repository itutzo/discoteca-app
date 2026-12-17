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
                                          enumerate(['Marc Broussard; Bobby Schneck Jr; Terry Scott - Hallelujah I Love Her So', 'Dream Lover', 'Unchained Melody', 'Stagger Lee', 'Smile'])])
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
    {'id': 'd', 'artista': '2', 'titol': 'Stagger Lee', 'carpeta': 'Stagger Lee', 'fonts': {'Apple Music': 'y'}, 'temes': T('Stagger Lee')},
    {'id': 'e', 'artista': '3', 'titol': 'Disc', 'carpeta': 'Grup - 2000 - Disc', 'fonts': f, 'temes': T('Grup - 2000 - Disc')},
    {'id': 'g', 'artista': '3', 'titol': 'Disc', 'carpeta': 'Disc (2000)', 'fonts': f, 'temes': T('Disc (2000)')},
    {'id': 'h', 'artista': '1', 'titol': 'Altre', 'carpeta': 'Mojo Monkeys - 2001 - Altre', 'fonts': f, 'temes': T('Mojo Monkeys - 2001 - Altre')},
]
mtimes = {e.name: e.stat().st_mtime for e in os.scandir(nas) if e.is_dir()}
informe = []
C.desa('artistes.json', {'1': 'Mojo Monkeys', '2': 'Marc Broussard', '3': 'Grup'})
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
         'Stagger Lee (títol diferent, només Apple Music): còpia més petita del mateix disc a la paperera; la bona no es toca')
comprova(os.path.isdir(os.path.join(nas, 'Disc (2000)')) and {'e', 'g'} <= ids and any('Disc (2000)' in x for x in informe),
         'temes en comú només en part: no es toca res i surt a l\'informe')
comprova(os.path.isdir(os.path.join(nas, 'Mojo Monkeys - 2001 - Altre')) and 'h' in ids, 'un altre disc del mateix grup: no es toca')
comprova(n == 2, 'dos canvis')

# 5) les dues carpetes amb format («Pist.On - 1996 - Number One» i «... (320)») i una carpeta ignorada sense fitxa
#    amb «01-10 Austin Hanks - …» (disc i pista)
carpeta('Pist.On - 1996 - Number One (320)', ['Pist.On - Number One - %02d - T%d.mp3' % (n, n) for n in (1, 2, 3, 4, 6, 7, 8, 9, 10, 11)])
carpeta('Pist.On - 1996 - Number One', ['Pist.On - Number One - 05 - T5.mp3', 'Pist.On - Number One - 12 - T12.mp3'])
carpeta('Austin Hanks - 2017 - Alabastard', ['Austin Hanks - Alabastard - %02d - A%d.mp3' % (n, n) for n in range(1, 10)])
carpeta('Alabastard (2017)', ['01-10 Austin Hanks - A10.mp3', '01-11 Austin Hanks - A11.mp3'])
C.desa('ignorats.json', {'artistes': [], 'discos': [], 'carpetes': ['Alabastard (2017)']})
C.desa('artistes.json', {'1': 'Mojo Monkeys', '2': 'Marc Broussard', '3': 'Grup', '4': 'Pist.On', '5': 'Austin Hanks'})
discs += [
    {'id': 'p1', 'artista': '4', 'titol': 'Number One', 'carpeta': 'Pist.On - 1996 - Number One (320)', 'fonts': f,
     'temes': T('Pist.On - 1996 - Number One (320)'), 'falten': ['T5', 'T12']},
    {'id': 'p2', 'artista': '4', 'titol': 'Number One', 'carpeta': 'Pist.On - 1996 - Number One', 'fonts': f,
     'temes': T('Pist.On - 1996 - Number One'), 'falten': ['T1', 'T2', 'T3', 'T4', 'T6', 'T7', 'T8', 'T9', 'T10', 'T11']},
    {'id': 'a1', 'artista': '5', 'titol': 'Alabastard', 'carpeta': 'Austin Hanks - 2017 - Alabastard', 'fonts': f,
     'temes': T('Austin Hanks - 2017 - Alabastard'), 'falten': ['A10', 'A11']},
]
mtimes = {e.name: e.stat().st_mtime for e in os.scandir(nas) if e.is_dir()}
n = C.ajunta_carpetes_partides(discs, nas, mtimes, [])
ids = {d['id'] for d in discs}
comprova(len(musica('Pist.On - 1996 - Number One (320)')) == 12 and 'p2' not in ids and 'p1' in ids,
         'Pist.On: els 2 temes de la carpeta petita passen a la gran (mai al revés)')
comprova(len(musica('Austin Hanks - 2017 - Alabastard')) == 11 and not os.path.exists(os.path.join(nas, 'Alabastard (2017)'))
         and 'Alabastard (2017)' not in C.llegeix('ignorats.json', {}).get('carpetes', []),
         'Alabastard: carpeta ignorada amb «01-10 …» (disc i pista) s\'ajunta amb la bona')
comprova(C.num_titol('01-10 Austin Hanks - Savior Self') == ('10', 'Austin Hanks - Savior Self'), '«01-10 …»: pista 10 (abans 1)')

# 6) al revés: la fitxa apunta a la carpeta petita i la gran (ignorada) no té fitxa
carpeta('[2020] Painted Shield', ['04 P4.mp3', '08 P8.mp3'])
carpeta('Painted Shield - 2020 - Painted Shield', ['Painted Shield - Painted Shield - %02d - P%d.mp3' % (n, n) for n in (1, 2, 3, 5, 6, 7, 9)])
ig = C.llegeix('ignorats.json', {}); ig['carpetes'] = ig.get('carpetes', []) + ['Painted Shield - 2020 - Painted Shield']
C.desa('ignorats.json', ig)
ps = {'id': 'ps', 'artista': '6', 'titol': 'Painted Shield', 'carpeta': '[2020] Painted Shield', 'fonts': f,
      'temes': T('[2020] Painted Shield'), 'falten': ['P4', 'P8']}      # com a les dades reals: els de la petita
discs.append(ps)
mtimes = {e.name: e.stat().st_mtime for e in os.scandir(nas) if e.is_dir()}
C.ajunta_carpetes_partides(discs, nas, mtimes, [])
comprova(len(musica('Painted Shield - 2020 - Painted Shield')) == 9 and ps['carpeta'] == 'Painted Shield - 2020 - Painted Shield'
         and not os.path.exists(os.path.join(nas, '[2020] Painted Shield')),
         'Painted Shield: els 2 temes van a la carpeta gran i la fitxa passa a apuntar-hi')

# 7) un altre disc del grup amb els mateixos temes (maquetes: «Junkyard - Unreleased Album» i «Junkyard - 1992 - Joker»)
#    no es toca encara que tots els temes hi siguin
carpeta('Junkyard - 1992 - Joker', ['Junkyard - Joker - %02d - J%d.mp3' % (n, n) for n in range(1, 13)])
carpeta('Junkyard - Unreleased Album', ['%02d J%d.mp3' % (n, n) for n in range(1, 12)])
discs.append({'id': 'j', 'artista': '7', 'titol': 'Joker', 'carpeta': 'Junkyard - 1992 - Joker', 'fonts': f, 'temes': T('Junkyard - 1992 - Joker')})
C.desa('artistes.json', dict(C.llegeix('artistes.json', {}), **{'7': 'Junkyard'}))
mtimes = {e.name: e.stat().st_mtime for e in os.scandir(nas) if e.is_dir()}
C.ajunta_carpetes_partides(discs, nas, mtimes, [])
comprova(os.path.isdir(os.path.join(nas, 'Junkyard - Unreleased Album')), '«Junkyard - Unreleased Album» (un altre disc, maquetes): no es toca')
comprova(comu.neteja_titols_temes(['Marc Broussard; Bobby Schneck Jr; Terry Scott - Hallelujah, I Love Her So',
                                   'Marc Broussard; Bobby Schneck Jr; Terry Scott - Dream Lover'], 'Marc Broussard', 'SOS V')
         == ['Hallelujah, I Love Her So', 'Dream Lover'], '«Marc Broussard; músics - Tema»: es treuen el grup i els músics')

# 8) un sol arxiu amb el grup davant: «11 - Ed Kowalczyk - Cornerstone»
carpeta('Ed Kowalczyk - 2013 - The Flood And The Mercy', ['Ed Kowalczyk - The Flood And The Mercy - %02d - E%d.mp3' % (n, n) for n in range(1, 11)])
carpeta('Ed Kowalczyk - The Flood And The Mercy 2013 320kbps CBR MP3 [VX] [P2PDL]', ['11 - Ed Kowalczyk - Cornerstone.mp3'])
discs.append({'id': 'ek', 'artista': '8', 'titol': 'The Flood And The Mercy', 'carpeta': 'Ed Kowalczyk - 2013 - The Flood And The Mercy',
              'fonts': f, 'temes': T('Ed Kowalczyk - 2013 - The Flood And The Mercy'), 'falten': ['Cornerstone']})
C.desa('artistes.json', dict(C.llegeix('artistes.json', {}), **{'8': 'Ed Kowalczyk'}))
mtimes = {e.name: e.stat().st_mtime for e in os.scandir(nas) if e.is_dir()}
C.ajunta_carpetes_partides(discs, nas, mtimes, [])
comprova(len(musica('Ed Kowalczyk - 2013 - The Flood And The Mercy')) == 11, 'Ed Kowalczyk: el tema 11 («Ed Kowalczyk - Cornerstone») va a la carpeta bona')

# any enganxat al títol, pista entre guionets
comprova(comu.sense_any_davant('1993 powertrippin') == ('powertrippin', '1993'), '«1993 powertrippin» -> «powertrippin» (1993)')
comprova(comu.sense_any_davant('1999')[1] == '' and comu.sense_any_davant('1984 Revisited')[0] == 'Revisited',
         '«1999» es queda igual (només és una variant de cerca, comprovada amb els temes)')
comprova(('The almighty', 'powertrippin') in C.variants_cerca('almighty, the', '1993 powertrippin', ''),
         'variant de cerca «The Almighty - powertrippin»')
comprova(C.num_titol('pod; Levee Walkers-12-Freedom Song (feat. Jaz Coleman)') == ('12', 'Freedom Song (feat. Jaz Coleman)'),
         '«pod; Levee Walkers-12-Freedom Song»: pista 12')
comprova(C.num_titol('Blink-182-Dammit')[0] == '' and C.num_titol('Catch-22-Live')[0] == '', '«Blink-182-…», «Catch-22-Live»: sense pista')
comprova(C.num_titol('# 01 Dogfood Sandwich') == ('1', 'Dogfood Sandwich') and C.num_titol('#07 - Buttbuster') == ('7', 'Buttbuster')
         and C.num_titol('Track 03 - Song') == ('3', 'Song'), '«# 01 Títol», «Track 03 - …»: marca davant de la pista (17/12)')
comprova(C.num_titol('#1 Crush')[0] == '' and C.num_titol('#9 Dream')[0] == '', '«#1 Crush», «#9 Dream»: títols, sense pista')
comprova(C.num_titol('Artista - Disc - 03 - Títol') == ('3', 'Títol') and C.num_titol('01 Stagger Lee') == ('1', 'Stagger Lee'),
         'noms normals: com abans')
# 9) després d'ajuntar, la fitxa torna a llegir els temes (si els va posar el programa)
fx = {'temes': [['1', 'A', '', '', 0, 0]], 'auto': ['temes'], 'nas_t': C.firma_temes([['1', 'A', '', '', 0, 0]])}
C.marca_rellegeix(fx)
fy = {'temes': [['1', 'A', '', '', 0, 0]], 'auto': ['temes'], 'nas_t': 'xxx'}
C.marca_rellegeix(fy)
comprova(fx.get('rellegeix') and not fy.get('rellegeix'), 'carpetes ajuntades: els temes es tornen a llegir (no si els has canviat a mà)')
# 10) artista tot en minúscules copiat de la carpeta -> el de la font
arts = {'k1': 'almighty, the', 'k2': 'Million $ Reload', 'k3': '22-20s', 'k4': 'thenewno2', 'k5': '484 south band'}
C.id_artista('The 484 South Band', arts); C.id_artista('The Almighty', arts); C.id_artista('Million Dollar Reload', arts); C.id_artista('22-20s', arts); C.id_artista('Thenewno2', arts)
comprova(arts == {'k1': 'Almighty, The', 'k2': 'Million $ Reload', 'k3': '22-20s', 'k4': 'thenewno2', 'k5': 'The 484 South Band'},
         '«almighty, the» -> «Almighty, The»; «Million $ Reload», «22-20s» i «thenewno2» es queden')
print('\nTot correcte' if not mal else f'\n{mal} MAL')
sys.exit(1 if mal else 0)
