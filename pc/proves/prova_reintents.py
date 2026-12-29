# -*- coding: utf-8 -*-
"""Prova tancada dels reintents de fonts (07/12/2026, cas «Furiosity» de Monster Truck). Fonts falses, dades a una
carpeta temporal; no toca ni les dades ni el NAS ni internet. Comprova que:
  1. si MusicBrainz no respon (503) o una caràtula no es pot baixar, el disc queda marcat (`font_fallada`) i es torna
     a completar sol a la segona passada de la mateixa tanda, sense haver de prémer «Completa aquest disc»;
  2. un disc que MusicBrainz no té (sense error) no es repeteix ni queda marcat;
  3. si la font continua sense respondre, es torna a provar a la passada següent i, després de REINTENTS_FONT
     intents, es deixa (no es repeteix cada dia per sempre);
  4. un error de les fonts no marca el disc com a «no trobat».
Ús: python prova_reintents.py <carpeta del codi>   (totes les línies han de dir OK)"""
import sys, os, json, tempfile
sys.path.insert(0, sys.argv[1])
import comu
tmp = tempfile.mkdtemp(prefix='reintents_')
comu.DADES, comu.CARATULES, comu.COPIES, comu.REGISTRE = tmp, tmp, os.path.join(tmp, 'c'), os.path.join(tmp, 'r.txt')
os.makedirs(comu.COPIES)
comu.MB_ESTAT = os.path.join(tmp, 'musicbrainz.json')     # el torn i la pausa compartits, aquí a part
comu.nas_connectat = lambda *a, **k: False
import fonts
import completar as C

JPG = b'\xff\xd8\xff' + b'\0' * 100
TEMES = ['Old Train', 'The Lion', 'Power Of The People', 'Sweet Mountain River']
T = lambda: [[str(i + 1), t, '', '', 0, 0] for i, t in enumerate(TEMES)]
estat = {'mb_cau': 0, 'cv_cau': 0}


def dg_fals(art, titol, *a, **k):
    return {'id': 1, 'url': 'https://www.discogs.com/release/1', 'titol': titol, 'artista': art, 'segell': 'Dine Alone',
            'any': '2013', 'pais': 'Canada', 'generes': ['Rock'], 'estils': ['Hard Rock'], 'caratula': 'https://img/dg.jpg',
            'temes': [{'n': str(i + 1), 'titol': t, 'compositors': [], 'durada': '3:00'} for i, t in enumerate(TEMES)],
            'credits': [('Jon Harvey', 'Vocals, Bass')]}


def mb_fals(art, titol, **k):
    if titol == 'Sense MB':
        return None                      # MusicBrainz no el té: no és cap error
    if estat['mb_cau'] > 0:
        estat['mb_cau'] -= 1
        fonts._mb_caigut[0] = 0          # la prova no s'espera 5 minuts
        raise fonts.ErrorHTTP(503)
    return {'url': 'https://musicbrainz.org/release-group/x', 'any': '2013', 'generes': ['hard rock'],
            'temes': [{'n': str(i + 1), 'titol': t, 'compositors': ['Monster Truck'], 'durada': '3:00'} for i, t in enumerate(TEMES)],
            'credits': [], 'caratula': 'https://img/caa.jpg'}


def baixa_fals(url):
    if estat['cv_cau'] > 0:
        estat['cv_cau'] -= 1
        return None
    return JPG


C.DG.cerca = dg_fals
C.DG.cerca_aprox = lambda *a, **k: None
C.DG.cerca_relacionat = lambda *a, **k: None
C.DG.membres = lambda *a, **k: []
C.millor_edicio = lambda temes, dg: dg
fonts.musicbrainz = mb_fals
fonts.descarrega = baixa_fals
C.mb_encaixa = lambda *a, **k: True
CARATULA_APPLE = C.caratula_apple
C.caratula_apple = lambda d, *a: (d.__setitem__('cv_ap', C.AVUI), False)[1]
C.caratula_apple = lambda d, *a, **k: (d.__setitem__('cv_ap', C.AVUI), False)[1]
C.recomana = lambda *a, **k: None
C.fonts_estil = lambda *a, **k: {}
C.bitrate_estimat = lambda *a, **k: '320'
C.corregeix_temes = lambda *a, **k: False
C.marca_falten = lambda *a, **k: None
C.time.sleep = lambda s: None

artistes = {'1': 'Monster Truck'}
discs = [{'id': 'nas1', 'artista': '1', 'titol': 'Furiosity', 'any': '2013', 'estat': 'pendent', 'temes': T(), 'auto': ['titol']},
         {'id': 'nas2', 'artista': '1', 'titol': 'Sense MB', 'any': '2013', 'estat': 'pendent', 'temes': T(), 'auto': ['titol']}]
comu.desa('artistes.json', artistes)
comu.desa('discs.json', discs)
mal = 0


def comprova(cond, text):
    global mal
    print(('OK   ' if cond else 'MAL  ') + text)
    mal += 0 if cond else 1


def disc(id_):
    return next(d for d in comu.llegeix('discs.json', []) if d['id'] == id_)


# 1. MusicBrainz cau al primer intent i la caràtula no es pot baixar: la segona passada ho completa tot
estat.update(mb_cau=1, cv_cau=3)
C.tanda('pendents', 300)
d1, d2 = disc('nas1'), disc('nas2')
comprova('MusicBrainz' in d1.get('fonts', {}), 'Furiosity: MusicBrainz posat a la segona passada')
comprova(d1.get('caratula') is True, 'Furiosity: caràtula posada a la segona passada')
comprova(all(t[2] for t in d1['temes']), 'Furiosity: compositors posats a la segona passada')
comprova(not d1.get('font_fallada') and not d1.get('reintenta') and not d1.get('fall_n'), 'Furiosity: sense marques de reintent')
comprova(not d2.get('font_fallada') and not d2.get('reintenta'), '«Sense MB»: MusicBrainz no el té i no es repeteix')
comprova(not d1.get('no_trobat'), 'Furiosity: no queda com a «no trobat»')

# 2. MusicBrainz no respon mai: queda marcat i es repeteix a cada passada, com a molt REINTENTS_FONT vegades
for d in discs:
    d.update(estat='pendent', temes=T())
    for k in ('fonts', 'caratula', 'cv', 'proc', 'auto'):
        d.pop(k, None)
comu.desa('discs.json', discs)
estat.update(mb_cau=10 ** 6, cv_cau=0)
C.tanda('pendents', 300)
d1 = disc('nas1')
comprova(d1.get('font_fallada') == ['MusicBrainz'] and d1.get('reintenta'), 'MusicBrainz caigut: marcat per tornar-hi a la passada següent')
comprova(d1.get('fall_n') == 1, 'MusicBrainz caigut: un sol intent per dia (la segona passada no en gasta cap més)')
for _ in range(3):
    C.tanda('pendents', 300)
d1 = disc('nas1')
comprova(d1.get('fall_n') == 1 and d1.get('reintenta'), 'tres passades més el mateix dia: continua sent un intent')
C.tanda('disc', 1, 'nas1')
comprova(disc('nas1').get('fall_n') == 1, '«Completa aquest disc» no gasta intents')
# dies següents: després de REINTENTS_FONT dies sense resposta ja no es prova cada dia, però sí cada setmana
def canvia(**camps):
    dd = comu.llegeix('discs.json', [])
    for d in dd:
        if d['id'] == 'nas1':
            d.update(camps)
    comu.desa('discs.json', dd)
for i in range(C.REINTENTS_FONT):
    canvia(fall_d='un altre dia')
    C.tanda('pendents', 300)
d1 = disc('nas1')
comprova(not d1.get('reintenta') and d1.get('font_fallada') and d1.get('fall_proper', '') > C.AVUI,
         f'després de {C.REINTENTS_FONT} dies ja no es repeteix cada dia: data de la propera prova')
canvia(fall_d='un altre dia')
C.tanda('pendents', 300)
comprova(disc('nas1').get('fall_d') == 'un altre dia', 'abans de la data no es torna a provar')
canvia(fall_proper=C.AVUI)
C.tanda('pendents', 300)
d1 = disc('nas1')
comprova(d1.get('fall_d') == C.AVUI and d1.get('fall_proper', '') > C.AVUI, 'arribada la data es torna a provar sol (cada setmana), no queda aparcat 90 dies')
pend = [d for d in comu.llegeix('discs.json', []) if d.get('reintenta')]
comprova(not pend, 'cap disc es repeteix cada dia per sempre')
estat.update(mb_cau=0)
C.tanda('disc', 1, 'nas1')
d1 = disc('nas1')
comprova('MusicBrainz' in d1.get('fonts', {}) and not d1.get('font_fallada') and not d1.get('fall_n') and not d1.get('fall_proper'),
         '«Completa aquest disc» quan MusicBrainz torna: tot net')

# 2b. MusicBrainz en pausa (ha dit 503 fa poc, des d'aquest procés o un altre): no s'hi pregunta, no gasta intents i
#     la segona passada no s'hi espera 5 minuts ni repeteix els discos (07/12/2026, agilitat)
def mb_pausa(art, titol, **k):
    raise fonts.MBEnPausa()
for d in discs:
    d.update(estat='pendent', temes=T())
    for k in ('fonts', 'caratula', 'cv', 'proc', 'auto', 'font_fallada', 'reintenta', 'fall_n'):
        d.pop(k, None)
comu.desa('discs.json', discs)
fonts.musicbrainz = mb_pausa
comu.mb_caigut(marca=True)
esperes = []
C.time.sleep = lambda s: esperes.append(s)
C.tanda('pendents', 300)
C.time.sleep = lambda s: None
d1 = disc('nas1')
comprova(d1.get('reintenta') and not d1.get('fall_n'), 'MusicBrainz en pausa: es tornarà a provar sense gastar intents')
comprova(not [s for s in esperes if s > 90], 'MusicBrainz en pausa: la tanda no s\'espera més de 90 s')
comprova(not d1.get('no_trobat'), 'MusicBrainz en pausa: no queda com a «no trobat»')
comu._mb_desa({})
fonts._mb_caigut[0] = 0
comprova(fonts.mb_pausa() == 0, 'sense 503 recent no hi ha pausa')
comu.mb_caigut(marca=True)
comprova(15 < fonts.mb_pausa() <= 20, 'un 503 d\'un altre procés també posa la pausa aquí (20 s el primer)')
# 29/12/2026: pausa esglaonada (20 s, 60 s, 5 minuts) i torna a començar quan MusicBrainz respon
comu.mb_caigut(marca=True)
comprova(55 < fonts.mb_pausa() <= 60, 'segon 503 seguit: pausa de 60 s')
comu.mb_caigut(marca=True)
comprova(fonts.mb_pausa() > 290, 'tercer 503 seguit: pausa de 5 minuts')
comu.mb_be()
comu.mb_caigut(marca=True)
comprova(15 < fonts.mb_pausa() <= 20, 'després d\'una resposta bona, la pausa torna a començar per la curta')
comu._mb_desa({})
fonts.musicbrainz = mb_fals

# 3. Disc que no és a Discogs ni a MusicBrainz però sí a Apple Music (Wiser Time «All Fired Up», 07/12/2026): si Apple
#    Music té els mateixos temes, el disc queda identificat (font Apple Music, surt de Pendents) i agafa la caràtula;
#    si els temes no coincideixen, no es toca
import so
C.caratula_apple = CARATULA_APPLE
C.DG.cerca = lambda *a, **k: None
C.DG.cerca_per_temes = lambda *a, **k: None
C.DG.artista_per_titol = lambda *a, **k: None
fonts.musicbrainz = lambda a, t, **k: None
ALB = {'artworkUrl100': 'https://img/100x100bb.jpg', 'collectionViewUrl': 'https://music.apple.com/x?uo=4',
       'releaseDate': '2024-05-01T00:00:00Z', 'trackCount': 4, 'collectionId': 99, 'primaryGenreName': 'Rock'}
so.busca_album = lambda a, t: (dict(ALB), 'es')
so.temes_album = lambda i, p: list(TEMES)
estat.update(mb_cau=0, cv_cau=0)
artistes['2'] = 'Wiser Time'
ALTRES = [[str(i + 1), t, '', '', 0, 0] for i, t in enumerate(['Uno', 'Dos', 'Tres', 'Cuatro'])]
nou = lambda id_, **k: dict({'id': id_, 'artista': '2', 'titol': 'All Fired Up', 'any': '2024', 'estat': 'pendent',
                             'temes': T(), 'auto': ['titol'], 'carpeta': ''}, **k)
discs = [nou('nas3'), nou('nas4', temes=ALTRES), nou('nas5', temes=T() + ALTRES + ALTRES),
         nou('nas6', caratula=True, cv=1, cv_font='https://music.apple.com/x', genere='')]
comu.desa('artistes.json', artistes)
comu.desa('discs.json', discs)
C.tanda('pendents', 300)
d3, d4, d5, d6 = disc('nas3'), disc('nas4'), disc('nas5'), disc('nas6')
comprova(d3.get('caratula') is True and (d3.get('fonts') or {}).get('Apple Music') == 'https://music.apple.com/x',
         'mateixos temes a Apple Music: caràtula i font Apple Music')
comprova(d3.get('estat') != 'pendent' and not d3.get('no_trobat') and not d3.get('cv_font'), '... i surt de Pendents')
comprova(not d4.get('caratula') and d4.get('estat') == 'pendent' and not d4.get('fonts'), 'temes diferents: no es toca')
comprova(not d5.get('caratula') and d5.get('estat') == 'pendent', 'Apple Music amb molts menys temes: no es toca')
comprova(d6.get('estat') != 'pendent' and (d6.get('fonts') or {}).get('Apple Music') and not d6.get('cv_font'),
         'disc que ja tenia la caràtula d\'Apple Music (Wiser Time): surt de Pendents')
comprova(d6.get('genere') == 'Rock' and 'genere' in d6.get('auto', []), '... i agafa el gènere d\'Apple Music si no en tenia')
print('\nTot correcte' if not mal else f'\n{mal} comprovacions han fallat: NO s\'ha d\'instal·lar')
sys.exit(1 if mal else 0)

# Crèdits generals de Discogs (29/12/2026, Gun «Taking On The World (Deluxe Edition)», 3 CD): un «Written-By» sense
# pistes no val per a tots els temes d'una edició de diversos discos
_g = [{'name': 'Giuliano Gizzi', 'role': 'Written-By', 'tracks': ''}, {'name': 'Mark Rankin (2)', 'role': 'Written-By', 'tracks': ''}]
comprova(fonts.credits_per_pista(_g, ['1-1', '1-2', '2-1', '2-2']) == {}, 'crèdit general sense pistes: no s\'aplica a una edició de diversos discos (Gun Deluxe)')
comprova(fonts.credits_per_pista(_g, ['1', '2'])['2'] == ['Giuliano Gizzi', 'Mark Rankin'], 'crèdit general sense pistes: sí en un disc sol')
comprova(fonts.credits_per_pista([{'name': 'A', 'role': 'Written-By', 'tracks': '2-1 to 2-2'}], ['1-1', '2-1', '2-2']) == {'2-1': ['A'], '2-2': ['A']}, 'crèdit amb pistes: només les que diu, també en un disc doble')
print('Crèdits generals: fet')
