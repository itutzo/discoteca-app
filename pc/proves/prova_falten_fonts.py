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
C.temes_carpeta = lambda d, complets=False: [[str(t[0]), t[1], '', '', 0, 0] if isinstance(t, tuple) else [str(i + 1), t, '', '', 0, 0] for i, t in enumerate(CARPETA[d['carpeta']])]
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
# Gun «Taking On The World (Deluxe Edition)»: la carpeta és el disc 2 (bonus) d'una edició de 3 discos
B2 = ['Prime Time', 'Dance', 'When You Love Somebody', 'Coming Home', 'Better Days (Live)', 'Back To Where We Started',
      'Where Do We Go?', "Don't Believe A Word", 'Better Days (12" Version)', 'Shame On You (Extended Remix)', 'Money (Extended Remix)']
B3 = ['Alpha Song', 'Live Two', 'Coming Home', 'Live Four', 'Live Five', 'Live Six', 'Live Seven', 'Live Eight', 'Live Nine', 'Live Ten', 'Coming Home', 'Live Twelve']
DLX = [{'n': f'{c}-{i + 1:02d}', 'titol': t} for c, ts in ((1, T), (2, B2), (3, B3)) for i, t in enumerate(ts)]
CARPETA['gun2'] = B2[:9] + ['Shame On You (Remixed By Andy Taylor)', 'Money (Estended Version)']
MB[k(7)] = [T, T + B2 + B3]
d = {'carpeta': 'gun2', 'titol': 'Taking On The World (Deluxe Edition)', 'fonts': rg(7)}
f = C.marca_falten(d, DLX, T)
comprova(d.get('disc_ed') == {'n': 2, 'de': 3}, 'disc 2 de 3: reconegut com un disc sencer de l\'edició')
comprova(sorted(f) == sorted(T) and not d.get('falten_dub'), 'disc 2 de 3: només «falten» els temes del disc original (CD1), confirmats')
comprova('Coming Home' not in f and len(d.get('extres_ed') or []) == 10 and 'Alpha Song' in d['extres_ed'], 'disc 2 de 3: el disc 3 en directe és informació, i «Coming Home» no falta')
x = {'id': 'g1', 'artista': 1, 'titol': 'Taking On The World', 'carpeta': 'gun1', 'temes': [[str(i + 1), t, '', '', 0, 0] for i, t in enumerate(T)]}
d.update(id='g2', artista=1)
C.falten_en_altra_carpeta([x, d], {'gun1': 1, 'gun2': 1})
comprova(not d.get('falten') and len((d.get('falten_altra') or {}).get('t') or []) == 10, 'disc 2 de 3: el disc original és a la carpeta del costat: no falta res')
# la carpeta del disc original enllaçada a la Deluxe: és el disc 1 i no hi falta res
CARPETA['gun1'] = T
d = {'carpeta': 'gun1', 'titol': 'Taking On The World', 'fonts': rg(7)}
f = C.marca_falten(d, DLX, T)
comprova(not f and not d.get('falten_dub') and d.get('disc_ed') == {'n': 1, 'de': 3}, 'disc 1 de 3 (el disc original): no hi falta res')
# un disc doble de debò amb només el primer disc: sí que falten els del segon
DD = [{'n': f'{c}-{i + 1:02d}', 'titol': t} for c, ts in ((1, T), (2, B2)) for i, t in enumerate(ts)]
MB[k(8)] = [T + B2]
d = {'carpeta': 'gun1', 'titol': 'Doble', 'fonts': rg(8)}
f = C.marca_falten(d, DD, T + B2)
comprova(len(f) == 11, 'disc doble original amb només el disc 1: falten els 11 del disc 2')

# MusicBrainz en pausa: el disc 3 mai és «no confirmat», i el disc 1 (a la carpeta del costat) tampoc hi queda
MB[k(7)] = 'caigut'
d = {'id': 'g2', 'artista': 1, 'carpeta': 'gun2', 'titol': 'Taking On The World (Deluxe Edition)', 'fonts': rg(7)}
f = C.marca_falten(d, DLX, T)
comprova(not f and len(d.get('falten_dub') or []) == 10 and len(d.get('extres_ed') or []) == 10, 'disc 2 de 3 sense MusicBrainz: el disc 3 és informació; el disc 1, no confirmat')
C.falten_en_altra_carpeta([x, d], {'gun1': 1, 'gun2': 1})
comprova(not d.get('falten_dub') and len((d.get('falten_altra') or {}).get('t') or []) == 10, 'disc 2 de 3 sense MusicBrainz: el disc 1 és a la carpeta del costat, no queda cap avís')
# dos discos amb els mateixos temes (CD + DVD): no falta res
CD2V = [{'n': f'{c}-{i + 1:02d}', 'titol': t} for c in (1, 2) for i, t in enumerate(T)]
MB[k(9)] = 'caigut'
d = {'carpeta': 'gun1', 'titol': 'Igual', 'fonts': rg(9)}
f = C.marca_falten(d, CD2V, T)
comprova(not f and not d.get('falten_dub') and not d.get('extres_ed'), 'edició amb dos discos iguals (CD i DVD): no hi falta res')

# 29/12/2026 14:10 (falsos avisos trobats: Mando Diao, HIM, Whiskeytown, Jack Bruce, Porno For Pyros; Pixies cert)
# A) pista de vídeo d'un CD amb el mateix títol que una cançó
CARPETA['vid'] = T
MB[k(1)] = [T]
d = {'carpeta': 'vid', 'titol': 'Disc', 'fonts': rg(1)}
f = C.marca_falten(d, dg(T) + [{'n': 'Video', 'titol': 'Charlie Song'}], T + ['Charlie Song'])
comprova(not f and not d.get('falten_dub') and not d.get('extres_ed'), 'Mando Diao / HIM: la pista «Video» amb el títol d\'una cançó no és cap cançó que falti')
comprova(C.pistes_de_musica([{'n': '1', 'titol': 'A'}, {'n': 'DVD1', 'titol': 'A'}, {'n': 'Video 2', 'titol': 'B'}]) == [{'n': '1', 'titol': 'A'}], 'pistes de vídeo i DVD fora de la llista')
# B) pista 0 repetida
CARPETA['zero'] = T
d = {'carpeta': 'zero', 'titol': 'Disc', 'fonts': rg(1)}
f = C.marca_falten(d, [{'n': '0', 'titol': 'Bravo Song'}] + dg(T), T)
comprova(not f and not d.get('extres_ed') and not d.get('falten_dub'), 'Whiskeytown: una pista 0 amb el títol d\'una altra no falta ni és cap extra')
# C) arxiu del mateix número amb el títol semblant, i tros d'un medley dins del títol d'un arxiu
JB = ['Never Tell Your Mother', 'Weird Of Hermiston', "Sam Enchanted Dick Medley Sam's Sack Rill's Thrills", 'Born To Be Blue', 'Hokkh Blues']
CARPETA['jb'] = JB
d = {'carpeta': 'jb', 'titol': 'Things We Like', 'fonts': {'Discogs': 'x'}}
f = C.marca_falten(d, [{'n': 'A1', 'titol': JB[0]}, {'n': 'A2', 'titol': JB[1]}, {'n': 'A3.a', 'titol': "Sam's Sack"}, {'n': 'A3.b', 'titol': "Rill's Thrills"}, {'n': 'A4', 'titol': JB[3]}, {'n': 'B1', 'titol': 'Hckhh Blues'}])
comprova(not f and not d.get('falten_dub') and not d.get('extres_ed'), 'Jack Bruce: «Hokkh Blues» és «Hckhh Blues» (mateix número) i el medley és un sol arxiu')
CARPETA['pfp'] = ['A Little Sadness'] + T[1:7]
d = {'carpeta': 'pfp', 'titol': 'Disc', 'fonts': {'Discogs': 'x'}}
f = C.marca_falten(d, dg(['Sadness'] + T[1:]))
comprova('Sadness' not in (d.get('falten_dub') or []) and (d.get('falten_dub') or []) == T[7:], 'Porno For Pyros: «A Little Sadness» és «Sadness»; els temes 8-10 sí que queden avisats (sense confirmar)')
# no s'ha de perdre un avís cert: Pixies, falta l'arxiu 10
PX = [f'Tema {x}' for x in ('Trompe', 'Planet', 'Alec', 'Sad Punk', 'Head On', 'U-Mass', 'Palace', 'Letter', 'Bird Dream', 'Space (I Believe In)', 'Subbacultcha', 'Distance', 'Lovely Day', 'Motorway', 'Navajo')]
CARPETA['px'] = PX[:9] + PX[10:]
C.temes_carpeta = lambda d, complets=False: ([[str(i + 1 + (i >= 9)), t, '', '', 0, 0] for i, t in enumerate(CARPETA[d['carpeta']])] if d['carpeta'] == 'px' else [[str(i + 1), t, '', '', 0, 0] for i, t in enumerate(CARPETA[d['carpeta']])])
MB[k(4)] = [PX]
d = {'carpeta': 'px', 'titol': 'Disc', 'fonts': rg(4)}
f = C.marca_falten(d, dg(PX), PX)
comprova(f == [PX[9]] and d.get('falt_f2') == 'MusicBrainz', 'Pixies: falta l\'arxiu 10 i l\'avís es manté (confirmat)')
# AllMusic (llista enviada per l'Ignasi) com a segona font quan MusicBrainz no té el disc
d = {'carpeta': 'px', 'titol': 'Disc', 'fonts': {'Discogs': 'x'}, 'am': {'t': PX}}
f = C.marca_falten(d, dg(PX), PX)
comprova(f == [PX[9]] and d.get('falt_f2') == 'AllMusic' and not d.get('falten_dub'), 'sense MusicBrainz, la llista d\'AllMusic enviada confirma el tema que falta')
CARPETA['am2'] = T[:8]
d = {'carpeta': 'am2', 'titol': 'Disc', 'fonts': {'Discogs': 'x'}, 'am': {'t': T[:8]}}
f = C.marca_falten(d, dg(T))
comprova(not f and not d.get('falten_dub') and len(d.get('extres_ed') or []) == 2, 'AllMusic diu que el disc té els 8 temes de la carpeta: no hi falta res')

# 29/12/2026 (avisos sospitosos): llista duplicada, títols genèrics, edició que no és la de la carpeta
dup = [{'n': f'A{i+1}', 'titol': t} for i, t in enumerate(T[:5])] + [{'n': f'CD-{i+1}', 'titol': t} for i, t in enumerate(T[:5])]
comprova(len(C.pistes_de_musica(dup)) == 5, 'LP amb el CD dins: la mateixa llista dues vegades compta un sol cop')
comprova(len(C.pistes_de_musica(dg(T))) == len(T), 'una llista normal no es toca')
comprova(C.tema_de_farciment('Bonus Track') and C.tema_de_farciment('Ghost Light (HiddenTrack)') and C.tema_de_farciment('Untitled Bonus Track'),
         '«Bonus Track» i «(HiddenTrack)» no són cançons que falten')
comprova(not C.tema_de_farciment('Bonus') is None and not C.tema_de_farciment('Hidden Place') and not C.tema_de_farciment('Bonus Beats Blues'), 'títols de debò amb «Hidden»/«Bonus» es queden')
comprova(C.edicio_no_encaixa(T[:8], {'temes': dg(['Intro', 'Born 2 Da Bad', 'Straight Up Gangsta', 'Murder 1', 'Outro'])}), 'edició d\'un altre disc (cap tema igual): no encaixa')
comprova(not C.edicio_no_encaixa(T[:5], {'temes': dg(T)}), 'carpeta amb la meitat del disc: sí que encaixa (l\'avís de falten es manté)')

# 29/12/2026 (Monk «At Carnegie Hall»): sense segona font, els forats de la numeració dels arxius confirmen l'avís
C.temes_carpeta = lambda d, complets=False: [[str(t[0]), t[1], '', '', 0, 0] for t in CARPETA[d['carpeta']]]
CARPETA['forat'] = [(1, T[0]), (2, T[1]), (4, T[3]), (5, T[4]), (8, T[7])]
d = {'carpeta': 'forat', 'titol': 'Disc Sense Segona Font', '_art': 'Ningu', 'fonts': {'Discogs': 'x'}}
fonts.mb_grup_per_nom = lambda a, t: ''
f = C.marca_falten(d, dg(T[:9]), T[:9])
comprova(f == [T[2], T[5], T[6]] and d.get('falten_dub') == [T[8]] and d.get('falt_f2') == 'la numeració dels arxius',
         'sense segona font: els temes 3, 6 i 7 (forats de la numeració) falten de debò; el 9, del final, queda sense confirmar')
CARPETA['seguit'] = [(i + 1, t) for i, t in enumerate(T[:6])]
d = {'carpeta': 'seguit', 'titol': 'Disc Sense Segona Font', '_art': 'Ningu', 'fonts': {'Discogs': 'x'}}
f = C.marca_falten(d, dg(T[:8]), T[:8])
comprova(not f and len(d.get('falten_dub') or []) == 2, 'sense forats (falten els dos últims): continua sense confirmar')
CARPETA['altre_ordre'] = [(1, T[4]), (2, T[0]), (3, T[7]), (5, T[1]), (6, T[3])]
d = {'carpeta': 'altre_ordre', 'titol': 'Disc Sense Segona Font', '_art': 'Ningu', 'fonts': {'Discogs': 'x'}}
f = C.marca_falten(d, dg(T[:9]), T[:9])
comprova(not f, 'arxius numerats en un altre ordre que el disc: els forats no proven res')

# 29/12/2026 (Monk «At Carnegie Hall»): falten els últims temes, sense forats; la llista de la fitxa (Access) els porta
ACCESS = [[str(i + 1), t, '', '', 0, 0] for i, t in enumerate(T[:8])]
d = {'carpeta': 'seguit', 'titol': 'Disc Sense Segona Font', '_art': 'Ningu', 'fonts': {'Discogs': 'x'}, 'temes': ACCESS}
f = C.marca_falten(d, dg(T[:8]), T[:8])
comprova(f == [T[6], T[7]] and not d.get('falten_dub') and d.get('falt_f2') == 'la llista de la fitxa',
         'falten els dos últims i la fitxa de l\'Access els porta: confirmat per la llista de la fitxa')
d = {'carpeta': 'seguit', 'titol': 'Disc Sense Segona Font', '_art': 'Ningu', 'fonts': {'Discogs': 'x'}, 'temes': ACCESS, 'auto': ['temes']}
f = C.marca_falten(d, dg(T[:8]), T[:8])
comprova(not f and len(d.get('falten_dub') or []) == 2, 'la mateixa llista posada pel programa no confirma res')
d = {'carpeta': 'seguit', 'titol': 'Disc Sense Segona Font', '_art': 'Ningu', 'fonts': {'Discogs': 'x'}, 'temes': ACCESS[:6]}
f = C.marca_falten(d, dg(T[:8]), T[:8])
comprova(not f and len(d.get('falten_dub') or []) == 2, 'fitxa de l\'Access amb els mateixos temes que la carpeta: sense confirmar')
# Demolition 23: «-Final» enganxat al final de tots els temes; Bob Seger And The Silver Bullet Band
FIN = [t + '-Final' for t in T[:8]]
comprova(comu.treu_cua_repetida(FIN, 5) == T[:8], '«-Final» al final de tots els temes es treu')
comprova(comu.treu_cua_repetida(['Spider-Man', 'Ant-Man', 'Bat-Man', 'Other Song'], 3)[0] == 'Spider-Man', '«Spider-Man» es queda')
comprova(not C.edicio_no_encaixa(FIN, {'temes': dg(T[:8])}), 'carpeta amb «-Final» a cada tema: l\'edició encaixa')
comprova(comu.mateix_artista('Bob Seger', comu.sense_banda('Bob Seger And The Silver Bullet Band'))
         and comu.sense_banda('Hall & Oates') == 'Hall & Oates', '«X And The Banda» és el mateix músic; «Hall & Oates» no es parteix')

# Marc Broussard «Carencro»: 11 arxius «Blank Track» abans del tema amagat
comprova(C.tema_de_farciment('Blank Track') and C.tema_de_farciment('Blank Track 12') and not C.tema_de_farciment('Blank Generation'),
         '«Blank Track» és farciment; «Blank Generation» és una cançó')
comprova(not C.edicio_no_encaixa(T[:6] + ['Blank Track'] * 7, {'temes': dg(T[:6])}), 'carpeta amb pistes «Blank Track»: l\'edició encaixa')

print('\n' + ('TOT OK' if not mal else f'{mal} MAL'))
sys.exit(1 if mal else 0)
