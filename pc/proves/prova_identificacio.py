# -*- coding: utf-8 -*-
"""Prova en un entorn tancat (còpia de les dades, cap canvi al NAS): els 14 pendents i els casos ja resolts.
Ús: python prova.py <carpeta del codi> <sortida.json> [pendents|regressio|tot] [--sense-memoria] [--desa-referencia]

Prova àgil (norma de l'Ignasi, 27/12/2026: «les proves de control triguen massa»):
- Les respostes de Discogs, MusicBrainz, Apple Music i Last.fm es desen a %USERPROFILE%\\.discoteca\\prova_memoria.pkl
  (fora de Dropbox) i es fan servir 7 dies: només es pregunta a internet el que encara no s'ha preguntat. El que es
  prova és el programa, no les fonts, i cada cas es continua buscant sencer. --sense-memoria ho pregunta tot de nou.
- El resultat del programa instal·lat es desa a %USERPROFILE%\\.discoteca\\prova_referencia.json
  (--desa-referencia, després d'instal·lar) i no cal tornar-lo a provar: cada execució s'hi compara i diu «PAS ENRERE»
  si un cas que hi era OK ara falla."""
import sys, os, json, shutil, time, re, tempfile, pickle

ARGS = [a for a in sys.argv[1:] if not a.startswith('--')]
CODI, SORTIDA = ARGS[0], ARGS[1]
QUE = ARGS[2] if len(ARGS) > 2 else 'tot'
SENSE_MEMORIA = '--sense-memoria' in sys.argv
DESA_REF = '--desa-referencia' in sys.argv
CASA = os.path.join(os.path.expanduser('~'), '.discoteca')
MEMORIA = os.path.join(CASA, 'prova_memoria.pkl')
REFERENCIA = os.path.join(CASA, 'prova_referencia.json')
DIES_MEMORIA = 7
SCR = os.path.dirname(os.path.abspath(__file__))
REAL = r'C:\Users\Usuario\Dropbox\Personal\Discoteca\dades'
NAS = r'C:\SynologyMusic\Mi Musica'
tmp = tempfile.mkdtemp(prefix="prova_")
for f in ('discs.json', 'artistes.json', 'ignorats.json', 'migracions.json'):
    shutil.copy2(os.path.join(REAL, f), os.path.join(tmp, f))
os.makedirs(os.path.join(tmp, 'car'), exist_ok=True)

sys.path.insert(0, CODI)
import comu
comu.DADES = tmp
comu.CARATULES = os.path.join(tmp, 'car')
comu.COPIES = os.path.join(tmp, 'copies')
os.makedirs(comu.COPIES, exist_ok=True)
comu.REGISTRE = os.path.join(tmp, 'registre.txt')
comu.nas_connectat = lambda *a, **k: False
renames = []
os.rename = lambda a, b: renames.append((a, b))          # mai es reanomena res
import fonts
fonts.descarrega = lambda url: None

# memòria de les respostes de les fonts entre execucions (vegeu el principi)
try:
    _mem = {} if SENSE_MEMORIA else pickle.load(open(MEMORIA, 'rb'))
except Exception:
    _mem = {}
_mem = {k: v for k, v in _mem.items() if time.time() - v[0] < DIES_MEMORIA * 86400}
_stat = {'memoria': 0, 'internet': 0}
_get = fonts.get


def _get_memoria(url, headers=None, json_=False, binari=False, intents=3):
    if binari:
        return _get(url, headers=headers, json_=json_, binari=binari, intents=intents)
    k = (url, json_)
    if k in _mem:
        _stat['memoria'] += 1
        return _mem[k][1]
    r = _get(url, headers=headers, json_=json_, binari=binari, intents=intents)   # un error no es desa
    _stat['internet'] += 1
    _mem[k] = (time.time(), r)
    return r


fonts.get = _get_memoria
_mb = fonts._mb


def _mb_memoria(path, **q):
    # una consulta ja desada no depèn de la pausa de MusicBrainz
    q2 = dict(q, fmt='json')
    k = (fonts.MB + path + '?' + fonts.urllib.parse.urlencode(q2), True)
    if k in _mem:
        _stat['memoria'] += 1
        return _mem[k][1]
    return _mb(path, **q)


fonts._mb = _mb_memoria


def desa_memoria():
    try:
        os.makedirs(CASA, exist_ok=True)
        pickle.dump(_mem, open(MEMORIA + '.tmp', 'wb'))
        os.replace(MEMORIA + '.tmp', MEMORIA)
    except Exception as e:
        print('No he pogut desar la memòria de la prova:', e)
import completar as C
C.recomana = lambda *a, **k: None
C.bitrate_estimat = lambda *a, **k: None
_et = C.etiqueta_mp3
C.etiqueta_mp3 = lambda ruta: {} if ruta.lower().startswith(NAS.lower()) else _et(ruta)   # mai s'obren els MP3 del NAS

out = {'renames': renames}


def resum(d, artistes):
    return {'artista': artistes.get(str(d.get('artista')), ''), 'titol': d.get('titol'), 'any': d.get('any'),
            'discogs': (d.get('fonts') or {}).get('Discogs'), 'mb': (d.get('fonts') or {}).get('MusicBrainz'),
            'estat': d.get('estat'), 'carpeta': d.get('carpeta'), 'apple': (d.get('fonts') or {}).get('Apple Music')}


if QUE in ('pendents', 'tot'):
    discs0 = C.llegeix('discs.json', [])
    pend_ids = [d['id'] for d in discs0 if d.get('estat') == 'pendent']
    try:
        out['duplicats'] = C.elimina_duplicats()
    except Exception as e:
        out['duplicats'] = repr(e)
    try:
        out['repara'] = C.repara_pendents() if hasattr(C, 'repara_pendents') else 'no existeix'
    except Exception as e:
        out['repara'] = repr(e)
    artistes = C.llegeix('artistes.json', {})
    discs = C.llegeix('discs.json', [])
    estils = {C.N(d['estil']): d['estil'] for d in discs if d.get('estil')}
    per_id = {d['id']: d for d in discs}
    res = {}
    for i in pend_ids:
        d = per_id.get(i)
        if not d:
            res[i] = {'ajuntat': True, 'abans': next(resum(x, C.llegeix('artistes.json', {})) for x in discs0 if x['id'] == i)}
            continue
        try:
            if not (d.get('fonts') or {}).get('Discogs'):
                # primer com si el NAS no respongués (només completa(), sense llegir res de la carpeta)
                for k in ('id_temes', 'art_dg', 'no_trobat'):
                    d.pop(k, None)
                C.completa(d, artistes, estils)
                if not d.get('fonts') and C.artista_de_etiquetes(d, NAS, artistes):
                    C.completa(d, artistes, estils)
        except Exception as e:
            import traceback; traceback.print_exc()
            res[i] = {'error': repr(e)}
            continue
        res[i] = resum(d, artistes)
    out['pendents'] = res
    json.dump(out, open(SORTIDA, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

# ---------------- casos ja resolts: carpeta amb el nom original i els arxius d'ara (arxius buits en una carpeta falsa)
CASOS = [
    ('1989 - God\'s Balls', 'Tad - 1989 - God\'s Balls', 'Tad', "God's Balls"),
    ('Noiseworks', 'Noiseworks - 1987 - Noiseworks', 'Noiseworks', 'Noiseworks'),
    ('Touch', 'Noiseworks - 1988 - Touch', 'Noiseworks', 'Touch'),
    ('Copper Blue (1992) - [320]', 'Sugar - 1992 - Copper Blue', 'Sugar', 'Copper Blue'),
    ('Sons Of Texas - Baptized In The Rio Grande (2015)-Texas,US (Groove Metal)', 'Sons Of Texas - 2015 - Baptized In The Rio Grande', 'Sons Of Texas', 'Baptized In The Rio Grande'),
    ('2008-Jumpstart Diary', 'Russell Morris - 2008 - Jumpstart Diary', 'Russell Morris', 'Jumpstart Diary'),
    ('Stone Machine - American Honey (2012)-West Virginia,US', 'Stone Machine - 2012 - American Honey', 'Stone Machine', 'American Honey'),
    ('Guns Of Gold - 2006', 'The Fumes - 2006 - Guns Of Gold', 'The Fumes', 'Guns Of Gold'),
    ('Tad - 8-Way Santa [1991]', 'Tad - 1991 - 8-Way Santa', 'Tad', '8-Way Santa'),
    ('Thelonious Monster - Beautiful Mess', 'Thelonious Monster - 1992 - Beautiful Mess', 'Thelonious Monster', 'Beautiful Mess'),
    ('Hollywood Rose - The Roots Of Guns N\' Roses', 'Hollywood Rose - 2004 - The Roots Of Guns N\' Roses', 'Hollywood Rose', "The Roots Of Guns N' Roses"),
    ('Brides of Destruction - Here Come the Brides', 'Brides of Destruction - 2004 - Here Come The Brides', 'Brides Of Destruction', 'Here Come The Brides'),
    ('Glenn Proudfoot - Fire & Rain', 'Glenn Proudfoot - 2017 - Fire & Rain', 'Glenn Proudfoot', 'Fire & Rain'),
    ('Live - Throwing Copper', 'Live - 1994 - Throwing Copper', 'Live', 'Throwing Copper'),
    # els 14 pendents del 12/11/2026 (resolts el 13/11 amb la identificació robusta)
    ('California Breed - 2014 - California Breed', 'California Breed - 2014 - California Breed', 'California Breed', 'California Breed'),
    ('Dozer - Call it Conspiracy', 'Dozer - Call it Conspiracy', 'Dozer', 'Call It Conspiracy'),
    ('[1978] Rose Tattoo - Rose Tattoo', 'Rose Tattoo - Rose Tattoo', 'Rose Tattoo', 'Rose Tattoo'),
    ('High Water II', 'The Magpie Salute – High Water II', 'The Magpie Salute', 'High Water II'),
    ('Magpie Salute 2018 - High Water I    320', 'The Magpie Salute - 2018 - High Water I', 'The Magpie Salute', 'High Water I'),
    ('Magpie Salute, the 2017 - The magpipe Salute  FLAC', 'Magpie Salute, the 2017 - The magpipe Salute  FLAC', 'The Magpie Salute', 'The Magpie Salute'),
    ('Godspeed You Black Emperor! – Lift Your Skinny Fists Like Antennas To', 'Godspeed You Black Emperor! – Lift Your Skinny Fists Like Antennas To', 'Godspeed You Black Emperor!', 'Lift Your Skinny Fists Like Antennas To Heaven'),
    ('2010 - Love Is In The Missile', '2010 - Love Is In The Missile', 'Atom Smash', 'Love Is In The Missile'),
    ('In Vino Verilivicus MMXIX (Live) (2020)', 'In Vino Verilivicus MMXIX (Live) (2020)', "Tyla's Dogs D'Amour", 'In Vino Verilivicus'),
    ('Mothership Connection [1975]', 'Mothership Connection [1975]', 'Parliament', 'Mothership Connection'),
    # resolts el 14/11/2026 (carpetes noves del dia)
    ('2019 - One Man Gang', 'Michael Monroe - 2019 - One Man Gang', 'Michael Monroe', 'One Man Gang'),
    ('Bright Side of Dim', 'Mothership, The - 2014 - Bright Side Of Dim', 'The Mothership', 'Bright Side Of Dim'),
    ('Skin Of My teeth-MAD JUANA', 'Mad Juana - 1997 - Skin Of My Teeth', 'Mad Juana', 'Skin Of My Teeth'),
    ('Acoustic Voodoo-MAD JUANA', 'Acoustic Voodoo-MAD JUANA', 'Mad Juana', 'Acoustic Voodoo'),
    ('jetboy-2023 - Crate Diggin usa', 'jetboy-2023 - Crate Diggin usa', 'Jetboy', "Crate Diggin'"),
    ('jetboy-Feel The Shake usa', 'jetboy-Feel The Shake usa', 'Jetboy', 'Feel The Shake'),
    ('You, We See You Crawling (Live, 1990)', 'You, We See You Crawling (Live, 1990)', 'The Fartz', 'You, We See You Crawling'),
    # l'artista amb notes entre parèntesis ha de quedar net (14/11/2026)
    ('Grease Helmet (FIN,pre-Ajattara,Amorphis,Amoral) [glam,hard-rock] - 2012 - Grease Helmet',
     'Grease Helmet (FIN,pre-Ajattara,Amorphis,Amoral) [glam,hard-rock] - 2012 - Grease Helmet', 'Grease Helmet', 'Grease Helmet'),
    # 05/12/2026: codi de MusicBrainz al nom de la carpeta i arxius «Sponge_Recuerda Tu Muerte_01_Beef Relief»
    ('Recuerda Tu Muerte (df9ee6b2-c437-445a-8302-c8d2faf1fe45)', 'Recuerda Tu Muerte (df9ee6b2-c437-445a-8302-c8d2faf1fe45)',
     'Sponge', 'Recuerda Tu Muerte'),
    # 07/12/2026: grup amb un guionet al nom; abans quedava «Lo - 2003 - Lo-Pro» i els temes «Pro - Battle Song»
    ('Lo-Pro', 'Lo - 2003 - Lo-Pro', 'Lo-Pro', 'Lo-Pro'),
    ('Lo-Pro - Disintegration Effect (2013)', 'Lo-Pro - 2013 - Disintegration Effect', 'Lo-Pro', 'Disintegration Effect'),
    # 08/12/2026 («no troba aquests tres»): any enganxat al títol i disc incomplet (6 dels 12 temes); senzill de 2 temes
    # amb arxius «pod; Levee Walkers-12-Freedom Song»; carpeta sense el grup amb 4 dels 11 temes (.m4a). El títol del
    # senzill de Levee Walkers no es comprova (None): el que digui la font, però ha de ser de Levee Walkers.
    ('almighty, the - 1993 powertrippin', 'almighty, the - 1993 powertrippin', 'The Almighty', "Powertrippin'"),
    ('year P-Q', 'year P-Q', 'Levee Walkers', 'Freedom Song / Tears For The West'),
    # 09/12/2026: senzill de 2 temes amb convidat a Discogs («Levee Walkers Featuring Ayron Jones»)
    ('Levee Walkers (2017)', 'Levee Walkers (2017)', 'Levee Walkers', 'All Things Fade Away'),
    # Apple Music pot tenir aquests 4 temes com a EP propi («Stagger Lee»): només es comprova l'artista
    ('Stagger Lee', 'Stagger Lee', 'Marc Broussard', None),
    # 17/12/2026 («no troba 2»): arxius «# 01 Dogfood Sandwich» (marca «#» davant del número) en una carpeta amb un nom
    # que no és ni el grup ni el disc (Loveslug «Beef Jerky», 1990); i carpeta «1995 - Reloaded» sense el grup
    ('On The Turn', 'On The Turn', 'Loveslug', 'Beef Jerky'),
    ('1995 - Reloaded', 'Green Apple Quick Step - 1995 - Reloaded', 'Green Apple Quick Step', 'Reloaded'),
    # 21/12/2026: l'any entre parèntesis davant feia de nom del grup («(1994) - 1994 - In The Trees»)
    ('(1994)  - In The Trees', 'Watchmen, The - 1994 - In The Trees', 'The Watchmen', 'In The Trees'),
    ('McLaren Furnace Room', 'Watchmen, The - 1993 - McLaren Furnace Room', 'The Watchmen', 'McLaren Furnace Room'),
    # 27/12/2026: nom «d'escena» (artista-títol-any-grup de la baixada, guions baixos) i temes «…-how Bad-ccr»
    ('Midnight_To_Twelve-King_Of_Spain-2006-CCR', 'Midnight_To_Twelve-King_Of_Spain-2006-CCR', 'Midnight To Twelve', 'King Of Spain'),
    # 27/12/2026: maqueta en casset (només a MusicBrainz, sense portada enlloc); carpeta sense el grup
    ('Barenaked Recess', 'Barenaked Ladies - 1991 - Barenaked Recess', 'Barenaked Ladies', 'Barenaked Recess'),
    # 27/12/2026, discos incomplets: disc de versions amb el grup original darrere de cada tema i 7 dels 10 temes
    ('Cardboard Vampyres - 2004 - Live In New York', 'Cardboard Vampyres - 2004 - Live In New York', 'Cardboard Vampyres', None),
    # 29/12/2026: discos descarregats de nou (CD amb 83 pistes de silenci; arxius sense número de pista)
    ('Kerosene Hat (1993)', 'Cracker - 1993 - Kerosene Hat', 'Cracker', 'Kerosene Hat'),
    ('Last Splash', 'Breeders, The - 1993 - Last Splash', 'Breeders, The', 'Last Splash'),
    ('Thelonious Monk Quartet With John Coltrane - 1957 - Thelonius Monk Quartet With John Coltrane At Caranje Hall',
     'Thelonious Monk Quartet With John Coltrane - 1957 - Thelonius Monk Quartet With John Coltrane At Caranje Hall',
     'Thelonious Monk Quartet With John Coltrane', None),
    ("Gov't Mule - 2002 - The Deep End, Vol. 2", "Gov't Mule - 2002 - The Deep End, Vol. 2", "Gov't Mule", None),
]


# fitxes antigues reals (id de discs.json, nom per a l'informe) que s'han de trobar sense canviar-ne el nom
ANTIGUES = [(200, "Gov't Mule - The Deep End, Vol. 2 (fitxa de l'Access)"),
            (652, "Thelonious Monk - At Carnegie Hall (fitxa de l'Access)")]


def carpeta_ara(ara, art, tit):
    """La carpeta d'avui al NAS (pot haver canviat de nom des que es va afegir el cas)."""
    if os.path.isdir(os.path.join(NAS, ara)):
        return ara
    for c in os.listdir(NAS):
        if C.N(art) in C.N(c) and C.NT(tit or '') in C.NT(c):
            return c
    return ara


def casos_extra():
    """Discos dobles i carpetes normals ja trobades: es busquen tal com estan ara."""
    discs = json.load(open(os.path.join(REAL, 'discs.json'), encoding='utf-8'))
    ar = json.load(open(os.path.join(REAL, 'artistes.json'), encoding='utf-8'))
    al_nas = set(os.listdir(NAS))
    dobles, normals = [], []
    for d in discs:
        c = d.get('carpeta')
        if not c or c not in al_nas or not (d.get('fonts') or {}).get('Discogs') or not str(d.get('id', '')).startswith('nas'):
            continue
        if any(len(t) > 3 and str(t[3]).startswith('CD2') for t in d.get('temes') or []):
            dobles.append(d)
        else:
            normals.append(d)
    import random
    random.seed(13)
    sel = random.sample(dobles, min(3, len(dobles))) + random.sample(normals, min(8, len(normals)))
    return [(d['carpeta'], d['carpeta'], ar.get(str(d['artista'])), d.get('titol')) for d in sel]


if QUE in ('regressio', 'tot'):
    fals = os.path.join(tmp, 'nas_fals')
    res = []
    artistes = C.llegeix('artistes.json', {})
    discs = C.llegeix('discs.json', [])
    estils = {C.N(d['estil']): d['estil'] for d in discs if d.get('estil')}
    for orig, ara, art_ok, tit_ok in CASOS + casos_extra():
        src = os.path.join(NAS, carpeta_ara(ara, art_ok, tit_ok))
        if not os.path.isdir(src):
            res.append({'carpeta': orig, 'error': 'no trobo la carpeta ' + ara})
            continue
        dst = os.path.join(fals, orig)
        for r, _, fs in os.walk(src):
            sub = os.path.relpath(r, src)
            os.makedirs(os.path.join(dst, sub), exist_ok=True)
            for f in fs:
                open(os.path.join(dst, sub, f), 'wb').close()
        if hasattr(C, 'parteix_carpeta'):
            art, any_, tit = C.parteix_carpeta(orig)
        else:
            m = re.match(r'^(.+?)\s*[-–—]\s*(\d{4})\s*[-–—]\s*(.+)$', orig) or re.match(r'^(.+?)\s*[-–—]\s*()(.+)$', orig)
            art, any_, tit = (m.group(1).strip(), m.group(2), m.group(3).strip()) if m else (orig, '', orig)
            net, any_p = comu.titol_net(tit)
            if net and m:
                tit, any_ = net, any_ or any_p
        arx = C.arxius_de(dst)
        d = {'id': 'nas' + str(int(time.time() * 1000)), 'artista': C.id_artista(art, artistes), 'titol': tit, 'suport': 'mp3',
             'estat': 'pendent', 'carpeta': orig, 'temes': C.temes_de_noms(arx), 'interprets': [],
             'auto': ['titol', 'suport', 'temes', 'data'] + (['any'] if any_ else [])}
        if any_:
            d['any'] = any_
        t0 = time.time()
        try:
            for nit in range(2):          # dues nits: primer l'artista dels arxius o de Discogs, després completar
                C.artista_de_etiquetes(d, fals, artistes)
                C.neteja_titol_nou(d)
                C.completa(d, artistes, estils)
                if (d.get('fonts') or {}).get('Discogs'):
                    break
        except Exception as e:
            import traceback; traceback.print_exc()
            res.append({'carpeta': orig, 'error': repr(e)})
            continue
        r = resum(d, artistes)
        r['esperat'] = f'{art_ok} - {tit_ok}'
        r['segons'] = round(time.time() - t0)
        # trobat a Discogs o, si no hi és, identificat per Apple Music (08/12/2026)
        r['ok'] = bool(r['discogs'] or r.get('apple')) and C.N(r['artista']) == C.N(art_ok) \
            and (tit_ok is None or C.NT(r['titol']) == C.NT(tit_ok))
        res.append(r)
        print(('OK ' if r['ok'] else 'FALLA ') + orig + ' -> ' + f"{r['artista']} - {r['titol']} ({r['segons']} s)", flush=True)
        desa_memoria()            # després de cada cas: si la prova es talla, el que ja s'ha preguntat no es perd
    # fitxes antigues (de l'Access, id sense «nas») amb carpeta: es busquen com si no tinguessin cap font i s'han de
    # trobar SENSE canviar l'artista ni el títol que va escriure l'Ignasi (27/12/2026: Gov't Mule, Monk)
    reals = {str(d.get('id')): d for d in json.load(open(os.path.join(REAL, 'discs.json'), encoding='utf-8'))}
    for id_a, nom in ANTIGUES:
        x = reals.get(str(id_a))
        if not x:
            res.append({'carpeta': nom, 'error': 'no trobo la fitxa ' + str(id_a)})
            continue
        d = {k: json.loads(json.dumps(x[k])) for k in ('id', 'artista', 'titol', 'any', 'suport', 'carpeta', 'temes',
                                                       'interprets', 'classificacio', 'notes') if k in x}
        d['auto'] = []
        art0, tit0 = artistes.get(str(d.get('artista')), ''), d.get('titol')
        t0 = time.time()
        try:
            C.completa(d, artistes, estils)
        except Exception as e:
            import traceback; traceback.print_exc()
            res.append({'carpeta': nom, 'error': repr(e)})
            continue
        r = resum(d, artistes)
        r['carpeta'] = nom
        r['esperat'] = f'{art0} - {tit0} (sense canviar el nom)'
        r['segons'] = round(time.time() - t0)
        r['ok'] = bool(r['discogs']) and C.N(r['artista']) == C.N(art0)
        res.append(r)
        print(('OK ' if r['ok'] else 'FALLA ') + nom + ' -> ' + f"{r['artista']} - {r['titol']} ({r['segons']} s)", flush=True)
        desa_memoria()
    out['regressio'] = res
    json.dump(out, open(SORTIDA, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    desa_memoria()
    print(f"Consultes: {_stat['memoria']} de la memòria, {_stat['internet']} a internet")
    ok = {r['carpeta']: bool(r.get('ok')) for r in res}
    try:
        ref = json.load(open(REFERENCIA, encoding='utf-8'))
    except Exception:
        ref = None
    if ref is not None:
        enrere = [c for c, v in ref.get('ok', {}).items() if v and c in ok and not ok[c]]
        for c in enrere:
            print('PAS ENRERE: ' + c + ' (amb el programa instal·lat era OK)')
        print(f"Comparat amb el programa instal·lat ({ref.get('data')}): "
              + ('cap pas enrere' if not enrere else f'{len(enrere)} PASSES ENRERE: no s\'ha d\'instal·lar'))
    else:
        print('Encara no hi ha cap resultat desat del programa instal·lat (--desa-referencia després d\'instal·lar)')
    if DESA_REF:
        os.makedirs(CASA, exist_ok=True)
        json.dump({'data': time.strftime('%Y-%m-%d %H:%M'), 'codi': os.path.abspath(CODI), 'ok': ok},
                  open(REFERENCIA, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('Resultat desat com a referència del programa instal·lat')
print('fet')
