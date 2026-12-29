# -*- coding: utf-8 -*-
"""Prova tancada (NAS fals, sense xarxa) dels arxius que quedaven sense el format (29/12/2026): còpies del mateix
arxiu amb el nom vell, «Títol- 01 - Cançó», «Act 1 - 03 - 72 (…)», i carpetes sense número de pista (el número ve
de l'ordre del disc de Discogs, `ordre_dg`, o de la fitxa de l'Access). Noms i mides reals de les carpetes de l'Ignasi.
Ús: python prova_arxius_noms.py <carpeta del codi>     (totes les línies han de dir OK)"""
import os, sys, tempfile
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), '..', 'app'))
import comu
tmp = tempfile.mkdtemp()
comu.DADES = comu.CARATULES = tmp
comu.COPIES = os.path.join(tmp, 'c')
comu.REGISTRE = os.path.join(tmp, 'r.txt')
os.makedirs(comu.COPIES)
import completar as C
nas = os.path.join(tmp, 'nas')
MAL = []


def comprova(cond, text):
    print(('OK   ' if cond else 'MAL  ') + text)
    if not cond:
        MAL.append(text)


def carpeta(nom, arxius):
    os.makedirs(os.path.join(nas, nom))
    for i, a in enumerate(arxius):
        mida, f = a if isinstance(a, tuple) else (1000 + i, a)
        with open(os.path.join(nas, nom, f), 'wb') as h:
            h.truncate(mida)


def passa(d):
    """El que fa el guardià amb una carpeta que té arxius sense format: còpies fora i format."""
    mt = {d['carpeta']: 1}
    C.treu_copies_arxius([d], nas, mt, forca=True)
    C.formata_arxius(d, nas)
    return sorted(os.listdir(os.path.join(nas, d['carpeta']))), C.arxius_sense_format(d, nas)


T = lambda *ts: [[str(i + 1), t, '', '', 0, 0, 0] for i, t in enumerate(ts)]

# 1. còpies amb el nom vell (American Heartbreak - Libertine): 8 còpies fora, 12 arxius amb el format
c = "American Heartbreak - Libertine - 2000 - You Can't Kill Rock 'N' Roll"
ts = ['Postcards From Hell', 'Rotten Apple', "She's Tellin' Lies", 'Condemned 2000', 'Genius Of Crack',
      'Am I Ever Gonna See Your Face Again', 'In Heaven', "I Don't Belong", 'Catwalk', 'Candy', 'Ask The Lonely', 'Just Got Back']
carpeta(c, [(5000000 + i, f"American Heartbreak - Libertine - You Can't Kill Rock & Roll - {i + 1:02d} - {t}.mp3") for i, t in enumerate(ts)]
        + [(5000000 + i, f"{'American Heartbreak' if i < 6 else 'Libertine'} - You Can't Kill Rock 'N' Roll - {i + 1:02d} - {ts[i]}.mp3") for i in range(4, 12)])
fs, resten = passa({'carpeta': c, 'temes': T(*ts)})
comprova(len(fs) == 12 and not resten and fs[3] == "American Heartbreak - Libertine - You Can't Kill Rock 'N' Roll - 04 - Condemned 2000.mp3",
         'American Heartbreak - Libertine: 8 còpies a la paperera i 12 arxius amb el format')

# 2. Blue October: «CD1 - Foiled - 10» és còpia de «Disc 1 - 10»; el 10 i el 13 (mateixa mida, número diferent) es queden
c = 'Blue October - 2007 - Foiled For The Last Time'
p = 'Blue October - Foiled For The Last Time - '
carpeta(c, [(10946530, p + 'Disc 1 - 10 - Drilled A Wire Through My Cheek.mp3'), (10946530, p + 'Disc 1 - 13 - 18th Floor Balcony.mp3'),
            (10946530, p + 'CD1 - Foiled - 10 - Drilled A Wire Through My Cheek.mp3'), (10946530, p + 'CD1 - Foiled - 13 - 18th Floor Balcony.mp3'),
            (9202595, p + 'Disc 1 - 14 - Calling You.mp3'), (11815885, p + 'Disc 2 - 08 - Drilled A Wire Through My Cheek.mp3')])
fs, resten = passa({'carpeta': c, 'temes': [['10', 'Drilled a Wire Through My Cheek', '', 'CD1'], ['13', '18th Floor Balcony', '', 'CD1'],
                                             ['14', 'Calling You', '', 'CD1'], ['8', 'Drilled a Wire Through My Cheek', '', 'CD2']]})
comprova(len(fs) == 4 and not resten and not any('CD1' in f for f in fs), 'Blue October: les dues còpies «CD1 - Foiled» fora; Disc 1 10 i 13 es queden')

# 3. Jamiroquai: «13 - -» i «13 -» (mateixa mida) -> un sol arxiu
c = 'Jamiroquai - 1996 - Travelling Without Moving'
p = 'Jamiroquai - Travelling Without Moving - '
carpeta(c, [(8168105, p + '01 - Virtual Insanity.mp3'), (12116566, p + '13 - -.mp3'), (12116566, p + '13 -.mp3')])
fs, resten = passa({'carpeta': c, 'temes': T('Virtual Insanity')})
comprova(fs == [p + '01 - Virtual Insanity.mp3', p + '13 - -.mp3'] and not resten, 'Jamiroquai: la pista amagada 13 un sol cop')

# 4. Coheed & Cambria i Godspeed: còpies amb el nom d'abans
c = 'Coheed & Cambria - 2005 - Good Apollo'
carpeta(c, [(5446941, 'Coheed & Cambria - Good Apollo - 04 - Ten Speed (Of God\'s Blood And Burial).mp3'), (5446941, 'Coheed & Cambria - Good Apollo I\'m Burning - 04 - Ten Speed (Of God\'s Blood And Burial).mp3'),
            (10504192, 'Coheed & Cambria - Good Apollo - 12 - The Willing Well I - Fuel For The Feeding End.mp3'), (10504192, 'Coheed & Cambria - Good Apollo I\'m Burning - 12 - The Willing Well I - Fuel For The Feeding End.mp3'),
            (3103067, 'Coheed & Cambria - Good Apollo - 01 - Keeping The Blade.mp3')])
fs, resten = passa({'carpeta': c, 'temes': []})
comprova(len(fs) == 3 and not resten, 'Coheed & Cambria: còpies amb el títol antic del disc fora')
c = 'Godspeed You Black Emperor! - 2000 - Lift'
p = 'Godspeed You Black Emperor! - Lift - '
carpeta(c, [(4623745, p + "11 - Murray Ostril- ''...they Don't Sleep Anymore On The Beach...''.flac"), (4623745, "11 - Murray Ostril- ''...they don't sleep anymore on the beach...''.flac"),
            (5342575, p + '16 - [Glockenspiel Duet Recorded On A Campsite In Rhinebeck, N.Y.].flac'), (5342575, '16 - [Glockenspiel Duet Recorded on a Campsite in Rhinebeck, N.Y.].flac'),
            (41645836, p + '01 - Lift Yr. Skinny Fists, Like Antennas To Heaven.flac')])
fs, resten = passa({'carpeta': c, 'temes': []})
comprova(len(fs) == 3 and all(f.startswith(p) for f in fs) and not resten, 'Godspeed: les còpies «11 - …», «16 - …» fora; es queden les del format')

# 5. mateix número i títol, mides diferents (Stereomud, Screaming Jets): es queda el més gros (norma 29/12/2026)
c = 'Stereomud - 2001 - Perfect Self'
carpeta(c, [(8540221, '06 Steppin Away 1.mp3'), (1746320, '06 Steppin Away.mp3'), (9128483, '05 Pain.mp3')])
d5 = {'carpeta': c, 'temes': [], 'bitrate': '192', 'br': 3}
fs, resten = passa(d5)
r6 = os.path.join(nas, c, 'Stereomud - Perfect Self - 06 - Steppin Away.mp3')
comprova(len(fs) == 2 and os.path.exists(r6) and os.path.getsize(r6) == 8540221 and not resten,
         'Stereomud: dels dos «06» es queda el més gros (8,5 MB), amb el nom net i el format')
comprova(not d5.get('bitrate') and d5.get('bitrate_abans') == '192' and 'br' not in d5,
         'Stereomud: el bitrate es torna a calcular (el d\'abans queda a bitrate_abans)')
c = 'Screaming Jets, The - 1991 - All For One'
carpeta(c, [(3000000, '09 Sister Tease (1).mp3'), (5000000, '09 Sister Tease.mp3'), (4000000, '08 Shine On.mp3')])
fs, resten = passa({'carpeta': c, 'temes': []})
r9 = os.path.join(nas, c, 'The Screaming Jets - All For One - 09 - Sister Tease.mp3')
comprova(os.path.exists(r9) and os.path.getsize(r9) == 5000000 and not any('(1)' in f for f in fs),
         'Screaming Jets: es queda el «09» més gros; la còpia «(1)» fora')
c = 'Grup - 2001 - Dos Deu'
carpeta(c, [(4100000, '10 Needle.mp3'), (2000000, '10 Needle (Live).mp3'), (4000000, '08 Shine On.mp3')])
fs, resten = passa({'carpeta': c, 'temes': []})
comprova(sum('Needle' in f for f in fs) == 2, 'dos «10» amb títols diferents («Needle» i «Needle (Live)»): no es toca res')

# 6. «Vonray - Vonray- 01 - Inside Out»
c = 'Vonray - 2003 - Vonray'
carpeta(c, ['Vonray - Vonray- 01 - Inside Out.mp3', "Vonray - Vonray- 07 - That's O.K..mp3", 'Vonray - Vonray- 11 - Unstoppable Wave.mp3'])
fs, resten = passa({'carpeta': c, 'temes': []})
comprova(fs == ['Vonray - Vonray - 01 - Inside Out.mp3', "Vonray - Vonray - 07 - That's O.K..mp3", 'Vonray - Vonray - 11 - Unstoppable Wave.mp3'] and not resten,
         'Vonray: el guió enganxat al títol davant del número')

# 7. «Act 1 - 03 - 72 (This Highway's Mean)» i la pista sense títol
c = 'Drive-By Truckers - 2001 - Southern Rock Opera'
p = 'Drive-By Truckers - Southern Rock Opera - '
carpeta(c, [p + '01 - Days Of Graduation.mp3', p + '02 - Ronnie And Neil.mp3', p + "Act 1 - 03 - 72 (This Highway's Mean).mp3", p + '11 - -.mp3'])
fs, resten = passa({'carpeta': c, 'temes': []})
comprova(p + "03 - 72 (This Highway's Mean).mp3" in fs and not resten, "Drive-By Truckers: «Act 1 - 03 - 72 (This Highway's Mean)» -> pista 03")

# 8. carpetes sense número de pista: l'ordre de Discogs (ordre_dg)
c = 'Workhorse Movement, The - 2000 - Sons Of The Pioneers'
alf = ['Beotch', "Charlie Don't Surf", 'Cosmic Highway', 'Feel Like Bob Marley', 'Gimme Some Skin', 'Heavy', 'Joe Mama',
       'Keep the Sabbath Dream Alive', "Livin' Evil", 'Mother Earth', 'Motown', 'Traffic', 'Workhorse & Intercourse', 'Zero']
dg = ['Workhorse & Intercourse', 'Keep The Sabbath Dream Alive', "Livin' Evil", 'Gimme Some Skin', 'Zero', 'Traffic', 'Heavy',
      'Beotch', 'Motown', 'Joe Mama', "Charlie Don't Surf", 'Cosmic Highway', 'Mother Earth', 'Feel Like Bob Marley']
carpeta(c, [f'The Workhorse Movement - {t}.mp3' for t in alf])
d = {'carpeta': c, 'temes': T(*alf), 'auto': ['temes']}
fs, resten = passa(d)
comprova(len(resten) == 14 and fs[0] == 'The Workhorse Movement - Beotch.mp3', 'Workhorse Movement: sense l\'ordre de Discogs no s\'inventa cap número (ordre alfabètic)')
d['fmt_pend'] = 1
C.desa_ordre_dg(d, [{'n': str(i + 1), 'titol': t} for i, t in enumerate(dg)])
fs, resten = passa(d)
comprova(not resten and 'The Workhorse Movement - Sons Of The Pioneers - 01 - Workhorse & Intercourse.mp3' in fs
         and 'The Workhorse Movement - Sons Of The Pioneers - 08 - Beotch.mp3' in fs
         and 'The Workhorse Movement - Sons Of The Pioneers - 02 - Keep The Sabbath Dream Alive.mp3' in fs, 'Workhorse Movement: números de pista de Discogs')
comprova([t[1] for t in d['temes']][:2] == ['Workhorse & Intercourse', 'Keep the Sabbath Dream Alive'] and d['temes'][7][:2] == ['8', 'Beotch'],
         'Workhorse Movement: la fitxa queda en l\'ordre del disc')

c = 'Lo-Pro - 2013 - Disintegration Effect'
alf = ['Battle Song', 'Bow Down', 'Dig In', 'Farewell', 'Give Me Life', 'Obedience', 'Sheer Electronic', 'Soulless', 'Wasteland', 'We Are the Ones']
dg = ['Give Me Life', 'Wasteland', 'We Are The Ones', 'Bow Down', 'Sheer Electronic', 'Soulless', 'Obedience', 'Dig In', 'Battle Song', 'Farewell']
carpeta(c, [f'Lo-Pro - {t}.mp3' for t in alf])
d = {'carpeta': c, 'temes': T(*['Pro - ' + t for t in alf]), 'auto': ['temes'], 'fmt_pend': 1}
C.desa_ordre_dg(d, [{'n': str(i + 1), 'titol': t} for i, t in enumerate(dg)])
fs, resten = passa(d)
comprova(not resten and fs[0] == 'Lo-Pro - Disintegration Effect - 01 - Give Me Life.mp3' and fs[8] == 'Lo-Pro - Disintegration Effect - 09 - Battle Song.mp3',
         'Lo-Pro: «Lo-Pro - Battle Song» -> «Lo-Pro - Disintegration Effect - 09 - Battle Song»')

c = 'Breeders, The - 1993 - Last Splash'
alf = ['Cannonball', 'Divine Hammer', 'Do You Love Me Now-', "Drivin' On 9", 'Flipside', 'Hag', 'I Just Wanna Get Along', 'Invisible Man',
       'Mad Lucas', 'New Year', 'No Aloha', 'Roi (Reprise)', 'Roi', 'S.O.S', 'Saints']
dg = ['New Year', 'Cannonball', 'Invisible Man', 'No Aloha', 'Roi', 'Do You Love Me Now?', 'Flipside', 'I Just Wanna Get Along', 'Mad Lucas',
      'Divine Hammer', 'S.O.S.', 'Hag', 'Saints', "Drivin' On 9", 'Roi (Reprise)']
carpeta(c, [t + '.mp3' for t in alf])
d = {'carpeta': c, 'temes': [['', t.rstrip('-'), '', '', 0, 0, 1 if t == 'Cannonball' else 0] for t in alf], 'fmt_pend': 1}
C.desa_ordre_dg(d, [{'n': str(i + 1), 'titol': t} for i, t in enumerate(dg)])
fs, resten = passa(d)
comprova(not resten and 'The Breeders - Last Splash - 02 - Cannonball.mp3' in fs and 'The Breeders - Last Splash - 05 - Roi.mp3' in fs
         and 'The Breeders - Last Splash - 15 - Roi (Reprise).mp3' in fs and "The Breeders - Last Splash - 14 - Drivin' On 9.mp3" in fs,
         'Last Splash: «Cannonball.mp3» -> pista 02; «Roi» 05 i «Roi (Reprise)» 15; «Drivin\' On 9» 14')
comprova(d['temes'][1][:2] == ['2', 'Cannonball'] and d['temes'][1][6] == 1 and d['temes'][0][1] == 'New Year', 'Last Splash: la fitxa agafa els números i conserva la ★')

# 9. la fitxa de l'Access ja té l'ordre bo (Wussy): títols escrits una mica diferent
c = 'Wussy - 2008 - Left For Dead'
arx = ["God's Camaro", 'Jonah', 'Killer Trees', 'Mayflies', 'Melody Ranch', 'Millie Christine', 'Rigor Mortis', 'Sun Giant Says Hello',
       'Tiny Spiders', 'Trail of Sadness', 'Vivian Girls', 'What’s-His-Name']
carpeta(c, [t + '.mp3' for t in arx])
d = {'carpeta': c, 'temes': T('Trail Of Sadness', 'Rigor Mortis', 'Mayflies', 'Mille Christine', 'Killer Trees', 'Jonah', "What's-His-Name",
                               'Tiny Spiders', 'Sun Giant Says Hey', "God's Camaro", 'Melody Ranch', 'Vivian Girls')}
fs, resten = passa(d)
comprova(not resten and 'Wussy - Left For Dead - 01 - Trail Of Sadness.mp3' in fs and 'Wussy - Left For Dead - 04 - Millie Christine.mp3' in fs
         and 'Wussy - Left For Dead - 09 - Sun Giant Says Hello.mp3' in fs and any(f.startswith('Wussy - Left For Dead - 07 - What') for f in fs),
         'Wussy: números de la fitxa de l\'Access; el títol de l\'arxiu es queda')
comprova(d['temes'][3][1] == 'Mille Christine', 'Wussy: els títols de la fitxa no es toquen')

# 10. no s'inventa res: un arxiu que no és al disc, o una carpeta on uns arxius porten número i uns altres no
c = 'Moonbow - 2013 - The End Of Time'
carpeta(c, ['Black Widow.mp3', 'End of Time.mp3', 'Una Altra Cosa.mp3'])
d = {'carpeta': c, 'temes': [], 'ordre_dg': ['End Of Time', 'Journey Of The Iron Horse', 'Fire Bath', 'Black Widow']}
fs, resten = passa(d)
comprova(len(resten) == 3, 'un arxiu que no és al disc: no es numera cap arxiu')
c = 'Grup - 2000 - Barreja'
carpeta(c, ['01 - Primer.mp3', 'Segon.mp3'])
fs, resten = passa({'carpeta': c, 'temes': [], 'ordre_dg': ['Primer', 'Segon']})
comprova('Segon.mp3' in fs, 'uns arxius amb número i uns altres sense: el que no en porta no es toca')
c = 'Grup - 2001 - Doble'
carpeta(c, ['Primer.mp3', 'Segon.mp3'])
d = {'carpeta': c, 'temes': [], 'fmt_pend': 1}
C.desa_ordre_dg(d, [{'n': '1-1', 'titol': 'Primer'}, {'n': '2-1', 'titol': 'Segon'}])
comprova(not d.get('ordre_dg'), 'disc doble a Discogs: no es desa cap ordre')

# 11. l'aparellament no depèn de l'ordre dels arxius: «Roi» amb «Roi», mai amb «Roi (Reprise)»
for ordre in (['Roi', 'Roi (Reprise)', 'Saints'], ['Roi (Reprise)', 'Roi', 'Saints'], ['Saints', 'Roi (Reprise)', 'Roi']):
    par = C.aparella_tots(ordre, ['New Year', 'Roi', 'Saints', 'Roi (Reprise)'])
    comprova({ordre[i]: j for i, j in par.items()} == {'Roi': 1, 'Roi (Reprise)': 3, 'Saints': 2}, f'aparella_tots {ordre}: títol exacte primer')

# 12. el guardià treu «[Album]» d'una carpeta amb format (Ben Harper)
c = 'Ben Harper - 1994 - Welcome To The Cruel World [Album]'
carpeta(c, ['Ben Harper - Welcome To The Cruel World [Album] - 01 - The Three Of Us.mp3'])
d = {'id': 66, 'artista': 'a1', 'titol': 'Welcome To The Cruel World', 'any': '1994', 'carpeta': c, 'fonts': {'Discogs': 'x'}, 'discogs_release': 1, 'temes': []}
inf = []
C.guardia_carpetes([d], nas, {c: 1}, {'a1': 'Ben Harper'}, inf)
comprova(d['carpeta'] == 'Ben Harper - 1994 - Welcome To The Cruel World' and os.path.isdir(os.path.join(nas, d['carpeta'])), 'Ben Harper: la carpeta perd «[Album]»')
C.formata_arxius(d, nas)
comprova(os.listdir(os.path.join(nas, d['carpeta'])) == ['Ben Harper - Welcome To The Cruel World - 01 - The Three Of Us.mp3'], 'Ben Harper: els arxius també')

# 13. la correcció de temes amb Discogs no fa dos temes amb el mateix títol (Last Splash: «Roi» -> «Roi (Reprise)»)
alf = ['Cannonball', 'Divine Hammer', 'Do You Love Me Now', "Drivin' On 9", 'Flipside', 'Hag', 'I Just Wanna Get Along', 'Invisible Man',
       'Mad Lucas', 'New Year', 'No Aloha', 'Roi (Reprise)', 'Roi', 'S.O.S', 'Saints']
dgl = ['New Year', 'Cannonball', 'Invisible Man', 'No Aloha', 'Roi', 'Do You Love Me Now?', 'Flipside', 'I Just Wanna Get Along', 'Mad Lucas',
       'Divine Hammer', 'S.O.S.', 'Hag', 'Saints', "Drivin' On 9", 'Roi (Reprise)']
for ordre in (alf, alf[:11] + ['Roi', 'Roi (Reprise)'] + alf[13:], list(reversed(alf))):
    d = {'titol': 'Last Splash', 'temes': [['', t, '', '', 0, 0, 0] for t in ordre]}
    C.corregeix_temes(d, [{'n': str(i + 1), 'titol': t} for i, t in enumerate(dgl)])
    tits = [t[1] for t in d['temes']]
    comprova(tits.count('Roi') == 1 and tits.count('Roi (Reprise)') == 1 and len(set(tits)) == 15, 'correcció de temes: «Roi» i «Roi (Reprise)» es queden cadascun el seu títol')

# 14. un any tornat: la carpeta només torna si l'any que porta l'hi havia posat el programa (registre)
with open(os.path.join(tmp, 'anys_corregits.txt'), 'w', encoding='utf-8') as f:
    f.write('2026-12-29\t901\tFacelift\t1990\t1998\ttornat (Discogs 1990)\n2026-12-29\t902\tAlpha\t2018\t2007\ttornat (Discogs 2018)\n')
with open(comu.REGISTRE if os.path.basename(comu.REGISTRE) == 'registre.txt' else os.path.join(tmp, 'registre.txt'), 'a', encoding='utf-8') as f:
    f.write("2026-12-28 15:40:51   NAS: carpeta «Sevendust - 2007 - Alpha» reanomenada a «Sevendust - 2018 - Alpha» (any de l'original, 2018)\n")
carpeta('Alice In Chains - 1990 - Facelift', ['Alice In Chains - Facelift - 01 - We Die Young.mp3'])
carpeta('Sevendust - 2018 - Alpha', ['Sevendust - Alpha - 01 - Deathstar.mp3'])
d1 = {'id': 901, 'artista': 'a2', 'titol': 'Facelift', 'any': '1998', 'carpeta': 'Alice In Chains - 1990 - Facelift', 'fonts': {'Discogs': 'x'}, 'discogs_release': 2, 'temes': []}
d2 = {'id': 902, 'artista': 'a3', 'titol': 'Alpha', 'any': '2007', 'carpeta': 'Sevendust - 2018 - Alpha', 'fonts': {'Discogs': 'x'}, 'discogs_release': 3, 'temes': []}
C.guardia_carpetes([d1, d2], nas, {d1['carpeta']: 1, d2['carpeta']: 1}, {'a2': 'Alice In Chains', 'a3': 'Sevendust'}, [])
comprova(d1['carpeta'] == 'Alice In Chains - 1990 - Facelift', 'any tornat: una carpeta que ja portava aquell any abans del programa no es toca (Facelift)')
comprova(d2['carpeta'] == 'Sevendust - 2007 - Alpha', "any tornat: la carpeta que el programa havia canviat torna a l'any d'abans (Alpha)")

# 15. desar des de la pàgina: els temes amb una altra forma (6 o 7 columnes) o l'any com a número no són canvis teus
fresc = {'id': 1, 'any': '1994', 'notes': '', 'temes': [['1', 'Wiser Time', '', '', 0, 0, 0]], 'suport': 'mp3, cd'}
base = {'id': 1, 'any': 1995, 'notes': '', 'temes': [['1', 'Wister Time', '', '', 0, 0, 0]], 'suport': 'cd, mp3'}
rec = {'id': 1, 'any': '1995', 'notes': 'meva', 'temes': [['1', 'Wister Time', '', '', 0, 0]], 'suport': 'mp3, cd'}
r = comu.fusiona_desada(fresc, rec, base)
comprova(r['notes'] == 'meva' and r['temes'][0][1] == 'Wiser Time' and r['any'] == '1994', 'desar una nota no desfà les correccions del programa (temes, any)')

# 16. «CD1 - 01 - Intro» i «CD2 - 01 - Intro» de la mateixa mida no són còpies
c = 'Grup - 2002 - Dos Discos'
carpeta(c, [(5000, 'CD1 - 01 - Intro.mp3'), (5000, 'CD2 - 01 - Intro.mp3')])
comprova(not C.copies_arxius({'carpeta': c, 'temes': []}, nas), 'mateix número a dos discos diferents: no són còpies')

# camins llargs a la paperera (29/12/2026, Coheed And Cambria): mai més de 240 caràcters, o el Synology no puja el moviment
c = "Coheed And Cambria - 2005 - Good Apollo I'm Burning Star IV, Volume One From Fear Through The Eyes Of Madness"
f = "Coheed And Cambria - Good Apollo I'm Burning Star IV, Volume One From Fear Through The Eyes Of Madness - 12 - The Willing Well I Fuel For The Feeding End.mp3"
carpeta(c, [(1, f)])
pap = os.path.join('C:' + os.sep + 'SynologyMusic', 'Mi Musica', '.Paperera duplicats 2026-12-29')
d1 = C.desti_paperera(pap, os.path.join(c, f), os.path.join(nas, c, f))
d2 = C.desti_paperera(pap, c, os.path.join(nas, c))
comprova(len(d1) <= 240 and d1.endswith('.mp3') and ' - 12 - ' in d1, 'arxiu amb el camí massa llarg: a la paperera amb el nom de carpeta escurçat (%d caràcters)' % len(d1))
comprova(len(d2) + 1 + len(f) <= 240, 'carpeta amb arxius de nom llarg: a la paperera amb el nom escurçat')
carpeta('Grup - 2000 - Disc', ['01 - Un.mp3'])
comprova(C.desti_paperera(pap, 'Grup - 2000 - Disc', os.path.join(nas, 'Grup - 2000 - Disc')) == os.path.join(pap, 'Grup - 2000 - Disc'), 'camí curt: el nom no canvia')

print('\nTOT OK' if not MAL else f'\n{len(MAL)} MAL')
