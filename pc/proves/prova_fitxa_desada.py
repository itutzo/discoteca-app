"""Prova de control (29/12/2026, revisió de fiabilitat): desar una fitxa des del mòbil o des de la pàgina del PC no
pot esborrar les marques internes del programa ni tornar enrere el que ha completat la tasca mentrestant.
    python pc/proves/prova_fitxa_desada.py <carpeta del codi>
Fa servir una carpeta de dades temporal; totes les línies han de dir OK."""
import json, os, shutil, sys, tempfile

codi = os.path.abspath(sys.argv[1])
tmp = tempfile.mkdtemp(prefix='prova-desada-')
app = os.path.join(tmp, 'app')
shutil.copytree(codi, app)
sys.path.insert(0, app)
import comu      # noqa: E402

mals = 0


def comprova(cond, text):
    global mals
    print(('OK   ' if cond else 'MAL  ') + text)
    mals += 0 if cond else 1


# 1. Mòbil: un patch amb null per als camps que no són al formulari no esborra els camps interns
fitxa = {'id': 'nas1', 'artista': 'a1', 'titol': 'Disc', 'fonts': {'Discogs': 'u'}, 'versio': {'re': 1, 'any': '2009'},
         'falten': ['Tema'], 'ident_temes': 1, 'nas_t': 'x', 'est_v': 2, 'notes': 'vella', 'segell': 'S'}
comu.desa('discs.json', [dict(fitxa)])
os.makedirs(os.path.join(comu.DADES, 'mobil'), exist_ok=True)
patch = {'classificacio': '8.5', 'versio': None, 'falten': None, 'ident_temes': None, 'nas_t': None, 'est_v': None,
         'notes': None, 'segell': None}
with open(os.path.join(comu.DADES, 'mobil', '1-a.json'), 'w', encoding='utf-8') as f:
    json.dump({'tipus': 'disc', 'id': 'nas1', 'patch': patch}, f)
comu.aplica_canvis_mobil()
d = comu.llegeix('discs.json', [])[0]
comprova(d.get('classificacio') == '8.5', 'mòbil: la nota es desa')
comprova(all(k in d for k in ('versio', 'falten', 'ident_temes', 'nas_t', 'est_v')), 'mòbil: els camps interns es conserven')
comprova('notes' not in d and 'segell' not in d, 'mòbil: un camp del formulari buidat sí que s\'esborra')

# 2. PC: la pàgina tenia una còpia vella (pendent, sense fonts); la tasca ha completat el disc; l'usuari hi posa la nota
base = {'id': 'n2', 'artista': 'a1', 'titol': 'Disc', 'estat': 'pendent', 'temes': [['1', 'A', '', '', 0, 0]]}
fresc = {'id': 'n2', 'artista': 'a1', 'titol': 'Disc', 'fonts': {'Discogs': 'u'}, 'estil': 'Stoner Rock', 'any': '1999',
         'temes': [['1', 'A', 'Compositor', '', 0, 0]], 'auto': ['estil', 'any'], 'proc': '2026-12-29', 'dg_ok': 1}
rec = dict(base, classificacio='7.5', updatedAt='ara')
n = comu.fusiona_desada(fresc, rec, base)
comprova(n.get('classificacio') == '7.5', 'PC: la nota es desa')
comprova(n.get('fonts') and n.get('estil') == 'Stoner Rock' and n.get('any') == '1999' and n.get('dg_ok'),
         'PC: el que ha completat la tasca no es perd')
comprova('estat' not in n, 'PC: el disc no torna a «pendent»')
comprova(n['temes'][0][2] == 'Compositor', 'PC: els compositors nous es queden')
rec = dict(base, titol='Disc Bo'); rec.pop('estat')
n = comu.fusiona_desada(dict(fresc, estat='pendent'), rec, base)
comprova(n['titol'] == 'Disc Bo' and 'estat' not in n, 'PC: el que l\'usuari canvia o treu sí que es desa')
n = comu.fusiona_desada({'id': 'n3', 'dg_ok': 1, 'notes': 'x'}, {'id': 'n3', 'titol': 'T'}, None)
comprova(n.get('dg_ok') == 1 and n.get('titol') == 'T', 'PC: una pàgina antiga (sense base) desa com abans')

# 3. Passos llargs (guardià del NAS, lectura del NAS, col·lecció de Discogs): desen sobre l'arxiu d'ara (fase 2)
import completar as C      # noqa: E402
comu.desa('discs.json', [{'id': 'a', 'titol': 'A', 'carpeta': 'ca'}, {'id': 'b', 'titol': 'B'}, {'id': 'x', 'titol': 'X'}])
discs = comu.llegeix('discs.json', [])
abans = C.instantania(discs)
discs[0]['fmt_m'] = 5; discs[0]['carpeta'] = 'ca nova'; discs[0]['titol'] = 'A del programa'      # el programa
discs[:] = [d for d in discs if d['id'] != 'b'] + [{'id': 'c', 'titol': 'C nou'}]                # ajunta b i en crea c
ara = comu.llegeix('discs.json', [])                                                             # mentrestant, tu
ara[0]['classificacio'] = '8.5'; ara[0]['titol'] = 'A meu'
ara[:] = [d for d in ara if d['id'] != 'x']
comu.desa('discs.json', ara)
C.desa_fusionant(discs, abans)
fi = {d['id']: d for d in comu.llegeix('discs.json', [])}
comprova(fi['a'].get('classificacio') == '8.5' and fi['a']['titol'] == 'A meu', 'pas llarg: la nota i el títol posats mentrestant es queden')
comprova(fi['a'].get('fmt_m') == 5 and fi['a']['carpeta'] == 'ca nova', 'pas llarg: els canvis del programa es desen')
comprova('b' not in fi and 'c' in fi, 'pas llarg: fitxes ajuntades fora i fitxes noves dins')
comprova('x' not in fi, 'pas llarg: una fitxa que has esborrat mentrestant no torna')

shutil.rmtree(tmp, ignore_errors=True)
print('Tot correcte' if not mals else f'{mals} comprovacions han fallat: NO s\'ha d\'instal·lar')
sys.exit(1 if mals else 0)
