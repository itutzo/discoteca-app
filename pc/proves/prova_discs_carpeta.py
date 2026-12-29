# -*- coding: utf-8 -*-
"""Prova tancada (27/12/2026, Royal Blood): una carpeta amb diversos discos barrejats es parteix en una carpeta per
disc, i les carpetes d'un sol disc (també dobles, «Bonus CD», «Act 1/2») no es toquen. NAS fals en una carpeta
temporal; no toca dades, el NAS de debò ni internet.
Ús: python prova_discs_carpeta.py <carpeta del codi>   (totes les línies han de dir OK)"""
import sys, os, json, tempfile
sys.path.insert(0, sys.argv[1])
import comu
tmp = tempfile.mkdtemp(prefix='discs_carpeta_')
comu.DADES, comu.CARATULES, comu.COPIES, comu.REGISTRE = tmp, tmp, os.path.join(tmp, 'c'), os.path.join(tmp, 'r.txt')
os.makedirs(comu.COPIES)
import completar as C
comu.nas_connectat = lambda *a, **k: True
C.comu.nas_connectat = comu.nas_connectat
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


rb = [f"Royal Blood - Typhoons - {i:02d} - Tema {i} FLAC 24bit.flac" for i in range(1, 12)] + \
     [f"Royal Blood - Royal Blood - {i:02d} - Out {i}.flac" for i in range(1, 11)] + \
     [f"Royal Blood - How Did We Get So Dark - {i:02d} - Dark {i} MP3-320.mp3" for i in range(1, 11)] + \
     ["Royal Blood - Honeybrains - 01 - Honeybrains MP3-320.mp3", "cover.jpg"]
carpeta('Royal Blood', rb)
carpeta('Royal Blood - 2014 - Royal Blood', [f"Royal Blood - Royal Blood - {i:02d} - Out {i}.mp3" for i in range(1, 11)])
carpeta('Pride & Glory', [f"Pride & Glory - Pride & Glory - {i:02d} - X{i}.mp3" for i in range(1, 12)] +
        [f"Pride & Glory - Pride & Glory - Bonus CD - {i:02d} - Y{i}.mp3" for i in range(1, 6)])
carpeta('Southern Rock Opera', [f"Drive-By Truckers - Southern Rock Opera - Act {a} - {i:02d} - Z{a}{i}.mp3"
                                for a in (1, 2) for i in range(1, 6)])
carpeta('Barrejat', [f"Grup A - Disc A - {i:02d} - A{i}.mp3" for i in range(1, 5)] +
        [f"Grup B - Disc B - {i:02d} - B{i}.mp3" for i in range(1, 5)])
carpeta('Normal', [f"{i:02d} - Tema {i}.mp3" for i in range(1, 9)])
json.dump([{'id': 'nas1', 'artista': '1', 'titol': 'Royal Blood', 'carpeta': 'Royal Blood', 'auto': ['temes'],
            'temes': [[str(i), f'Tema {i}', '', '', 0, 0] for i in range(1, 30)]}],
          open(os.path.join(tmp, 'discs.json'), 'w', encoding='utf-8'))
json.dump({'1': 'Royal Blood'}, open(os.path.join(tmp, 'artistes.json'), 'w', encoding='utf-8'))
n = C.parteix_carpetes_discs(nas)
ara = set(os.listdir(nas))
comprova(n == 1, f'una sola carpeta partida ({n})')
comprova({'Royal Blood - Typhoons', 'Royal Blood - Royal Blood', 'Royal Blood - How Did We Get So Dark',
          'Royal Blood - Honeybrains'} <= ara, 'Royal Blood: una carpeta per disc')
comprova(len(os.listdir(os.path.join(nas, 'Royal Blood - Typhoons'))) == 11, 'Typhoons: 11 arxius')
comprova('Royal Blood' not in ara and any(x.startswith('Paperera duplicats') for x in os.listdir(tmp)),
         'la carpeta buida (amb la caràtula) és a la paperera de duplicats')
comprova(len(os.listdir(os.path.join(nas, 'Royal Blood - 2014 - Royal Blood'))) == 10, 'la carpeta bona del 2014 no es toca')
d = json.load(open(os.path.join(tmp, 'discs.json'), encoding='utf-8'))[0]
comprova(d['carpeta'] == 'Royal Blood - Royal Blood' and d.get('rellegeix'), 'la fitxa passa a la carpeta del seu disc i rellegeix els temes')
for c, k in (('Pride & Glory', 16), ('Southern Rock Opera', 10), ('Barrejat', 8), ('Normal', 8)):
    comprova(c in ara and len(os.listdir(os.path.join(nas, c))) == k, f'«{c}» no es toca')
print('\n' + ('TOT OK' if not mal else f'{mal} MAL'))
