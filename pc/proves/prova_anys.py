# -*- coding: utf-8 -*-
"""Prova tancada (27/12/2026, ordre de l'Ignasi: «corregeix l'any de cada disc que estigui malament i que surti ben
escrit a la carpeta»). Fonts falses, dades i NAS en una carpeta temporal; no toca ni les dades ni el NAS ni internet.
Comprova que:
  1. `decideix_any()`: canvia només si totes les fonts diuen el mateix any i no és el de la fitxa; si alguna font
     diu el de la fitxa, no es toca; si les fonts no coincideixen, és un dubte i no es toca;
  2. `revisa_anys()`: corregeix l'any (any_abans, anys_corregits.txt, còpia d'abans), no toca els dubtes, la carpeta
     «Varios» ni els discos sense fonts, i no torna a mirar un disc ja mirat (si després el canvies a mà, es queda);
  3. el guardià del format canvia només l'any de les carpetes «Artista - Any - Títol» amb l'any equivocat, i les
     carpetes sense format passen a «Artista - Any - Títol» amb l'any bo.
Ús: python prova_anys.py <carpeta del codi>   (totes les línies han de dir OK)"""
import sys, os, tempfile
sys.path.insert(0, sys.argv[1])
import comu
tmp = tempfile.mkdtemp(prefix='anys_')
comu.DADES, comu.CARATULES, comu.COPIES, comu.REGISTRE = tmp, tmp, os.path.join(tmp, 'c'), os.path.join(tmp, 'r.txt')
os.makedirs(comu.COPIES)
comu.MB_ESTAT = os.path.join(tmp, 'musicbrainz.json')
comu.nas_connectat = lambda *a, **k: False
import fonts
import completar as C

mal = 0


def comprova(cond, text):
    global mal
    print(('OK    ' if cond else 'FALLA ') + text, flush=True)
    mal += 0 if cond else 1


# 1. la decisió
comprova(C.decideix_any('1998', {'Discogs': '1990', 'MusicBrainz': '1990'}) == ('canvia', '1990'), 'Facelift: 1998 -> 1990 (Discogs i MusicBrainz)')
comprova(C.decideix_any('1998', {'Discogs': '1990'}) == ('dubte', None), 'una sola font: no es canvia sol, només avisa (29/12/2026)')
comprova(C.decideix_any('1998', {'Discogs': '1990', 'MusicBrainz': '1990', 'Wikipedia': '1990'}) == ('canvia', '1990'), 'tres fonts que coincideixen: es corregeix')
comprova(C.decideix_any('1998', {'Discogs': '1990', 'MusicBrainz': '1990', 'Wikipedia': '1991'}) == ('dubte', None), 'la Wikipedia diu un altre any: dubte')
comprova(C.decideix_any('', {'MusicBrainz': '1975'}) == ('canvia', '1975'), 'any buit: s\'omple')
comprova(C.decideix_any('1991', {'Discogs': '1991', 'MusicBrainz': '1990'}) == ('ok', '1991'), 'una font diu el de la fitxa: no es toca')
comprova(C.decideix_any('1995', {'Discogs': '1991', 'MusicBrainz': '1990'}) == ('dubte', None), 'fonts que no coincideixen: dubte, no es toca')
comprova(C.decideix_any('1995', {}) == (None, None), 'sense fonts: res')

# 2. la tanda, amb fonts falses
RELS = {1: {'master_id': 10}, 2: {'master_id': 20}, 3: {'any': '2001'}, 4: {'master_id': 40}}
MASTERS = {'/masters/10': {'year': 1990}, '/masters/20': {'year': 1991}, '/masters/40': {'year': 1985}}
MB = {'/release-group/11111111-1111-1111-1111-111111111111': {'first-release-date': '1990-08-21'},
      '/release-group/22222222-2222-2222-2222-222222222222': {'first-release-date': '1989'}}
C.DG.release = lambda i: RELS.get(i)
C.DG.api = lambda p, **k: MASTERS.get(p)
fonts._mb = lambda p, **k: MB.get(p)
mb = lambda x: {'MusicBrainz': f'https://musicbrainz.org/release-group/{x * 8}-{x * 4}-{x * 4}-{x * 4}-{x * 12}'}
artistes = {'a1': 'Alice In Chains', 'a2': 'Grup', 'a3': 'Varios', 'a4': 'Altre'}
discs = [
    {'id': 'd1', 'artista': 'a1', 'titol': 'Facelift', 'any': '1998', 'discogs_release': 1, 'fonts': dict(mb('1'), Discogs='x'),
     'carpeta': 'Alice In Chains - 1998 - Facelift'},
    {'id': 'd2', 'artista': 'a2', 'titol': 'Dubte', 'any': '1995', 'discogs_release': 2, 'fonts': dict(mb('2'), Discogs='x'),
     'carpeta': 'Grup - 1995 - Dubte'},
    {'id': 'd3', 'artista': 'a2', 'titol': 'Sense master', 'any': '2003', 'discogs_release': 3, 'fonts': {'Discogs': 'x'},
     'carpeta': 'Sense master'},
    {'id': 'd4', 'artista': 'a3', 'titol': 'Varios', 'any': '1999', 'discogs_release': 4, 'fonts': {'Discogs': 'x'}, 'carpeta': 'Varios'},
    {'id': 'd5', 'artista': 'a4', 'titol': 'Sense fonts', 'any': '1999', 'carpeta': 'Altre - 1999 - Sense fonts'},
    {'id': 'd6', 'artista': 'a4', 'titol': 'Ja bo', 'any': '1985', 'discogs_release': 4, 'fonts': {'Discogs': 'x'},
     'carpeta': 'Altre - 1984 - Ja bo'},
]
comu.desa('discs.json', discs)
comu.desa('artistes.json', artistes)
n = C.revisa_anys(50)
ds = {d['id']: d for d in comu.llegeix('discs.json', [])}
comprova(n == 4, f'4 discos mirats (sense «Varios» ni el disc sense fonts): {n}')
comprova(ds['d1']['any'] == '1990' and ds['d1'].get('any_abans') == '1998' and ds['d1'].get('any_ok') == '1990'
         and 'any' in ds['d1'].get('auto', []), f"Facelift corregit a 1990: {ds['d1'].get('any')}")
comprova(ds['d2']['any'] == '1995' and ds['d2'].get('any_dub') and not ds['d2'].get('any_ok'), 'dubte: no es toca')
comprova(ds['d3']['any'] == '2003' and ds['d3'].get('any_dub'), f"edició sense master i una sola font: no es canvia, només avisa: {ds['d3']['any']}")
comprova(ds['d4']['any'] == '1999' and not ds['d4'].get('any_v'), '«Varios» no es toca')
comprova(ds['d5']['any'] == '1999' and not ds['d5'].get('any_v'), 'sense fonts: no es toca')
comprova(ds['d6']['any'] == '1985' and ds['d6'].get('any_ok') == '1985', 'any ja bo: confirmat (any_ok)')
txt = open(os.path.join(tmp, 'anys_corregits.txt'), encoding='utf-8').read()
comprova('Facelift\t1998\t1990' in txt, 'anys_corregits.txt apunta el canvi')
comprova(os.path.exists(os.path.join(comu.COPIES, 'anys-discs-abans.json')), 'còpia dels anys d\'abans')
# l'Ignasi el canvia a mà: no es torna a tocar
ds['d1']['any'] = '1991'
comu.desa('discs.json', list(ds.values()))
n2 = C.revisa_anys(50)
ds = {d['id']: d for d in comu.llegeix('discs.json', [])}
comprova(n2 == 0 and ds['d1']['any'] == '1991', 'un any canviat a mà després de la correcció es queda')
# si la fitxa canvia de fonts, es torna a mirar
ds['d1']['any'] = '1998'
ds['d1']['discogs_release'] = 2
comu.desa('discs.json', list(ds.values()))
C.revisa_anys(50)
ds = {d['id']: d for d in comu.llegeix('discs.json', [])}
comprova(ds['d1'].get('any_dub') and ds['d1']['any'] == '1998', 'fonts noves: es torna a mirar (ara és un dubte i no es toca)')

# 2b. MusicBrainz no respon (28/12/2026, Andy McCoy «Building On Tradition»): es decideix amb Discogs i es torna a mirar
def mb_caigut(p, **k):
    raise fonts.MBEnPausa()
fonts._mb = mb_caigut
x = [{'id': 'm1', 'artista': 'a4', 'titol': 'Building On Tradition', 'any': '2003', 'discogs_release': 4, 'fonts': dict(mb('1'), Discogs='x')},
     {'id': 'm2', 'artista': 'a4', 'titol': 'Nomes MB', 'any': '2003', 'fonts': mb('2')}]
comu.desa('discs.json', x)
C.revisa_anys(50)
xs = {d['id']: d for d in comu.llegeix('discs.json', [])}
comprova(xs['m1']['any'] == '2003' and xs['m1']['any_src'].endswith('sense MusicBrainz'), f"MusicBrainz no respon: amb Discogs sol no es canvia ({xs['m1']['any']}) i queda per tornar a mirar")
comprova(xs['m2']['any'] == '2003' and not xs['m2'].get('any_v'), 'només MusicBrainz i no respon: no es toca, es mirarà un altre dia')
fonts._mb = lambda p, **k: MB.get(p)
C.revisa_anys(50)
xs = {d['id']: d for d in comu.llegeix('discs.json', [])}
comprova(xs['m1']['any_src'] == C.clau_fonts_any(xs['m1']) and xs['m1'].get('any_fonts', {}).get('MusicBrainz') == '1990'
         and xs['m1']['any'] == '2003' and xs['m1'].get('any_dub'), 'quan MusicBrainz torna a respondre, es torna a mirar (les fonts no coincideixen: no es toca)')
# 2c. anys que el programa ja havia canviat amb una sola font: tornen a l'any d'abans; els de dues fonts es queden
y = [{'id': 'r1', 'artista': 'a4', 'titol': 'Una Font', 'any': '1985', 'any_abans': '2003', 'any_ok': '1985', 'auto': ['any'], 'any_v': 1, 'discogs_release': 4, 'fonts': {'Discogs': 'x'}},
     {'id': 'r2', 'artista': 'a1', 'titol': 'Dues Fonts', 'any': '1990', 'any_abans': '1998', 'any_ok': '1990', 'auto': ['any'], 'any_v': 1, 'discogs_release': 1, 'fonts': dict(mb('1'), Discogs='x')},
     {'id': 'r3', 'artista': 'a4', 'titol': 'Canviat A Ma', 'any': '1987', 'any_abans': '2003', 'any_ok': '1985', 'auto': ['any'], 'any_v': 1, 'discogs_release': 4, 'fonts': {'Discogs': 'x'}}]
comu.desa('discs.json', y)
C.revisa_anys(50)
ys = {d['id']: d for d in comu.llegeix('discs.json', [])}
comprova(ys['r1']['any'] == '2003' and 'any_abans' not in ys['r1'] and 'any' not in ys['r1'].get('auto', []) and ys['r1'].get('any_dub'),
         f"any canviat amb una sola font: torna el d'abans (2003): {ys['r1']['any']}")
comprova(ys['r2']['any'] == '1990' and ys['r2'].get('any_abans') == '1998', 'any canviat amb dues fonts que coincideixen: es queda')
comprova(ys['r3']['any'] == '1987', 'any que has tocat tu després: no es toca')
comprova(C.anys_tornats().get('r1') and 'r4' not in C.anys_tornats(), "anys_tornats(): els discos tornats a l'any d'abans, perquè el guardià torni també la carpeta")
fonts._mb = mb_caigut
comu.desa('discs.json', [{'id': 'r4', 'artista': 'a1', 'titol': 'MB Caigut', 'any': '1990', 'any_abans': '1998', 'any_ok': '1990', 'auto': ['any'], 'any_v': 1, 'discogs_release': 1, 'fonts': dict(mb('1'), Discogs='x')}])
C.revisa_anys(50)
r4 = comu.llegeix('discs.json', [])[0]
comprova(r4['any'] == '1990' and r4.get('any_abans') == '1998' and r4.get('any_v') == 1, 'MusicBrainz no respon: un any ja canviat no es torna enrere; es mirarà quan respongui')
fonts._mb = lambda p, **k: MB.get(p)
comprova('tornat' in open(os.path.join(tmp, 'anys_corregits.txt'), encoding='utf-8').read(), 'anys_corregits.txt apunta el retorn')
comu.desa('discs.json', list(ds.values()))

# 3. el guardià del format, amb un NAS fals
nas = os.path.join(tmp, 'nas')
os.makedirs(nas)
ident = {'Discogs': 'x'}
g = [
    {'id': 'g1', 'artista': 'a1', 'titol': 'Facelift', 'any': '1990', 'any_ok': '1990', 'fonts': ident, 'carpeta': 'Alice In Chains - 1998 - Facelift'},
    {'id': 'g2', 'artista': 'a4', 'titol': 'Ja Bo', 'any': '1985', 'any_ok': '1985', 'fonts': ident, 'carpeta': 'altre nom - 1984 - Ja Bo (Remaster)'},
    {'id': 'g3', 'artista': 'a2', 'titol': 'Dubte', 'any': '1995', 'fonts': ident, 'carpeta': 'Grup - 1991 - Dubte'},
    {'id': 'g4', 'artista': 'a2', 'titol': 'A Ma', 'any': '1993', 'any_ok': '1992', 'fonts': ident, 'carpeta': 'Grup - 1992 - A Ma'},
    {'id': 'g5', 'artista': 'a2', 'titol': 'Sense Format', 'any': '2001', 'any_ok': '2001', 'fonts': ident, 'carpeta': 'Sense Format'},
    {'id': 'g6', 'artista': 'a2', 'titol': 'Ocupat', 'any': '2000', 'any_ok': '2000', 'fonts': ident, 'carpeta': 'Grup - 1999 - Ocupat'},
]
for d in g:
    os.makedirs(os.path.join(nas, d['carpeta']))
os.makedirs(os.path.join(nas, 'Grup - 2000 - Ocupat'))
mt = {d['carpeta']: 1.0 for d in g}
inf = []
canvis = C.guardia_carpetes(g, nas, mt, artistes, inf)
gs = {d['id']: d['carpeta'] for d in g}
comprova(gs['g1'] == 'Alice In Chains - 1990 - Facelift' and os.path.isdir(os.path.join(nas, gs['g1'])), f"carpeta amb l'any bo: «{gs['g1']}»")
comprova(gs['g2'] == 'altre nom - 1985 - Ja Bo (Remaster)', f"només canvia l'any, la resta del nom es queda: «{gs['g2']}»")
comprova(gs['g3'] == 'Grup - 1991 - Dubte', 'any no comprovat amb les fonts: la carpeta no es toca')
comprova(gs['g4'] == 'Grup - 1992 - A Ma', 'any canviat a mà (no és el comprovat): la carpeta no es toca')
comprova(gs['g5'] == 'Grup - 2001 - Sense Format', f"carpeta sense format: «Artista - Any - Títol» amb l'any bo: «{gs['g5']}»")
comprova(gs['g6'] == 'Grup - 1999 - Ocupat' and any('Ocupat' in x for x in inf), 'si ja hi ha una carpeta amb el nom bo, no es toca i va a l\'informe')
comprova(canvis == 3, f'3 carpetes reanomenades: {canvis}')

# L'any de la reedició a les notes de l'edició (29/12/2026, 13th Floor Elevators / Collectables)
_ae = lambda notes, orig: C.any_edicio({'notes': notes, 'titol': ''}, orig) if C._ANY_CREDIT.search(notes) else ('', '')
comprova(_ae('Originally released in 1966 on International Artists.\n© All rights reserved 1993', '1966') == ('1993', 'credits'), '«© All rights reserved 1993»: reedició de 1993')
comprova(_ae('(c) Rhino Entertainment Company 2005', '1990') == ('2005', 'credits'), '«(c) Segell 2005»: reedició de 2005')
comprova(_ae('℗ & © 1993 Sony', '1966') == ('1993', 'credits'), '«℗ & © 1993»: com abans')
comprova(not C._ANY_CREDIT.search('© Collectables Records Corp. Recorded 1999'), 'un any d\'una altra frase no és el del ©')
comprova(not C._ANY_CREDIT.search('Copyright: 12 tracks, 2004'), 'una altra xifra pel mig: no val')

print('\nTOT OK' if not mal else f'\n{mal} FALLEN')
