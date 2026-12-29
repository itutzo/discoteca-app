# -*- coding: utf-8 -*-
"""Prova tancada (29/12/2026): «Falten cançons» contrastat amb una segona font (edicions oficials de MusicBrainz) i
pistes partides de Discogs («13a»/«13b»). Fonts falses; no toca dades, el NAS ni internet.
Ús: python prova_falten_fonts.py <carpeta del codi>   (totes les línies han de dir OK)"""
import sys, os, tempfile
sys.path.insert(0, sys.argv[1])
import comu
tmp = tempfile.mkdtemp(prefix='falten_')
comu.DADES, comu.CARATULES, comu.COPIES, comu.REGISTRE = tmp, tmp, os.path.join(tmp, 'c'), os.path.join(tmp, 'r.txt')
os.makedirs(comu.COPIES)
import fonts
import completar as C
mal = 0


def comprova(cond, text):
    global mal
    print(('OK   ' if cond else 'MAL  ') + text)
    mal += 0 if cond else 1


T = ['Alpha Song', 'Bravo Song', 'Charlie Song', 'Delta Song', 'Echo Song', 'Foxtrot Song', 'Golf Song', 'Hotel Song', 'India Song', 'Juliet Song']
CARPETA = {}
C.temes_carpeta = lambda d, complets=False: [[str(i + 1), t, '', '', 0, 0] for i, t in enumerate(CARPETA[d['carpeta']])]
MB = {}


def edicions(rg):
    if MB.get(rg) == 'caigut':
        raise fonts.MBEnPausa()
    return MB.get(rg, [])


fonts.mb_edicions_temes = edicions
rg = lambda n: {'Discogs': 'x', 'MusicBrainz': 'https://musicbrainz.org/release-group/' + '-'.join([str(n) * 8, str(n) * 4, str(n) * 4, str(n) * 4, str(n) * 12])}
k = lambda n: '-'.join([str(n) * 8, str(n) * 4, str(n) * 4, str(n) * 4, str(n) * 12])
dg = lambda ts: [{'n': str(i + 1), 'titol': t} for i, t in enumerate(ts)]

# 1) Ben Harper: la pista 13 partida a Discogs en «13a»/«13b»
CARPETA['bh'] = T + ["I'll Rise"]
d = {'carpeta': 'bh', 'titol': 'Disc', 'fonts': {'Discogs': 'x'}}
f = C.marca_falten(d, dg(T) + [{'n': '13a', 'titol': "I'll Rise"}, {'n': '13b', 'titol': "By And By I'm Going To See The King"}])
comprova(not f and not d.get('falten') and not d.get('falten_dub'), 'Ben Harper: «13a»/«13b» de Discogs és un sol arxiu, no hi falta res')
# 2) Discogs (edició amb 2 temes més) i la carpeta és una edició oficial sencera de MusicBrainz: no hi falta res
CARPETA['c2'] = T[:8]
MB[k(2)] = [T[:8], T]
d = {'carpeta': 'c2', 'titol': 'Disc', 'fonts': rg(2)}
f = C.marca_falten(d, dg(T))
comprova(not f and 'falten' not in d and len(d.get('extres_ed') or []) == 2, 'la carpeta és una edició oficial sencera (MusicBrainz): no hi falta res; els temes de més, a part')
# 3) cap edició de MusicBrainz encaixa i els temes que falten són a la primera edició: avís confirmat
CARPETA['c3'] = T[:7]
MB[k(3)] = [T, T + ['Bonus Extra']]
d = {'carpeta': 'c3', 'titol': 'Disc', 'fonts': rg(3)}
f = C.marca_falten(d, dg(T + ['Bonus Extra']))
comprova(f == T[7:] and d.get('falt_f2') == 'MusicBrainz' and 'Bonus Extra' in (d.get('extres_ed') or []),
         'falten 3 temes que també són a la primera edició de MusicBrainz: avís confirmat; el tema extra, a part')
# 4) el disc no és a MusicBrainz: sense segona font, l'avís queda a part i no compta
CARPETA['c4'] = T[:7]
d = {'carpeta': 'c4', 'titol': 'Disc', 'fonts': {'Discogs': 'x'}}
f = C.marca_falten(d, dg(T))
comprova(not f and 'falten' not in d and d.get('falten_dub') == T[7:] and d.get('falt_v') == C.FALT_VERSIO,
         'sense segona font: no surt a «Falten cançons»; queda a part (falten_dub)')
# 5) MusicBrainz no respon: queda a part i es tornarà a mirar
CARPETA['c5'] = T[:7]
MB[k(5)] = 'caigut'
d = {'carpeta': 'c5', 'titol': 'Disc', 'fonts': rg(5)}
f = C.marca_falten(d, dg(T))
comprova(not f and d.get('falten_dub') == T[7:] and not d.get('falt_v'), 'MusicBrainz no respon: queda a part i es torna a mirar')
# 6) carpeta sencera: res a dir, sense consultar res
CARPETA['c6'] = T
d = {'carpeta': 'c6', 'titol': 'Disc', 'fonts': rg(5)}
comprova(not C.marca_falten(d, dg(T)) and not d.get('falten_dub'), 'carpeta sencera: no es consulta res')
# 7) fitxa sense enllaç a MusicBrainz (Access): el disc es busca per artista i títol i confirma l'avís
PER_NOM = {}
fonts.mb_grup_per_nom = lambda art, tit: PER_NOM[(art, tit)] if not isinstance(PER_NOM.get((art, tit)), Exception) else (_ for _ in ()).throw(PER_NOM[(art, tit)])
CARPETA['c7'] = T[:7]
MB['rg7'] = [T]
PER_NOM[('Monk', 'Disc')] = 'rg7'
d = {'carpeta': 'c7', 'titol': 'Disc', '_art': 'Monk', 'fonts': {'Discogs': 'x'}}
f = C.marca_falten(d, dg(T))
comprova(f == T[7:] and d.get('falt_f2') == 'MusicBrainz' and d.get('mb_rg_falt') == 'rg7' and not d.get('falten_dub'),
         'sense enllaç a MusicBrainz: el disc es troba per artista i títol i l\'avís queda confirmat')
# 8) el disc trobat pel nom no té els temes de la carpeta (un altre disc amb el mateix nom): no val com a segona font
CARPETA['c8'] = T[:7]
MB['rg8'] = [['Una', 'Altra', 'Cosa', 'Diferent']]
PER_NOM[('Monk', 'Disc')] = 'rg8'
d = {'carpeta': 'c8', 'titol': 'Disc', '_art': 'Monk', 'fonts': {'Discogs': 'x'}}
f = C.marca_falten(d, dg(T))
comprova(not f and d.get('falten_dub') == T[7:] and not d.get('mb_rg_falt'), 'un altre disc amb el mateix nom a MusicBrainz no val com a segona font')
# 9) MusicBrainz no respon a la cerca: queda a part i es torna a mirar
PER_NOM[('Monk', 'Disc')] = OSError('caigut')
d = {'carpeta': 'c8', 'titol': 'Disc', '_art': 'Monk', 'fonts': {'Discogs': 'x'}}
f = C.marca_falten(d, dg(T))
comprova(not f and d.get('falten_dub') == T[7:] and not d.get('falt_v'), 'cerca a MusicBrainz sense resposta: queda a part i es torna a mirar')
print('\n' + ('TOT OK' if not mal else f'{mal} MAL'))
sys.exit(1 if mal else 0)
