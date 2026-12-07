# -*- coding: utf-8 -*-
"""Prova tancada dels grups amb un guionet al nom (07/12/2026, cas «Lo-Pro»). No toca dades, NAS ni internet.
Ús: python prova_guionet.py <carpeta del codi>   (totes les línies han de dir OK)"""
import sys, os, tempfile
sys.path.insert(0, sys.argv[1])
import comu
tmp = tempfile.mkdtemp(prefix='guionet_')
comu.DADES, comu.CARATULES, comu.COPIES, comu.REGISTRE = tmp, tmp, os.path.join(tmp, 'c'), os.path.join(tmp, 'r.txt')
os.makedirs(comu.COPIES)
import completar as C
mal = 0


def comprova(cond, text):
    global mal
    print(('OK   ' if cond else 'MAL  ') + text)
    mal += 0 if cond else 1


P = C.parteix_carpeta
comprova(P('Lo-Pro - Disintegration Effect (2013)', net=True)[0] == 'Lo-Pro', '«Lo-Pro - Disintegration Effect (2013)»: artista Lo-Pro')
comprova(P('Lo-Pro - 2013 - Disintegration Effect', net=True)[:2] == ('Lo-Pro', '2013'), '«Lo-Pro - 2013 - …»: com abans')
comprova(P('Blink-182 - Enema Of The State')[0] == 'Blink-182', '«Blink-182 - Enema Of The State»: artista Blink-182')
# els casos de control d'abans es llegeixen igual
comprova(P('2008-Jumpstart Diary')[0] == '2008', '«2008-Jumpstart Diary»: com abans (l\'any fa d\'artista)')
comprova(P('Acoustic Voodoo-MAD JUANA')[:3:2] == ('Acoustic Voodoo', 'MAD JUANA'), '«Acoustic Voodoo-MAD JUANA»: com abans')
comprova(P('Tad - 8-Way Santa [1991]', net=True)[0] == 'Tad', '«Tad - 8-Way Santa [1991]»: com abans')
comprova(P('Dozer - Call It Conspiracy')[:3:2] == ('Dozer', 'Call It Conspiracy'), 'carpeta normal: com abans')
N = comu.neteja_titols_temes
comprova(N(['Lo-Pro - Battle Song', 'Lo-Pro - Bow Down', 'Lo-Pro - Dig In'], 'Lo', 'Pro') ==
         ['Lo-Pro - Battle Song', 'Lo-Pro - Bow Down', 'Lo-Pro - Dig In'], 'temes «Lo-Pro - …» amb l\'artista mal partit: no es tallen')
comprova(N(['Lo-Pro - Battle Song', 'Lo-Pro - Bow Down', 'Lo-Pro - Dig In'], 'Lo-Pro', 'Disintegration Effect') ==
         ['Battle Song', 'Bow Down', 'Dig In'], 'temes «Lo-Pro - …» amb l\'artista bo: es treu el grup')
comprova(N(['Dozer-Rising', 'Dozer-Hail The Dude', 'Dozer-Big Sky Theory'], 'Dozer', 'Call It Conspiracy') ==
         ['Rising', 'Hail The Dude', 'Big Sky Theory'], '«Dozer-Rising»: com abans')
T, _ = comu.temes_nets(['Lo-Pro - Battle Song', 'Lo-Pro - Bow Down', 'Lo-Pro - Dig In'])
comprova(T == ['Battle Song', 'Bow Down', 'Dig In'], 'temes_nets: «Lo-Pro - Battle Song» -> «Battle Song»')
comprova(C.cua_guionet(['Pro - Battle Song', 'Pro - Bow Down', 'Pro - Dig In'], 'Lo-Pro') == ['Battle Song', 'Bow Down', 'Dig In'],
         'reparació: «Pro - Battle Song» (tallat abans) -> «Battle Song»')
comprova(C.cua_guionet(['Pro - Battle Song', 'Dig In', 'Farewell'], 'Lo-Pro') == ['Pro - Battle Song', 'Dig In', 'Farewell'],
         'reparació: només si la majoria de temes ho porten')
comprova(C.cua_guionet(['Back In Black', 'Hells Bells'], 'AC/DC') == ['Back In Black', 'Hells Bells'], 'sense guionet: res')
# reparació de les fitxes ja creades amb l'artista partit («Lo - 2003 - Lo-Pro»): es tornen a completar
comu.desa('artistes.json', {'1': 'Lo', '2': 'Dozer'})
comu.desa('discs.json', [
    {'id': 'nas1', 'artista': '1', 'titol': 'Lo-Pro', 'carpeta': 'Lo - 2003 - Lo-Pro', 'auto': ['titol'],
     'fonts': {'Discogs': 'https://www.discogs.com/release/1332040-Lo-Pro-Lo-Pro'}},
    {'id': 'nas2', 'artista': '2', 'titol': 'Call It Conspiracy', 'carpeta': 'Dozer - 2003 - Call It Conspiracy',
     'auto': ['titol'], 'fonts': {'Discogs': 'https://www.discogs.com/release/5-Dozer-Call-It-Conspiracy'}}])
C.repara_guionet()
R = {d['id']: d for d in comu.llegeix('discs.json', [])}
comprova(R['nas1'].get('reintenta') and not R['nas2'].get('reintenta'), 'reparació: «Lo - 2003 - Lo-Pro» es torna a completar; un disc normal no')
print('\nTot correcte' if not mal else f'\n{mal} comprovacions han fallat: NO s\'ha d\'instal·lar')
sys.exit(1 if mal else 0)
