# -*- coding: utf-8 -*-
"""Completador de la Discoteca. Funciona sol, sense Claude.

  python completar.py --mode nit         NAS + Discogs + una tanda de discos (el que fa la tasca nocturna)
  python completar.py --mode pendents    només els discos marcats com a pendents
  python completar.py --mode tot         pendents i després la resta de la col·lecció (una tanda)
  python completar.py --mode disc --id X un disc concret
  python completar.py --mode discogs     sincronitza CD i vinils amb la teva col·lecció de Discogs
  python completar.py --mode nas         busca discos nous a la carpeta de música
  python completar.py --mode so          escolta una tanda de discos (mostres d'Apple Music) per als similars

Regles: només omple camps buits, mai no toca la classificació personal ni les notes,
i marca tot el que afegeix com a «automàtic» perquè ho puguis revisar.
"""
import contextlib
import argparse, datetime, glob, json, os, re, shutil, sys, time, unicodedata
from collections import Counter
from difflib import SequenceMatcher

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import comu
from comu import N, NT, log, llegeix, desa, suports, afegeix_suport
import fonts

CFG = comu.config()
DG = fonts.Discogs(CFG.get('discogs_token', '').strip())
LFM = CFG.get('lastfm_key', '').strip()
AVUI = datetime.date.today().isoformat()

GEN = {'poprock': 'Rock', 'rock': 'Rock', 'electronic': 'Electronica', 'blues': 'Blues', 'jazz': 'Jazz',
       'folk': 'Folk', 'country': 'Country', 'folkworldcountry': 'Folk', 'rb': 'R&B', 'rap': 'Rap', 'hiphop': 'Rap'}
NO_MUSICA = re.compile(r'(art direction|design|photo|engineer|assistant|master|mixing|mixed|model|illustration|liner notes|'
                       r'executive|primary artist|^composer$|written|lyrics|booking|legal|management|a&r|artwork|layout|'
                       r'cover|lacquer|copyright|recorded|coordinator|technician|tour|graphic|art$|^music by)', re.I)


_LLEST = {}


def estat(text):
    desa('estat.json', dict(_LLEST, text=text, quan=datetime.datetime.now().isoformat(timespec='seconds')))


def disc_llest(id_, abans=None):
    """«Completa aquest disc»: avisa la pàgina que el disc ja és desat (29/12/2026), perquè el mostri de seguida,
    sense esperar el guardià del NAS i la resta de feina general que encara es fa després. Amb `abans` (la fitxa
    d'abans de completar), també li diu què s'hi ha afegit (`llest_nou`) i quines fonts no han respost (`llest_ff`),
    perquè la fitxa ho digui clar en lloc d'un «Completat» que no diu res."""
    ara = datetime.datetime.now().isoformat(timespec='seconds')
    _LLEST.update(llest=str(id_), llest_t=ara)
    _LLEST.pop('llest_nou', None)
    _LLEST.pop('llest_ff', None)
    try:
        ara_d = next((d for d in llegeix('discs.json', []) if str(d.get('id')) == str(id_)), None)
        if ara_d and abans is not None:
            noms = {'any': 'any', 'genere': 'gènere', 'estil': 'estil', 'segell': 'segell', 'bitrate': 'bitrate',
                    'caratula': 'caràtula', 'temes': 'temes', 'interprets': 'intèrprets'}
            nou = [n for k, n in noms.items() if ara_d.get(k) and not abans.get(k)]
            comp = lambda d: sum(1 for t in d.get('temes') or [] if len(t) > 2 and t[2])
            if comp(ara_d) > comp(abans):
                nou.append(f'compositors ({comp(ara_d) - comp(abans)} temes)')
            _LLEST.update(llest_nou=nou, llest_ff=list(ara_d.get('font_fallada') or []))
    except Exception as e:
        log(f'Avís a la pàgina: error {e!r}')
    estat('Disc completat; acabant la feina general…')


_RES = object()


class Desador:
    """Guarda els discos completats de mica en mica (no a cada disc: discs.json és gran i Dropbox el torna a pujar
    sencer cada vegada). Només s'hi escriuen els camps que ha tocat el completador, i sobre la versió més nova de
    l'arxiu: si mentrestant has editat un camp o has esborrat el disc des de la pàgina o el mòbil, es respecta."""
    CADA_DISCOS, CADA_SEGONS = 15, 120

    def __init__(self):
        self.cua, self.ultim = [], time.time()

    def afegeix(self, abans, d):
        camps = {k for k in set(abans) | set(d) if abans.get(k, _RES) != d.get(k, _RES)}
        if camps:
            self.cua.append((str(d.get('id')), abans, d, camps))
        if len(self.cua) >= self.CADA_DISCOS or time.time() - self.ultim > self.CADA_SEGONS:
            self.desa()

    def desa(self):
        self.ultim = time.time()
        if not self.cua:
            return
        with comu.BLOC:
            try:
                comu.aplica_canvis_mobil()      # primer, el que hagis canviat des del mòbil
            except Exception as e:
                log(f'Error incorporant canvis del mòbil: {e!r}')
            discs = llegeix('discs.json', [])
            per_id = {str(x.get('id')): x for x in discs}
            for id_, abans, d, camps in self.cua:
                ara = per_id.get(id_)
                if ara is None:
                    continue                    # l'has esborrat mentre es completava
                for k in camps:
                    if ara.get(k, _RES) != abans.get(k, _RES):
                        continue                # l'has canviat tu mentrestant: mana el teu
                    if k in d:
                        ara[k] = d[k]
                    else:
                        ara.pop(k, None)
            desa('discs.json', discs)
        self.cua = []


def instantania(discs):
    """Còpia de cada fitxa tal com s'ha llegit, per saber després què ha canviat el programa (`desa_fusionant`)."""
    return {str(d.get('id')): json.loads(json.dumps(d)) for d in discs}


def desa_fusionant(discs, abans):
    """Desa una llista de discos treballada durant una estona (lectura del NAS, guardià del format, col·lecció de
    Discogs) SENSE trepitjar el que s'hagi desat mentrestant (29/12/2026, fase 2 del repàs de fiabilitat). Abans
    aquests passos llegien discs.json, treballaven minuts i el tornaven a escriure sencer: una nota posada des de la
    pàgina o un canvi del mòbil fet en aquella estona es perdia; i el guardià tenia les dades bloquejades tot el
    recorregut (la pàgina s'esperava 20 s). Ara, amb el bloc agafat només un moment, es torna a llegir l'arxiu i
    s'hi posen només els camps que el programa ha canviat respecte de `abans` (`instantania()`); si un camp l'has
    canviat tu mentrestant, mana el teu. Les fitxes noves s'afegeixen i les que el programa ha tret (ajuntades),
    es treuen. Torna la llista desada."""
    with comu.BLOC:
        ara = llegeix('discs.json', [])
        per_id = {str(x.get('id')): x for x in ara}
        vius = set()
        for d in discs:
            k = str(d.get('id'))
            vius.add(k)
            a, f = abans.get(k), per_id.get(k)
            if a is None:
                if f is None:
                    ara.append(d)           # fitxa nova
                    per_id[k] = d
                continue
            if f is None:
                continue                    # l'has esborrada mentrestant
            for c in set(a) | set(d):
                if a.get(c, _RES) == d.get(c, _RES) or f.get(c, _RES) != a.get(c, _RES):
                    continue                # el programa no l'ha tocat, o l'has canviat tu: mana el teu
                if c in d:
                    f[c] = d[c]
                else:
                    f.pop(c, None)
        fora = set(abans) - vius
        if fora:
            ara[:] = [x for x in ara if str(x.get('id')) not in fora]
        desa('discs.json', ara)
    return ara


def desa_artista(artistes, k):
    """Desa un artista nou o corregit sobre l'arxiu d'ara (29/12/2026): abans s'escrivia tot el diccionari carregat
    a l'inici de la tanda (que pot durar hores) i un artista creat mentrestant des de la pàgina o el mòbil es perdia
    (el seu disc quedava amb l'artista «?»)."""
    with comu.BLOC:
        ara = llegeix('artistes.json', {})
        ara[k] = artistes[k]
        desa('artistes.json', ara)


def nom_minuscules(v, nom, artistes, k):
    """Un nom tot en minúscules («almighty, the», copiat del nom de la carpeta) no és el de cap portada: si la font
    l'escriu amb majúscules, es queda el de la font, amb «, The» al final si el d'abans el portava (09/12/2026)."""
    # els noms amb xifres enganxades a lletres («thenewno2», «22-20s») són d'estil propi: es queden com són
    if v == v.lower() and nom != nom.lower() and re.search(r'[a-z]', v) and not re.search(r'[a-z]\d|\d[a-z]', v):
        artistes[k] = comu.art_carpeta(nom) if re.search(r',\s*the$', v, re.I) else nom
        desa_artista(artistes, k)


def id_artista(nom, artistes):
    for k, v in artistes.items():
        if N(v) == N(nom):
            nom_minuscules(v, nom, artistes, k)
            return k
    # el mateix grup escrit diferent («Million Dollar Reload» = «Million $ Reload»): es queda el nom que ja hi ha, que és
    # el de la portada (norma 14/11/2026); no es crea un artista nou
    for k, v in artistes.items():
        if comu.mateix_artista(v, nom):
            nom_minuscules(v, nom, artistes, k)
            return k
    t = int(time.time() * 1000)
    while 'a' + str(t) in artistes:      # dos artistes nous en el mateix mil·lisegon
        t += 1
    k = 'a' + str(t)
    artistes[k] = nom
    desa_artista(artistes, k)
    return k


def sim(a, b):
    return SequenceMatcher(None, N(a), N(b)).ratio()


# ------------------------------------------------------------------ títols mal escrits
# l'any només pot ser un any de debò (19xx o 20xx): «df9ee6b2-c437-445a-8302-c8d2...» no és «Artista - Any - Títol»
_CARPETA_RE = re.compile(r'^(.+?)\s*[-–—]\s*((?:19|20)\d{2})\s*[-–—]\s*(.+)$')


class _Carpeta:
    """«Artista - Any - Títol». Un nom «d'escena» («Midnight_To_Twelve-King_Of_Spain-2006-CCR», comu.nom_escena) també
    porta un any entre guionets, però no té el format: no és «Artista - Any - Títol» (27/12/2026)."""
    pattern = _CARPETA_RE.pattern

    def match(self, s):
        return None if comu.nom_escena(s) else _CARPETA_RE.match(s)


CARPETA = _Carpeta()


def nom_carpeta(t):
    """Treu els caràcters que Windows no admet als noms de carpeta."""
    t = re.sub(r'\s*[:/\\|]\s*', ' - ', str(t))
    t = re.sub(r'[<>"?*]', '', t)
    return re.sub(r'\s+', ' ', t).strip().rstrip('. ')


def corregeix_titol(d, nou, nom_art):
    """El títol era mal escrit (els temes i un títol molt semblant coincideixen amb Discogs): es corregeix
    a la fitxa i a la carpeta del NAS. El títol antic es guarda a «titol_abans» i a dades/titols_corregits.txt."""
    vell = d.get('titol', '')
    if not nou or N(nou) == N(vell):
        return
    nou = majuscules(nou)
    d.setdefault('titol_abans', vell)
    d['titol'] = nou
    log(f'  Títol mal escrit: «{nom_art} - {vell}» ara és «{nou}»')
    reanomena_carpeta(d, vell)
    try:
        with open(os.path.join(comu.DADES, 'titols_corregits.txt'), 'a', encoding='utf-8') as f:
            f.write(f"{AVUI}\t{nom_art}\t{vell}\t{nou}\t{d.get('carpeta', '')}\n")
    except OSError:
        pass


def majuscules(t):
    """Cada paraula comença amb majúscula, com els noms de les carpetes i dels arxius («Live At The BBC»)."""
    return ' '.join(w[:1].upper() + w[1:] for w in str(t).split(' '))


def reanomena_carpeta(d, titol_vell=None, artistes=None):
    """«Artista - Any - Títol mal escrit» -> «Artista - Any - Títol Bo», i a dins els arxius
    «Artista - Títol mal escrit - 03 - Cançó.mp3» -> «Artista - Títol Bo - 03 - Cançó.mp3».
    Només si la carpeta té aquest format i el seu títol és el que estava mal escrit, o bé si l'Ignasi ha canviat
    a mà el títol o l'artista («reanomena_nas»): llavors també canvia el nom de l'artista de la carpeta i dels
    arxius. Si Windows no deixa (un arxiu obert, el NAS no hi és), es torna a provar la nit següent."""
    c = d.get('carpeta')
    arrel = CFG.get('carpeta_musica', r'C:\SynologyMusic\Mi Musica')
    m = CARPETA.match(c or '')
    if not m or not os.path.isdir(os.path.join(arrel, c)):
        for k in ('carpeta_nova', 'arxius_pendents', 'reanomena_nas'):
            d.pop(k, None)
        return
    if not comu.nas_connectat():
        # sense connexió amb el NAS no es canvia cap nom (el Synology Drive els doblaria): s'hi torna a provar després
        if not d.get('reanomena_nas'):
            d['carpeta_nova'] = d.get('carpeta_nova') or True
        return
    a_ma = d.get('reanomena_nas')
    art_vell = art_nou = m.group(1).strip()
    if a_ma:
        # el títol vell és el que porta ara la carpeta (o el que portava, si ja es va reanomenar)
        vell = a_ma if isinstance(a_ma, str) else m.group(3)
        d['reanomena_nas'] = vell
        nom_art = nom_carpeta((artistes or {}).get(str(d.get('artista')), ''))
        if nom_art and N(nom_art) != N(art_vell):
            art_nou = nom_art       # l'artista ha canviat («Greg Howe» -> «Howe II»)
    else:
        vell = titol_vell or d.get('titol_abans') or ''
    nou_t = majuscules(nom_carpeta(d['titol']))
    nou = f'{comu.art_carpeta(art_nou)} - {m.group(2)} - {nou_t}'
    if nou != c:
        if not a_ma and N(m.group(3)) != N(vell):
            d.pop('carpeta_nova', None)
            return          # el nom de la carpeta no és el mal escrit: no es toca
        # Windows no distingeix majúscules: «Hips and Makers» -> «Hips And Makers» és la mateixa carpeta
        if nou.lower() != c.lower() and os.path.exists(os.path.join(arrel, nou)):
            log(f'  NAS: no reanomeno «{c}»: ja hi ha una carpeta «{nou}»')
            for k in ('carpeta_nova', 'reanomena_nas'):
                d.pop(k, None)
            return
        try:
            os.rename(os.path.join(arrel, c), os.path.join(arrel, nou))
        except OSError as e:
            d['carpeta_nova'] = nou
            log(f'  NAS: ara no puc reanomenar «{c}» ({e}); s\'hi tornarà a provar')
            return
        d['carpeta'] = nou
        log(f'  NAS: carpeta «{c}» reanomenada a «{nou}»')
    d.pop('carpeta_nova', None)
    if reanomena_arxius(os.path.join(arrel, nou), vell, nou_t, art_vell, art_nou):
        d['arxius_pendents'] = True
    else:
        d.pop('arxius_pendents', None)
        d.pop('reanomena_nas', None)


def reanomena_arxius(ruta, vell, nou_t, art_vell=None, art_nou=None):
    """Canvia la part del títol del disc als noms dels arxius («Artista - Títol - 03 - Cançó.mp3») i, si l'artista
    ha canviat, també la de l'artista. No obre ni descarrega res: només canvia el nom.
    Torna quants no s'han pogut canviar."""
    if not N(vell):
        return 0
    canviats, errors = 0, 0
    for root, _, files in os.walk(ruta):
        for f in files:
            base, ext = os.path.splitext(f)
            m = re.match(r'^(.+?)\s+[-–—]\s+(.+?)\s+[-–—]\s+(\d{1,3}\s*[-–—]\s*.+)$', base) or \
                re.match(r'^(.+?)\s*[-–—]\s*(.+?)\s*[-–—]\s*(\d{1,3}\s*[-–—]\s*.+)$', base)
            if not m or N(m.group(2)) != N(vell) or ext.lower() not in EXT:
                continue
            art = m.group(1).strip()
            if art_nou and art_vell and N(art) == N(art_vell):
                art = art_nou
            nou = f'{comu.art_arxius(art)} - {nou_t} - {m.group(3).strip()}{ext}'
            if nou == f or (nou.lower() != f.lower() and os.path.exists(os.path.join(root, nou))):
                continue
            try:
                os.rename(os.path.join(root, f), os.path.join(root, nou))
                canviats += 1
            except OSError as e:
                errors += 1
                log(f'  NAS: ara no puc reanomenar «{f}» ({e}); s\'hi tornarà a provar')
    if canviats:
        log(f'  NAS: {canviats} arxius reanomenats a «{os.path.basename(ruta)}»')
    return errors


def reanomena_pendents():
    """Carpetes i arxius que no es van poder reanomenar (un arxiu obert, el NAS no hi era), i els discos als quals
    l'Ignasi ha canviat a mà el títol o l'artista: un altre intent."""
    with comu.BLOC:
        discs = llegeix('discs.json', [])
        artistes = llegeix('artistes.json', {})
        pend = [d for d in discs if d.get('carpeta_nova') or d.get('arxius_pendents') or d.get('reanomena_nas')]
        for d in pend:
            reanomena_carpeta(d, artistes=artistes)
        if pend:
            desa('discs.json', discs)


# format dels arxius: «Artista - Títol del disc - 03 - Cançó.mp3», cada paraula amb majúscula, i als discos dobles
# «Artista - Títol del disc - Disc 2 - 03 - Cançó.mp3»
FORMAT = re.compile(r'^(.+?)\s+[-–—]\s+(.+)\s+[-–—]\s+(\d{1,3})\s+[-–—]\s+(\S.*)$')
FORMAT_CD = re.compile(r'^(.+?)\s+[-–—]\s+(.+)\s+[-–—]\s+(?:CD|Disc|Disco|Disk)\s*(\d{1,2})\s+[-–—]\s+(\d{1,3})\s+[-–—]\s+(\S.*)$', re.I)
MARCA_CD = re.compile(r'(?:^|(?<=[\s\-_(\[]))(?:CD|Disc|Disco|Disk)\s*(\d{1,2})\b\s*[)\]]?\s*[-–—.]?\s*', re.I)


def nom_arxiu(art, tit, base, cd_carpeta=None, discs=None, tria=None):
    """El nom que ha de dur un arxiu («01 Evangeline» -> «Die Spitz - The Revenge Of Evangeline - 01 - Evangeline»;
    en un disc doble, «CD2 - 03 Cançó» o «2-03 Cançó» -> «Artista - Títol - Disc 2 - 03 - Cançó»).
    cd_carpeta és el número de CD si l'arxiu és dins d'una subcarpeta «CD2» o «Disc 2», i discs {títol: CD} el que
    diu la fitxa (de Discogs o MusicBrainz) quan els arxius no ho diuen.
    Torna ((cd, número), nom), o None si no se n'entén el número de pista (llavors no es toca)."""
    cd = cd_carpeta
    base = comu.sense_conflicte(base)     # «…We Share The Same Sun_DESKTOP-…_CaseConflict» (28/12/2026)
    # «Vonray - Vonray- 01 - Inside Out»: el guió enganxat al títol, davant del número de pista (29/12/2026)
    base = re.sub(r'(?<=\w)[-–—]\s+(?=\d{1,3}\s+[-–—]\s)', ' - ', base)
    m = FORMAT_CD.match(base)
    m1 = FORMAT.match(base)
    if m and N(m.group(1)) == N(art) and N(m.group(2)) == N(tit):
        cd, num, can = int(m.group(3)), m.group(4), m.group(5)
    elif m1 and N(m1.group(1)) == N(art) and N(m1.group(2)) == N(tit):
        num, can = m1.group(3), m1.group(4)
    else:
        mc = MARCA_CD.search(base)
        m2 = re.match(r'^(\d)\s*[-.]\s*(\d{2})\s*(?!\d)[-–—.]?\s*(\S.*)$', base)       # «2-03 Cançó»
        if mc:
            cd = int(mc.group(1))
            esq, dre = base[:mc.start()].rstrip('([ -–—'), base[mc.end():].strip(' -–—.()[]')
            base = f'{esq} - {dre}' if esq else dre
            num, can = num_titol(base)
        elif m2:
            cd, num, can = int(m2.group(1)), m2.group(2), m2.group(3)
        else:
            num, can = num_titol(base)
        if not num or re.match(r'^\d{1,3}\s', can):
            return None     # no és clar quin és el número de pista
    can = majuscules(re.sub(r'\s+', ' ', can).strip(' -–—'))
    if tria:
        can = tria(can)         # el títol net del tema (sense el nom del grup davant), decidit per a tota la carpeta
    if not can:
        return None
    if not cd and discs:
        cd = discs.get(N(can))
    if cd:
        return (cd, int(num)), f'{art} - {tit} - Disc {cd} - {int(num):02d} - {can}'
    return (0, int(num)), f'{art} - {tit} - {int(num):02d} - {can}'


def numero_i_titol_amb_xifres(base, art, tit):
    """Un arxiu amb el títol del tema començat per un número («04 25 Cromwell St.», «09 - 114 Bpm», «Third Eye Blind -
    Blue - 03- 10 Days Late»): `nom_arxiu()` no sap quin dels dos números és el de pista i no el toca. Torna (número,
    títol) si el nom és «NN [-] N… títol» (amb «Artista - Disc - » davant o sense), o None. Qui crida comprova que el
    número no el tingui cap altre arxiu de la carpeta (29/12/2026)."""
    resta = base
    pref = N(art) + N(tit)
    for x in re.finditer(r'\s*[-–—]\s*', base):
        if N(base[:x.start()]) == pref:
            resta = base[x.end():]
            break
    resta = re.sub(r'^(?:Act|Acte|Part|Side|Cara)\s+\w{1,3}\s+[-–—]\s+(?=\d{2,3}\b)', '', resta.strip(), flags=re.I)
    m = re.match(r'^(\d{2,3})\s*[-–—.]?\s+(\d{1,4}\b\s*\S.*)$', resta.strip())
    if not m:
        return None
    return int(m.group(1)), re.sub(r'\s+', ' ', m.group(2)).strip(' -–—')


def ordre_de_confianca(d):
    """L'ordre bo dels temes d'un disc quan els arxius no porten número de pista («Cannonball.mp3», «Lo-Pro - Battle
    Song.mp3»): el del disc de Discogs comprovat pels temes (camp `ordre_dg`, que posa `desa_ordre_dg()`), o el de la
    fitxa si la llista és de l'Access o escrita a mà (no llegida dels arxius, que seria l'ordre alfabètic). Torna
    [(número, títol)] o [] (29/12/2026)."""
    o = d.get('ordre_dg')
    if o:
        return [(i + 1, t) for i, t in enumerate(o)]
    temes = [t for t in d.get('temes') or [] if len(t) > 1 and t[1]]
    if 'temes' in (d.get('auto') or []) or not temes or any(len(t) > 3 and t[3] for t in temes):
        return []
    try:
        nums = [int(str(t[0])) for t in temes]
    except (TypeError, ValueError):
        return []
    return list(zip(nums, [t[1] for t in temes])) if len(set(nums)) == len(nums) else []


def aparella_tots(meus, seus):
    """Cada títol de `meus` amb un de `seus`, un a un; a més de `aparella_temes`, els que queden s'aparellen si
    s'assemblen prou («Millie Christine» / «Mille Christine», «Sun Giant Says Hello» / «… Hey») i no hi ha dubte.
    Torna {índex meu: índex seu} només si TOTS els meus tenen parella; si no, {}."""
    # primer els títols exactament iguals («Roi» amb «Roi», no amb «Roi (Reprise)»)
    par = {}
    for i, t in enumerate(meus):
        j = next((j for j, u in enumerate(seus) if j not in par.values() and N(t) == N(u)), None)
        if j is not None:
            par[i] = j
    rm, rs = [i for i in range(len(meus)) if i not in par], [j for j in range(len(seus)) if j not in par.values()]
    for a_, b_ in comu.aparella_temes([meus[i] for i in rm], [seus[j] for j in rs]).items():
        par[rm[a_]] = rs[b_]
    lliures = [j for j in range(len(seus)) if j not in par.values()]
    for i in [i for i in range(len(meus)) if i not in par]:
        punts = sorted(((SequenceMatcher(None, N(meus[i]), N(seus[j])).ratio(), j) for j in lliures), reverse=True)
        if not punts or punts[0][0] < 0.7 or (len(punts) > 1 and punts[1][0] >= punts[0][0] - 0.1):
            return {}
        par[i] = punts[0][1]
        lliures.remove(punts[0][1])
    return par if len(par) == len(meus) else {}


def fa_dies(n):
    return (datetime.date.today() - datetime.timedelta(days=n)).isoformat()


def desa_ordre_dg(d, temes_dg):
    """Si la carpeta del disc té arxius sense el format (camp `fmt_pend`, del guardià), desa a la fitxa l'ordre dels
    temes del disc de Discogs (`ordre_dg`), perquè el guardià pugui posar el número de pista als arxius que no en
    porten. Només discos d'un sol CD (posicions 1, 2, 3… o A1, B2)."""
    if not d.get('fmt_pend'):
        return
    seus = [t for t in temes_dg or [] if NT(t.get('titol')) and not tema_de_farciment(t.get('titol'))]
    if len(seus) < 2 or any(re.match(r'^(?:CD|DVD)?\s*\d+\s*[-.]\s*\d+', str(t.get('n') or ''), re.I) for t in seus):
        d.pop('ordre_dg', None)
        return
    d['ordre_dg'] = [t.get('titol') for t in seus]


def numera_sense_numero(d, art, tit, musica, nous):
    """Arxius sense número de pista en una carpeta d'un sol disc: si CAP arxiu de la carpeta en porta i tots s'aparellen
    un a un amb l'ordre de confiança (`ordre_de_confianca()`), cada arxiu agafa el número del seu tema. El títol és el
    de l'arxiu (sense el nom del grup davant). No obre res. Omple `nous` i torna {N(títol): número} (29/12/2026)."""
    if not musica or any(nous.values()):
        return {}
    bases = [os.path.splitext(f)[0] for f in musica]
    if any(re.match(r'^\s*\(?\d', b) or num_titol(b)[0] for b in bases):
        return {}
    ordre = ordre_de_confianca(d)
    if len(ordre) < len(musica):
        return {}
    tits = [majuscules(x) for x in comu.neteja_titols_temes(bases, art, tit, numeros=False)]
    if any(not NT(t) for t in tits) or len({N(t) for t in tits}) != len(tits):
        return {}
    exts = {os.path.splitext(f)[1].lower() for f in musica}
    if len(exts) != 1:
        return {}
    par = aparella_tots(tits, [t for _, t in ordre])
    if not par:
        return {}
    out = {}
    for i, f in enumerate(musica):
        n = ordre[par[i]][0]
        nous[f] = ((0, n), f'{art} - {tit} - {n:02d} - {nom_carpeta(tits[i])}')
        out[N(tits[i])] = n
    return out


def formata_arxius(d, arrel):
    """Posa el format «Artista - Títol - 01 - Cançó» (o «Artista - Títol - Disc 2 - 01 - Cançó» als discos dobles)
    als arxius de la carpeta del disc. L'artista i el títol són els de la carpeta. No obre ni descarrega res:
    només canvia el nom. Torna quants n'ha canviat."""
    c = d.get('carpeta')
    m = CARPETA.match(c or '')
    ruta = os.path.join(arrel, c or '')
    if not m or not os.path.isdir(ruta):
        return 0
    art, tit = comu.art_arxius(m.group(1).strip()), m.group(3).strip()     # arxius: «The Fumes - ...» (14/11/2026)
    # temes mal escrits que la fitxa ja ha corregit amb Discogs («Wister Time» -> «Wiser Time», 14/11/2026). Als discos
    # dobles la correcció porta el CD, perquè el mateix tema pot tenir un nom bo diferent a cada CD («The Descent» ->
    # «The Descent (Pages 1 & 2)» al CD 1 i «… (Original Demo)» al CD 2, «Postcards From A Young Man», 21/11/2026)
    bons_cd, bons, dubte, vells = {}, {}, set(), []
    for c_ in d.get('temes_corregits') or []:
        ka, nb = N(c_[0]), majuscules(nom_carpeta(c_[1]))
        if not ka or not nb:
            continue
        # una correcció desfeta més tard («Smith» -> «Smitth» el 20/11 i «Smitth» -> «Smith» el 27/11): es queda la
        # de més tard; la d'abans, que portava al nom que ara es corregeix, ja no val (28/12/2026)
        for dic in (bons, bons_cd):
            for k_ in [k_ for k_, v_ in dic.items() if N(v_) == ka]:
                dic.pop(k_)
        if len(c_) > 2 and re.match(r'^CD\d+$', str(c_[2])):
            bons_cd[(int(str(c_[2])[2:]), ka)] = nb
            vells.append((ka, int(str(c_[2])[2:])))
            continue
        if bons.get(ka, nb) != nb:
            dubte.add(ka)
        bons[ka] = nb
    for ka in dubte:
        bons.pop(ka)
    # de quin CD és cada tema segons la fitxa (també amb el nom d'abans de corregir-lo); un títol que surt a més d'un
    # CD (el disc i les maquetes) no diu de quin CD és l'arxiu
    discs, dubte = {}, set()
    temes_cd = [(N(t[1]), int(str(t[3])[2:])) for t in d.get('temes') or []
                if len(t) > 3 and re.match(r'^CD\d+$', str(t[3])) and N(t[1])]
    for k_, v_ in temes_cd + vells:
        if discs.get(k_, v_) != v_:
            dubte.add(k_)
        discs[k_] = v_
    for k_ in dubte:
        discs.pop(k_)
    canviats = errors = 0
    for root, _, files in os.walk(ruta):
        sub = os.path.relpath(root, ruta)
        mc = re.search(r'(?:CD|Disc|Disco|Disk)\s*(\d{1,2})\b', sub, re.I) if sub != '.' else None
        musica = [f for f in files if os.path.splitext(f)[1].lower() in EXT]
        # primer els títols de tots els temes de la carpeta, per treure el soroll que es repeteix a la majoria
        # («Dozer - Call It Conspiracy - 02 - Dozer - Rising» -> «... - 02 - Rising», 13/11/2026)
        cans = []
        for f in musica:
            nom_arxiu(art, tit, os.path.splitext(f)[0], int(mc.group(1)) if mc else None, discs,
                      tria=lambda c: cans.append(c) or c)
        neta = dict(zip(cans, [majuscules(x) for x in comu.neteja_titols_temes(cans, art, tit, numeros=False)]))

        def nom_bo(f, cdc=int(mc.group(1)) if mc else None):
            base, net = os.path.splitext(f)[0], []
            x = nom_arxiu(art, tit, base, cdc, discs, tria=lambda c: net.append(neta.get(c, c)) or net[-1])
            if not x or not net:
                return x
            k_ = N(net[-1])
            bo = (bons_cd.get((x[0][0], k_)) if x[0][0] else None) or bons.get(k_)   # el nom bo, al CD de l'arxiu
            if bo and bo != net[-1]:
                x = nom_arxiu(art, tit, base, x[0][0] or cdc, discs, tria=lambda c: bo)
            return x
        nous = {f: nom_bo(f) for f in musica}
        # títols que comencen amb un número («04 25 Cromwell St.»): el primer número és el de pista si cap altre arxiu
        # de la carpeta el té i no passa del nombre d'arxius (29/12/2026; només en carpetes d'un sol disc)
        if not mc and not discs and any(x is None for x in nous.values()):
            usats = [x[0][1] for x in nous.values() if x and not x[0][0]]
            cands = {f: numero_i_titol_amb_xifres(os.path.splitext(f)[0], art, tit) for f, x in nous.items() if x is None}
            nums = [v[0] for v in cands.values() if v]
            for f, v in cands.items():
                if v and v[0] not in usats and nums.count(v[0]) == 1 and 1 <= v[0] <= max(len(musica), 1) \
                        and all(x is None or not x[0][0] for x in nous.values()):
                    nous[f] = ((0, v[0]), f'{art} - {tit} - {v[0]:02d} - {majuscules(v[1])}')
        # cap arxiu porta número de pista («Cannonball.mp3»): el número ve de l'ordre del disc (29/12/2026)
        numerats = numera_sense_numero(d, art, tit, musica, nous) if not mc and not discs and root == ruta else {}
        if numerats:
            # la fitxa: els temes sense número agafen el seu, i la llista queda en l'ordre del disc
            temes = d.get('temes') or []
            for t in temes:
                if len(t) > 1 and N(t[1]) in numerats and 'temes' in (d.get('auto') or []) or \
                        len(t) > 1 and not str(t[0] or '').strip() and N(t[1]) in numerats:
                    t[0] = str(numerats[N(t[1])])
            if temes and all(str(t[0] or '').isdigit() for t in temes):
                temes.sort(key=lambda t: int(t[0]))
                if d.get('nas_t'):
                    d['nas_t'] = firma_temes(temes)
        # el mateix tema en dos formats («01 - Try.flac» i «01 - Try.mp3», Thelonious Monster) no és cap conflicte
        claus = [(x[0], os.path.splitext(f)[1].lower()) for f, x in nous.items() if x]
        # dos arxius del mateix format amb el mateix CD i número (no se sap de quin CD és cadascun): no es toca res
        if len(claus) != len(set(claus)):
            continue
        # en un disc doble, uns arxius saben de quin CD són i uns altres no: no es toca res (21/11/2026)
        cds = {x[0][0] for x in nous.values() if x}
        if discs and 0 in cds and len(cds) > 1:
            continue
        for f, x in nous.items():
            if not x:
                continue
            nou = x[1] + os.path.splitext(f)[1]
            if nou == f or (nou.lower() != f.lower() and os.path.exists(os.path.join(root, nou))):
                continue
            try:
                os.rename(os.path.join(root, f), os.path.join(root, nou))
                canviats += 1
            except OSError as e:
                errors += 1
                log(f'  NAS: ara no puc reanomenar «{f}» ({e}); s\'hi tornarà a provar')
    if canviats:
        log(f'  NAS: {canviats} arxius de «{c}» amb el format «Artista - Disc - 01 - Cançó»')
    return -1 if errors else canviats


SENSE_ANY = re.compile(r'^(.+?)\s+[-–—]\s+(.+)$')


def parteix_carpeta(nom, net=True):
    """El nom d'una carpeta del NAS -> (artista, any, títol). «Artista - Any - Títol» o «Artista - Títol»; si no porta
    guió, l'artista i el títol són tota la carpeta (es trobarà l'artista pels arxius o per Discogs).
    Amb net=True (norma del 13/11/2026) es treu el soroll de l'artista i del títol: anys entre claudàtors o parèntesis,
    «FLAC», «320», guions baixos, «Magpie Salute, The 2017» -> «The Magpie Salute» (any 2017). Una carpeta que comença
    amb l'any («2009 - Cycle Of Pain») es queda com abans: l'any fa d'artista fins que es troba el de veritat.
    Amb net=True també es treuen els identificadors enganxats (UUID de MusicBrainz, enllaços; 05/12/2026)."""
    if net:
        nom = comu.sense_ids(nom)
    # «Midnight_To_Twelve-King_Of_Spain-2006-CCR»: artista, títol, any i el grup de la baixada (27/12/2026)
    esc = comu.nom_escena(nom)
    if esc:
        art, any_, tit = esc
        if not net:
            return art, any_, tit
        return comu.nom_net(art, artista=True)[0], any_, comu.nom_net(tit)[0]
    # primer pel guió amb espais: a «Lo-Pro - Disintegration Effect» el guionet enganxat és del nom del grup (07/12/2026)
    m = CARPETA.match(nom) or re.match(r'^(.+?)\s+[-–—]\s+()(.+)$', nom) or re.match(r'^(.+?)\s*[-–—]\s*()(.+)$', nom)
    art, any_, tit = (m.group(1).strip(), m.group(2), m.group(3).strip()) if m else (nom, '', nom)
    # «(1994)  - In The Trees», «[1989] - …»: l'artista és només l'any entre parèntesis; fa d'any, com a
    # «2009 - Cycle Of Pain», fins que es troba l'artista de veritat (21/12/2026, The Watchmen)
    if m and net and comu.any_solt(art) and not re.match(r'^\d{4}$', art):
        art = comu.any_solt(art)
        any_ = any_ or art
    # «Dag Nasty - Dag With Shawn (2010)»: l'any va a la fitxa i el títol queda net
    t_net, any_p = comu.titol_net(tit)
    if t_net and m:
        tit, any_ = t_net, any_ or any_p
    if not net:
        return art, any_, tit
    if m and not re.match(r'^\d{4}$', art):
        a2, any_a = comu.nom_net(art, artista=True)
        t2, any_t = comu.nom_net(tit)
        art, tit, any_ = a2, t2, any_ or any_a or any_t
    elif not m:
        t2, any_t = comu.nom_net(nom)
        art = tit = t2
        any_ = any_t
    elif m:
        tit, any_t = comu.nom_net(tit)
        any_ = any_ or any_t
    return art, any_, tit


# versió de la manera d'identificar els discos: si es canvia, tots els pendents es tornen a buscar a la passada següent
# (sense esperar els 30 dies entre intents). 14/11/2026: país al final, parèntesis al final, artista i títol girats.
IDENT_VERSIO = '2026-12-27c'          # 27/12/2026 (c): músic escrit amb una lletra de diferència a Discogs (Sami/Sam Yaffa); (b): discos incomplets (cerca_aprox), temes de versions «Tema - Grup original» i els «no trobat» es tornen a buscar; 27/12/2026: noms d'escena «Artista-Títol-Any-GRUP»; abans 17/12/2026: marca «# 01» davant del número de pista; abans 09/12/2026: senzills de 2 temes a Apple Music; abans 08/12: any davant del títol, discos incomplets, Apple Music pels temes

# notes entre parèntesis o claudàtors amb comes al nom de l'artista d'una carpeta baixada: no són del nom del grup
# («Grease Helmet (FIN,pre-Ajattara,Amorphis,Amoral) [glam,hard-rock]» és «Grease Helmet», 14/11/2026)
_NOTES_ARTISTA = re.compile(r'\s*[\(\[][^\(\)\[\]]*,[^\(\)\[\]]*[\)\]]')


def neteja_artistes_notes():
    """Artistes amb notes entre parèntesis al nom, posats pel programa des del nom d'una carpeta del NAS: passen al
    nom net (o s'ajunten amb el grup que ja hi ha amb aquest nom) i les seves carpetes es reanomenaran. Mai toca un
    artista que tingui algun disc que no sigui una carpeta nova o amb l'artista escrit per l'Ignasi. Torna quants."""
    with comu.BLOC:
        discs = llegeix('discs.json', [])
        artistes = llegeix('artistes.json', {})
        fets = 0
        for k, nom in list(artistes.items()):
            net = re.sub(r'\s+', ' ', _NOTES_ARTISTA.sub(' ', str(nom))).strip(' -–—.')
            if not N(net) or N(net) == N(nom):
                continue
            seus = [d for d in discs if str(d.get('artista')) == str(k)]
            if not seus or any(not str(d.get('id', '')).startswith('nas') or 'artista' not in (d.get('auto') or [])
                               and 'titol' not in (d.get('auto') or []) for d in seus):
                continue
            altre = next((j for j, v in artistes.items() if j != k and N(v) == N(net)), None)
            if altre:
                for d in seus:
                    d['artista'] = altre
            else:
                artistes[k] = net
            for d in seus:
                if d.get('carpeta'):
                    d['reanomena_nas'] = True
            log(f"  Artista amb notes al nom: «{nom}» ara és «{net}» ({len(seus)} discos)")
            fets += 1
        if fets:
            desa('artistes.json', artistes)
            desa('discs.json', discs)
    return fets


def repara_pendents(id_=None):
    """Discos nous del NAS encara pendents i sense cap font, amb l'artista o el títol tal com venien de la carpeta amb
    soroll («[1978] Rose Tattoo», «High Water I 320»): passen a l'artista, l'any i el títol nets i es tornen a buscar.
    El primer cop (migració del 13/11/2026) tots els pendents sense fonts es tornen a provar de seguida, també per
    temes, encara que s'hagin provat fa poc. Mai toca un disc que ja té fonts ni un artista o títol que hagis escrit tu."""
    with comu.BLOC:
        discs = llegeix('discs.json', [])
        artistes = llegeix('artistes.json', {})
        fetes = llegeix('migracions.json', {})
        # cada cop que canvia la manera d'identificar (IDENT_VERSIO), tots els pendents es tornen a provar de seguida
        primer = not fetes.get('identificacio_robusta') or fetes.get('ident_versio') != IDENT_VERSIO
        canvis = 0
        for d in discs:
            if d.get('estat') != 'pendent' or d.get('fonts') or not d.get('carpeta') \
                    or not str(d.get('id', '')).startswith('nas'):
                continue
            if id_ is not None and str(d.get('id')) != str(id_):
                continue
            canvi = False
            nom = artistes.get(str(d.get('artista')), '')
            a0, _, t0 = parteix_carpeta(d['carpeta'], net=False)
            a1, any1, t1 = parteix_carpeta(d['carpeta'])
            # fitxes fetes abans del 05/12/2026 amb qualsevol número de 4 xifres com a any («…445a - 8302 - c8d2…»)
            mv = re.match(r'^(.+?)\s*[-–—]\s*(\d{4})\s*[-–—]\s*(.+)$', d['carpeta'])
            if mv and not CARPETA.match(d['carpeta']):
                if N(nom) == N(mv.group(1).strip()):
                    a0 = nom
                if NT(d.get('titol')) == NT(mv.group(3).strip()):
                    t0 = d.get('titol')
            # fitxes fetes abans del 27/12/2026 amb un nom d'escena llegit com «Artista - Any - Títol»
            # («Midnight_To_Twelve-King_Of_Spain-2006-CCR»: artista «Midnight To Twelve-King Of Spain», títol «CCR»)
            mo = _CARPETA_RE.match(d['carpeta']) if comu.nom_escena(d['carpeta']) else None
            if mo:
                if N(nom) in {N(mo.group(1)), N(comu.nom_net(mo.group(1), artista=True)[0])}:
                    a0 = nom
                if NT(d.get('titol')) in {NT(mo.group(3)), NT(comu.nom_net(mo.group(3))[0])}:
                    t0 = d.get('titol')
            if 'titol' in (d.get('auto') or []) and not d.get('art_id3') and N(nom) == N(a0) and N(a1) != N(nom) \
                    and not re.match(r'^\d{4}$', a1):
                log(f"  Artista de la carpeta netejat: «{nom}» ara és «{a1}»")
                d['art_vell'] = d.get('artista')
                d['artista'] = id_artista(a1, artistes)
                canvi = True
            if 'titol' in (d.get('auto') or []) and NT(d.get('titol')) == NT(t0) and t1 != d.get('titol') and NT(t1):
                log(f"  Títol de la carpeta netejat: «{d.get('titol')}» ara és «{t1}»")
                d['titol'] = t1
                canvi = True
            if d.get('any') and 'any' in (d.get('auto') or []) and not comu.any_valid(d['any']):
                log(f"  Any impossible tret de la fitxa: «{d['any']}» ({d['carpeta']})")
                d.pop('any', None)
                canvi = True
            if any1 and not d.get('any'):
                d['any'] = any1
                d['auto'] = sorted(set(d.get('auto', [])) | {'any'})
                canvi = True
            if canvi or primer:
                for k in ('no_trobat', 'proc', 'id_temes', 'art_dg', 'ap_temes'):
                    d.pop(k, None)
                d['reintenta'] = True
                canvis += 1
        # els discos sense cap font marcats «no trobat» (molts de l'octubre, d'abans de buscar pels temes i d'acceptar
        # discos incomplets) també es tornen a buscar quan canvia la manera d'identificar, sense esperar 90 dies
        # (27/12/2026: Gov't Mule «The Deep End Vol. 2», Thelonious Monk «At Carnegie Hall»)
        vells = 0
        if primer and id_ is None:
            for d in discs:
                if (d.get('no_trobat') or d.get('id_temes')) and not d.get('fonts') \
                        and not cancons_soltes(artistes.get(str(d.get('artista')), ''), d.get('titol', '')):
                    for k in ('no_trobat', 'proc', 'id_temes', 'art_dg', 'ap_temes'):
                        d.pop(k, None)
                    d['reintenta'] = True
                    vells += 1
        if canvis or vells:
            desa('discs.json', discs)
        if primer and id_ is None:
            fetes['identificacio_robusta'] = fetes.get('identificacio_robusta') or AVUI
            fetes['ident_versio'] = IDENT_VERSIO
            desa('migracions.json', fetes)
    if canvis:
        log(f'Pendents: {canvis} discos nous es tornen a buscar amb el nom de la carpeta net')
    if vells:
        log(f'Pendents: {vells} discos «no trobat» es tornen a buscar amb la manera nova d\'identificar')
    return canvis + vells


def repara_artista_any(id_=None):
    """Fitxes de carpetes noves del NAS amb l'any com a nom del grup («(1994)», «[1989]» o «1994», tret d'una carpeta
    «(1994)  - In The Trees»), encara que ja s'hagin trobat a Discogs: es tornen a completar i `completa()` hi posa
    l'artista de Discogs (o el busca pel títol i els temes). Un cop cada 30 dies per disc (camp `art_any`). Mai toca
    un artista escrit per l'Ignasi. 21/12/2026, cas The Watchmen. Torna quants."""
    with comu.BLOC:
        discs = llegeix('discs.json', [])
        artistes = llegeix('artistes.json', {})
        fets = 0
        for d in discs:
            if not str(d.get('id', '')).startswith('nas') or not d.get('carpeta') or d.get('art_id3') \
                    or 'titol' not in (d.get('auto') or []) and 'artista' not in (d.get('auto') or []):
                continue
            if id_ is not None and str(d.get('id')) != str(id_):
                continue
            nom = artistes.get(str(d.get('artista')), '')
            y = comu.any_solt(nom)
            if not y or (id_ is None and d.get('art_any') and d['art_any'] > (datetime.date.today() - datetime.timedelta(days=30)).isoformat()):
                continue
            if nom.strip() != y:
                d['art_vell'] = d.get('artista')
                d['artista'] = id_artista(y, artistes)
            if not d.get('any') and comu.any_valid(y):
                d['any'] = y
                d['auto'] = sorted(set(d.get('auto', [])) | {'any'})
            for k in ('no_trobat', 'proc', 'id_temes', 'art_dg', 'ap_temes'):
                d.pop(k, None)
            d['art_any'] = AVUI
            d['reintenta'] = True
            fets += 1
        if fets:
            desa('discs.json', discs)
    if fets:
        log(f"Discos amb l'any com a nom del grup: {fets} es tornen a buscar per posar-hi l'artista bo")
    return fets


def neteja_titol_nou(d):
    """Disc nou encara sense fonts amb el títol tal com venia a la carpeta («Dag With Shawn (2010)», «Can I Say
    (Reissue)»): el títol queda net, l'any va a la fitxa i es torna a buscar. Només si el títol el va posar el
    programa (no l'Ignasi). Torna True si l'ha canviat."""
    if d.get('fonts') or 'titol' not in (d.get('auto') or []):
        return False
    net, any_ = comu.titol_net(d.get('titol'))
    if not net or net == d.get('titol'):
        return False
    log(f"  Títol de la carpeta netejat: «{d.get('titol')}» ara és «{net}»" + (f' ({any_})' if any_ else ''))
    d['titol'] = net
    if any_ and not d.get('any'):
        d['any'] = any_
        d['auto'] = sorted(set(d.get('auto', [])) | {'any'})
    for k in ('no_trobat', 'proc'):
        d.pop(k, None)
    d['reintenta'] = True
    return True


def posa_any_carpeta(d, arrel):
    """Un disc nou copiat tal com venia («'77 - High Decibels», sense l'any): quan la fitxa ja té l'any, la carpeta
    passa a «Artista - Any - Títol» («'77 - 2011 - High Decibels»). L'artista i el títol són els de la carpeta.
    Torna True si l'ha reanomenada."""
    c = d.get('carpeta') or ''
    any_ = str(d.get('any') or '').strip()
    m = SENSE_ANY.match(c)
    if CARPETA.match(c) or not m or not re.match(r'^\d{4}$', any_) or re.match(r'^\d{4}$', m.group(1).strip()):
        return False
    # «Dag With Shawn (2010)» -> «Dag With Shawn» si l'any és el del disc; «MCMLXXXV (1985)» (Rufio, 2003) es queda
    net, any_p = comu.titol_net(m.group(2))
    tit = net if net and (not any_p or any_p == any_) else m.group(2)
    # l'artista i el títol de la carpeta, nets de soroll («Magpie Salute, the 2017 - The magpipe Salute  FLAC» havia
    # quedat «Magpie Salute, the 2017 - 2017 - The Magpipe Salute FLAC», 13/11/2026); si el programa n'ha corregit el
    # títol mal escrit a la fitxa, la carpeta porta el títol bo
    art = comu.nom_net(m.group(1), artista=True)[0]
    if not any_p or any_p == any_:      # «MCMLXXXV (1985)» (Rufio, 2003): l'any entre parèntesis és part del títol
        tit = comu.nom_net(tit)[0]
    if d.get('titol') and d.get('titol_abans') and NT(comu.nom_net(d['titol_abans'])[0]) == NT(tit):
        tit = d['titol']
    art, tit = comu.art_carpeta(nom_carpeta(art)), majuscules(nom_carpeta(tit))
    nou = f'{art} - {any_} - {tit}'
    if not art or not tit or re.match(r'^\d{4}$', art) or not os.path.isdir(os.path.join(arrel, c)):
        return False
    if nou.lower() != c.lower() and os.path.exists(os.path.join(arrel, nou)):
        log(f'  NAS: no reanomeno «{c}»: ja hi ha una carpeta «{nou}»')
        return False
    try:
        os.rename(os.path.join(arrel, c), os.path.join(arrel, nou))
    except OSError as e:
        log(f'  NAS: ara no puc reanomenar «{c}» ({e}); s\'hi tornarà a provar')
        return False
    d['carpeta'] = nou
    d.pop('fmt_m', None)
    log(f'  NAS: carpeta «{c}» reanomenada a «{nou}» (hi faltava l\'any)')
    return True


def _text_id3(b):
    """Text d'un marc ID3v2 (el primer octet diu la codificació)."""
    if not b:
        return ''
    enc, b = b[0], b[1:]
    try:
        t = b.decode({0: 'latin-1', 1: 'utf-16', 2: 'utf-16-be', 3: 'utf-8'}.get(enc, 'latin-1'), 'replace')
    except (LookupError, UnicodeError):
        return ''
    return t.split('\x00')[0].strip()


def etiqueta_mp3(ruta):
    """L'artista, el disc i l'any que porta l'etiqueta ID3 d'un MP3 que ja és al PC. Només es llegeix l'etiqueta
    (uns pocs kB al principi o els 128 octets del final; la caràtula se salta): mai l'àudio, i res si l'arxiu és
    «a demanda». Torna {'artista', 'disc', 'any'} (els que hi hagi)."""
    st = os.stat(ruta)
    if getattr(st, 'st_file_attributes', 0) & NO_LOCAL:
        return {}
    out = {}
    with open(ruta, 'rb') as f:
        cap = f.read(10)
        if cap[:3] == b'ID3' and len(cap) == 10:
            ver = cap[3]
            fi = 10 + (cap[6] << 21 | cap[7] << 14 | cap[8] << 7 | cap[9])
            llarg_id, llarg_cap = (3, 6) if ver == 2 else (4, 10)
            noms = {'TP1': 'artista', 'TP2': 'artista2', 'TAL': 'disc', 'TYE': 'any'} if ver == 2 else \
                {'TPE1': 'artista', 'TPE2': 'artista2', 'TALB': 'disc', 'TYER': 'any', 'TDRC': 'any'}
            pos = 10
            while pos + llarg_cap <= fi and len(out) < 4:
                f.seek(pos)
                h = f.read(llarg_cap)
                if len(h) < llarg_cap or not h[:llarg_id].strip(b'\x00'):
                    break
                fid = h[:llarg_id].decode('latin-1')
                n = int.from_bytes(h[llarg_id:llarg_id + (3 if ver == 2 else 4)], 'big')
                if ver == 4:
                    n = h[4] << 21 | h[5] << 14 | h[6] << 7 | h[7]
                if n <= 0 or pos + llarg_cap + n > fi:
                    break
                if fid in noms and n < 4096:
                    t = _text_id3(f.read(n))
                    if t:
                        out.setdefault(noms[fid], t)
                pos += llarg_cap + n                    # els marcs grossos (la caràtula) no es llegeixen
        if not out.get('artista') and not out.get('artista2') and st.st_size > 128:
            f.seek(-128, 2)
            v1 = f.read(128)
            if v1[:3] == b'TAG':
                txt = lambda b: b.split(b'\x00')[0].decode('latin-1').strip()
                out = {'disc': txt(v1[63:93]), 'artista': txt(v1[33:63]), 'any': txt(v1[93:97])}
    art = out.get('artista2') or out.get('artista') or ''
    if '/' in art or ';' in art:
        art = out.get('artista2') or re.split(r'\s*[/;]\s*', art)[0]
    res = {'artista': art.strip(), 'disc': out.get('disc', '').strip()}
    m = re.match(r'^(\d{4})', out.get('any', '').strip())
    if m:
        res['any'] = m.group(1)
    return {k: v for k, v in res.items() if v}


def sense_artista(c):
    """La carpeta no porta l'artista: «2009 - Cycle of Pain» o «In the Red». Torna (any, títol) o None."""
    m = SENSE_ANY.match(c or '')
    if m and comu.any_solt(m.group(1)):
        # també «(1994)  - In The Trees» (21/12/2026); i «(1994) - 1994 - In The Trees» no deixa l'any al títol
        y = comu.any_solt(m.group(1))
        return y, re.sub(r'^' + y + r'\s*[-–—]\s*', '', m.group(2).strip()) or m.group(2).strip()
    if not m and not CARPETA.match(c or ''):
        return '', (c or '').strip()
    return None


def artista_de_etiquetes(d, arrel, artistes):
    """Disc nou amb una carpeta sense l'artista: l'artista es treu de l'etiqueta dels MP3 (si ja són al PC), es
    torna a completar amb l'artista bo i la carpeta passarà a «Artista - Any - Títol». Torna True si l'ha canviat."""
    c = d.get('carpeta') or ''
    sa = sense_artista(c)
    nom = artistes.get(str(d.get('artista')), '')
    # només si l'artista de la fitxa és el que es va treure del nom de la carpeta (l'any o la carpeta sencera) i
    # encara no s'ha trobat a cap font d'internet (els recopilatoris «Varios» ja tenen fonts i no es toquen)
    if not sa or d.get('art_id3') or d.get('fonts') or N(nom) not in (N(sa[0]), N(c), N(comu.nom_net(c)[0])) \
            or cancons_soltes(nom, sa[1]):
        return False
    ruta = os.path.join(arrel, c)
    try:
        mp3 = sorted(os.path.join(r, f) for r, _, fs in os.walk(ruta) for f in fs if f.lower().endswith('.mp3'))
        et = {}
        for a in mp3[:3]:
            et = etiqueta_mp3(a)
            if et.get('artista'):
                break
        if not et.get('artista'):
            # els MP3 són «a demanda»: l'artista que porten els noms dels arxius («NoiseWorks - 01 - Simple Man»)
            art_n = artista_de_noms(ruta, c, d.get('titol') or sa[1])
            if art_n:
                et = {'artista': art_n}
    except OSError:
        return False
    font = 'els arxius'
    if not et.get('artista') and not dg_provat(d):
        # els MP3 són «a demanda» (o no porten l'artista): el títol i els temes de la carpeta es busquen a Discogs
        # (només el títol exacte, del mateix any i amb la majoria de temes iguals; un cop cada 30 dies)
        d['art_dg'] = AVUI
        temes = [t[1] for t in d.get('temes') or [] if len(t) > 1 and t[1]] or temes_carpeta(d)
        temes = comu.temes_nets(temes, d.get('titol') or sa[1])[0] or temes
        art_dg = DG.artista_per_titol(sa[1] if sa[0] else (d.get('titol') or sa[1]), temes, sa[0] or str(d.get('any') or ''))
        if art_dg:
            et, font = {'artista': art_dg}, 'Discogs'
    art = majuscules(nom_carpeta(et.get('artista', '')))
    if not art or N(art) in (N(nom), N(sa[0])) or re.match(r'^\d{4}$', art):
        return False
    vell = d.get('artista')
    d['artista'] = id_artista(art, artistes)
    d['art_id3'] = True
    if sa[0] and not d.get('any'):
        d['any'] = sa[0]
    elif et.get('any') and not d.get('any'):
        d['any'] = et['any']
        d['auto'] = sorted(set(d.get('auto', [])) | {'any'})
    if not sa[0] and et.get('disc') and N(d.get('titol')) == N(c):
        d['titol'] = majuscules(et['disc'])
    for k in ('no_trobat', 'proc'):
        d.pop(k, None)
    d['reintenta'] = True
    d.pop('art_dg', None)
    log(f'  NAS: la carpeta «{c}» no porta l\'artista; segons {font} és «{art}»')
    return vell


def dg_provat(d, camp='art_dg'):
    """Aquesta cerca a Discogs ja s'ha fet fa menys de 30 dies (camp amb la data de l'últim intent)."""
    try:
        return (datetime.date.today() - datetime.date.fromisoformat(d.get(camp) or '')).days < 30
    except ValueError:
        return False


def identificat_per_temes(d, dg, nom_art, artistes, motiu='pels temes de la carpeta'):
    """Disc nou que no s'ha trobat pel nom de la carpeta, però sí pels temes de dins (`Discogs.cerca_per_temes`):
    l'artista i el títol que havia tret el programa del nom de la carpeta passen a ser els de Discogs, i la carpeta
    es reanomenarà a «Artista - Any - Títol» (`posa_nom_identificat`, només amb el NAS connectat). Els anteriors es
    guarden a «artista_abans»/«titol_abans» i a dades/titols_corregits.txt. Torna (artista, títol)."""
    art = re.sub(r'\s*\(\d+\)$', '', dg.get('artista') or '').strip()
    tit = majuscules(dg.get('titol') or '')
    vell_t = d.get('titol', '')
    # els mateixos músics escrits d'una altra manera: es queda el nom de la portada, el de la carpeta
    # («Thelonious Monk Quartet With John Coltrane» / Discogs «The Thelonious Monk Quartet, John Coltrane», 27/12/2026)
    if art and comu.mateixos_musics(art, nom_art):
        art = nom_art
    if art and N(art) != N(nom_art):
        d.setdefault('artista_abans', nom_art)
        d['art_vell'] = d.get('artista')        # l'artista equivocat («1989», «Nova carpeta»): fora si es queda sense discos
        d['artista'] = id_artista(art, artistes)
        # el «mateix grup» que ha trobat és el nom de la carpeta amb notes entre parèntesis: el bo és el de Discogs
        vell_nom = artistes.get(str(d['artista']), '')
        if str(d['artista']) == str(d['art_vell']) and N(_NOTES_ARTISTA.sub(' ', vell_nom)) == N(art) and N(vell_nom) != N(art):
            artistes[str(d['artista'])] = art
            desa('artistes.json', artistes)
    else:
        art = nom_art
    if tit and NT(tit) != NT(vell_t):
        d.setdefault('titol_abans', vell_t)
        d['titol'] = tit
    d['ident_temes'] = True
    log(f"  Reconegut {motiu} «{d.get('carpeta', '')}»: és «{art} - {d.get('titol', '')}» ({'Apple Music' if 'Apple' in motiu else 'Discogs'})")
    try:
        with open(os.path.join(comu.DADES, 'titols_corregits.txt'), 'a', encoding='utf-8') as f:
            f.write(f"{AVUI}\ttemes\t{nom_art} - {vell_t}\t{art} - {d.get('titol', '')}\t{d.get('carpeta', '')}\n")
    except OSError:
        pass
    return art, d.get('titol', '')


def posa_nom_complet(d, arrel, artistes):
    """Carpeta amb un sol nom, sense guions («Noiseworks», «Days Of The New»): no se sap si és l'artista o el títol,
    però quan el disc ja s'ha trobat a Discogs (comprovat amb els temes) i la fitxa té l'any, passa a «Artista - Any - Títol» amb
    les dades de la fitxa (i després se'n formaten els arxius). Els recopilatoris («Varios») no es toquen."""
    c = d.get('carpeta') or ''
    fonts_d = d.get('fonts') or {}
    # només si el disc de Discogs s'ha comprovat amb els temes de la carpeta (no el «Touch» d'un altre grup)
    if CARPETA.match(c) or SENSE_ANY.match(c) or not fonts_d.get('Discogs') or not d.get('dg_ok'):
        return False
    if N(artistes.get(str(d.get('artista')), '')) in VARIOS:
        return False
    return posa_nom_identificat(d, arrel, artistes, 'amb les dades de la fitxa')


def posa_nom_identificat(d, arrel, artistes, motiu='reconeguda pels temes'):
    """Carpeta d'un disc reconegut pels temes: passa a «Artista - Any - Títol» amb l'artista i el títol bons (després
    se'n formaten els arxius). Si encara no té l'any, s'espera. Torna True si l'ha reanomenada."""
    c = d.get('carpeta') or ''
    any_ = str(d.get('any') or '').strip()
    art = comu.art_carpeta(nom_carpeta(artistes.get(str(d.get('artista')), '')))
    tit = majuscules(nom_carpeta(d.get('titol') or ''))
    if not art or not tit or not re.match(r'^\d{4}$', any_) or not os.path.isdir(os.path.join(arrel, c)):
        return False
    nou = f'{art} - {any_} - {tit}'
    if nou == c:
        d.pop('ident_temes', None)
        return False
    if nou.lower() != c.lower() and os.path.exists(os.path.join(arrel, nou)):
        log(f'  NAS: no reanomeno «{c}»: ja hi ha una carpeta «{nou}»')
        return False
    try:
        os.rename(os.path.join(arrel, c), os.path.join(arrel, nou))
    except OSError as e:
        log(f'  NAS: ara no puc reanomenar «{c}» ({e}); s\'hi tornarà a provar')
        return False
    d['carpeta'] = nou
    d.pop('fmt_m', None)
    d.pop('ident_temes', None)
    log(f'  NAS: carpeta «{c}» reanomenada a «{nou}» ({motiu})')
    return True


# «pod; Levee Walkers-12-Freedom Song»: l'artista davant del número de pista entre guionets enganxats (08/12/2026)
NOM_ARTISTA_JUNT = re.compile(r'^([^\d\s][^-–—]*\s[^-–—]*[^\W\d_])[-–—](?:\d{1,2}|0\d{2})[-–—]\s*\S')
NOM_AMB_ARTISTA = re.compile(r'^(.+?)\s+[-–—]\s+(?:(.+?)\s+[-–—]\s+)?(?:(?:CD|Disc)\s*\d{1,2}\s+[-–—]\s+)?\d{1,3}\s*[-–—.]\s*\S', re.I)


def artista_de_noms(ruta, carpeta, titol):
    """L'artista que porten els noms dels arxius de música («NoiseWorks - 01 - Simple Man.mp3» o «Noiseworks - Touch -
    01 - Simple Man.mp3»), sense obrir-los: només si és el mateix a la majoria d'arxius i no és el títol del disc ni
    el nom de la carpeta. Torna el nom o ''."""
    noms = [comu.sep_guions_baixos(os.path.splitext(f)[0]) for _, _, fs in os.walk(ruta) for f in fs
            if os.path.splitext(f)[1].lower() in EXT]
    if len(noms) < 2:
        return ''
    comptes = {}
    for n in noms:
        m = NOM_AMB_ARTISTA.match(n) or NOM_ARTISTA_JUNT.match(n)
        if m:
            a = re.sub(r'^[^;]*;\s*', '', m.group(1)).strip()     # «pod; Levee Walkers» -> «Levee Walkers»
            comptes.setdefault(N(a), [a, 0])[1] += 1
    if not comptes:
        return ''
    k, (art, n) = max(comptes.items(), key=lambda x: x[1][1])
    if n < 0.6 * len(noms) or not k or k in (N(carpeta), N(titol)) or re.match(r'^\d+$', k):
        return ''
    return art


def posa_artista_carpeta(d, arrel, artistes):
    """Carpeta sense l'artista, amb l'artista ja tret dels arxius i l'any a la fitxa: «Artista - Any - Títol»."""
    c = d.get('carpeta') or ''
    sa = sense_artista(c)
    any_ = str(d.get('any') or '').strip()
    art = comu.art_carpeta(nom_carpeta(artistes.get(str(d.get('artista')), '')))
    if not sa or not d.get('art_id3') or not art or not re.match(r'^\d{4}$', any_):
        return False
    nou = f"{art} - {any_} - {majuscules(nom_carpeta(sa[1] if sa[0] else d.get('titol') or sa[1]))}"
    if nou.lower() != c.lower() and os.path.exists(os.path.join(arrel, nou)):
        log(f'  NAS: no reanomeno «{c}»: ja hi ha una carpeta «{nou}»')
        return False
    try:
        os.rename(os.path.join(arrel, c), os.path.join(arrel, nou))
    except OSError as e:
        log(f'  NAS: ara no puc reanomenar «{c}» ({e}); s\'hi tornarà a provar')
        return False
    d['carpeta'] = nou
    d.pop('fmt_m', None)
    log(f'  NAS: carpeta «{c}» reanomenada a «{nou}» (hi faltava l\'artista)')
    return True


CONFLICTE = re.compile(r'_(?:Case)?Conflict|\(Conflict', re.I)


def copies_arxius(d, arrel):
    """Arxius repetits dins de la carpeta d'un disc: el mateix tema dues vegades amb noms diferents
    («The Mighty Short Bus - Rogue Nation - 01 - Fire.mp3» i «Mighty Short Bus, The - Rogue Nation - 01 - Fire.mp3»).
    Passa quan el Synology Drive torna a crear l'arxiu amb el nom d'abans d'un canvi de nom (05/11/2026), o en fa
    una còpia de conflicte («..._CaseConflict.mp3»). Només són còpies si tenen la mateixa mida i el mateix número
    de pista, i la mateixa data (o una és còpia de conflicte); es queda el que ja té el format bo. No s'obre cap
    arxiu. Torna [(ruta de la còpia, ruta de la que es queda)]."""
    c = d.get('carpeta')
    m = CARPETA.match(c or '')
    ruta = os.path.join(arrel, c or '')
    if not m or not os.path.isdir(ruta):
        return []
    art, tit = comu.art_arxius(m.group(1).strip()), m.group(3).strip()     # arxius: «The Fumes - ...» (14/11/2026)
    discs = {N(t[1]): int(t[3][2:]) for t in d.get('temes') or []
             if len(t) > 3 and re.match(r'^CD\d+$', str(t[3])) and N(t[1])}
    out = []
    pref = N(art) + N(tit)

    def lax(f):
        # el número de pista i el títol llegits de qualsevol manera («… - CD1 - Foiled - 10 - Drilled…», «13 - -»)
        m_ = re.match(r'^(?:.*[-–—]\s*)?(\d{2,3})\s*[-–—.]?\s*(.*)$', comu.sense_conflicte(os.path.splitext(f)[0]))
        return (int(m_.group(1)), N(m_.group(2).strip(' -–—'))) if m_ else None

    for root, _, files in os.walk(ruta):
        sub = os.path.relpath(root, ruta)
        mc = re.search(r'(?:CD|Disc|Disco|Disk)\s*(\d{1,2})\b', sub, re.I) if sub != '.' else None
        grups = {}
        for f in files:
            if os.path.splitext(f)[1].lower() not in EXT:
                continue
            try:
                st = os.stat(os.path.join(root, f))
            except OSError:
                continue
            if st.st_size:
                grups.setdefault((st.st_size, os.path.splitext(f)[1].lower()), []).append((f, st.st_mtime))
        for (_, ext), fs in grups.items():
            if len(fs) < 2:
                continue
            noms = {f: nom_arxiu(art, tit, os.path.splitext(f)[0], int(mc.group(1)) if mc else None, discs) for f, _ in fs}
            if any(not x for x in noms.values()) or len({x[0] for x in noms.values()}) != 1:
                continue        # no és clar que siguin el mateix tema: no es toca
            bons = [f for f, _ in fs if f == noms[f][1] + os.path.splitext(f)[1]]
            if len(bons) != 1:
                bons = [f for f, _ in fs if not CONFLICTE.search(f)]
            # dos arxius amb el format, la mateixa mida i el mateix número però el títol escrit diferent, restes d'una
            # correcció de novembre («Heart Shaped Box» / «Heart-Shaped Box», «Rock Show» / «Rrock Show»): es queda
            # el que té el títol de la fitxa (28/12/2026)
            fitxa = {N(t[1]) for t in d.get('temes') or [] if len(t) > 1 and N(t[1])}
            corregit = False
            if len(bons) > 1:
                amb = [f for f in bons if N(noms[f][1].rsplit(' - ', 1)[-1]) in fitxa]
                if len(amb) > 1:        # «Últimas» / «Ultimas»: el que és igual lletra per lletra que la fitxa
                    exacte = {majuscules(t[1]) for t in d.get('temes') or [] if len(t) > 1 and t[1]}
                    amb = [f for f in amb if noms[f][1].rsplit(' - ', 1)[-1] in exacte]
                if len(amb) == 1:
                    bons, corregit = amb, True
            if len(bons) != 1:
                continue
            bo = bons[0]
            mt = dict(fs)[bo]
            tb = N(noms[bo][1].rsplit(' - ', 1)[-1])
            for f, t in fs:
                if f == bo:
                    continue
                semblant = corregit and SequenceMatcher(
                    None, N(noms[f][1].rsplit(' - ', 1)[-1]), tb).ratio() >= 0.85
                if abs(t - mt) <= 2 or CONFLICTE.search(f) or semblant:
                    out.append((os.path.join(root, f), os.path.join(root, bo)))
        # regla general (29/12/2026): dos arxius de la mateixa carpeta amb la mateixa mida al byte, el mateix número de
        # pista i el mateix títol són el mateix arxiu amb el nom d'abans d'un canvi de nom («Libertine - … - 07 - In
        # Heaven» i «American Heartbreak - Libertine - … - 07 - In Heaven»; «… - CD1 - Foiled - 10 - …» i «… - Disc 1 -
        # 10 - …»; «13 - -» i «13 -»): es queda el que té el format (o, si cap, el del nom més complet)
        ja = {x[0] for x in out} | {x[1] for x in out}
        for (_, ext), fs in grups.items():
            per_num = {}
            for f, _t in fs:
                x = lax(f)
                if x and os.path.join(root, f) not in ja:
                    per_num.setdefault(x[0], []).append((f, x[1]))
            for g in per_num.values():
                if len(g) < 2:
                    continue
                # «CD1 - 01 - Intro» i «CD2 - 01 - Intro»: de discos diferents, no són còpies
                cds_g = {int(x.group(1)) for f, _ in g for x in [re.search(r'\b(?:CD|Disc|Disco|Disk)\s*(\d{1,2})\b', f, re.I)] if x}
                if len(cds_g) > 1:
                    continue
                t0 = g[0][1]
                if any(t_ != t0 and SequenceMatcher(None, t_, t0).ratio() < 0.85 for _, t_ in g):
                    continue
                amb_f = [f for f, _ in g if te_format(os.path.splitext(f)[0], pref)]
                if len(amb_f) > 1:
                    continue        # dos arxius amb el format: ho decideix la regla de dalt o no es toca
                bo = amb_f[0] if amb_f else max((f for f, _ in g), key=lambda f: (N(f).startswith(N(art)), len(f), f))
                out += [(os.path.join(root, f), os.path.join(root, bo)) for f, _ in g if f != bo]
        # sempre es queda la còpia de més qualitat (norma de l'Ignasi, 29/12/2026): dos arxius del mateix format amb el
        # mateix número de pista i el mateix títol (o el mateix amb la cua d'una còpia: «06 Steppin Away 1», «09 Sister
        # Tease (1)») i mida diferent són el mateix tema baixat dues vegades: es queda el més gros i l'altre va a la
        # paperera; el que es queda agafa el nom sense la cua. Tercer element: el nom que ha de tenir el que es queda.
        ja = {x[0] for x in out} | {x[1] for x in out}
        per_num = {}
        for (mida, ext), fs in grups.items():
            for f, _t in fs:
                x = lax(f)
                if x and x[1] and os.path.join(root, f) not in ja:
                    per_num.setdefault((ext, x[0]), []).append((f, x[1], mida))
        for g in per_num.values():
            if len(g) < 2 or len({m_ for _, _, m_ in g}) != len(g):
                continue
            cds_g = {int(x.group(1)) for f, _, _ in g for x in [re.search(r'\b(?:CD|Disc|Disco|Disk)\s*(\d{1,2})\b', f, re.I)] if x}
            if len(cds_g) > 1:
                continue
            curt = min((t_ for _, t_, _ in g), key=len)
            if any(t_ != curt and not re.fullmatch(re.escape(curt) + r'\d', t_) for _, t_, _ in g):
                continue        # títols diferents: poden ser dos temes; no es toca
            bo = max(g, key=lambda x: x[2])[0]
            net = min((f for f, t_, _ in g if t_ == curt), key=len)
            out += [(os.path.join(root, f), os.path.join(root, bo), os.path.join(root, net)) for f, _, _ in g if f != bo]
    return out


CAMI_MAX = 235


def carpeta_paperera(arrel):
    """La paperera de duplicats d'avui. 29/12/2026 (ordre de l'Ignasi: «fes la paperera que proposes»): ja no és
    «Mi Musica\\.Paperera duplicats <data>» sinó «Paperera duplicats <data>» AL COSTAT de «Mi Musica» (a
    C:\\SynologyMusic), sense el punt. El Synology Drive no puja al NAS cap carpeta que comenci amb un punt: moure-hi
    un arxiu l'esborrava del NAS i la còpia quedava només al PC (334 arxius «a demanda» van quedar com a marcadors
    buits). Ara la paperera també és al NAS (per al NAS és un canvi de lloc, no es torna a pujar res) i, com que és
    fora de «Mi Musica», el programa no la llegeix com a discos."""
    return os.path.join(os.path.dirname(os.path.normpath(arrel)), f'Paperera duplicats {AVUI}')


def desti_paperera(paperera, rel, origen):
    """On va un arxiu o una carpeta dins de «.Paperera duplicats <data>», sense passar mai del límit de camins de
    Windows (260 caràcters): el Synology Drive no puja un moviment amb el camí més llarg («Failed to CreateFile») i
    el NAS torna a baixar l'arxiu al lloc vell (29/12/2026: Coheed And Cambria i Monk, 4 arxius que tornaven a la
    carpeta). Si el camí seria massa llarg, s'escurça el nom de la carpeta dins de la paperera i, si encara cal, el
    de l'arxiu; si el destí ja existeix, s'hi afegeix «~2», «~3»…"""
    parts = rel.replace('/', os.sep).split(os.sep)
    carpeta, resta = parts[0], os.sep.join(parts[1:])
    es_carpeta = os.path.isdir(origen)
    if es_carpeta:
        dins = max((len(os.path.relpath(os.path.join(r, f), origen)) for r, _, fs in os.walk(origen) for f in fs), default=0)
        dins += 1 if dins else 0
    else:
        dins = len(resta) + (1 if resta else 0)
    sobra = len(paperera) + 1 + len(carpeta) + dins + 3 - CAMI_MAX
    if sobra > 0:
        if es_carpeta or resta:
            carpeta = carpeta[:max(12, len(carpeta) - sobra)].rstrip(' .-–—,')
        sobra = len(paperera) + 1 + len(carpeta) + dins + 3 - CAMI_MAX
        if sobra > 0 and not es_carpeta:
            nom, e = os.path.splitext(parts[-1])
            parts[-1] = nom[:max(12, len(nom) - sobra)].rstrip(' .-–—,') + e
            resta = os.sep.join(parts[1:])
            if not resta:
                carpeta = parts[0]
    base = os.path.join(paperera, carpeta, resta) if resta else os.path.join(paperera, carpeta)
    desti, n = base, 1
    while os.path.exists(desti):
        n += 1
        b, e = ('', '') if es_carpeta else os.path.splitext(base)
        desti = f'{b}~{n}{e}' if not es_carpeta else f'{base}~{n}'
    return desti


def bitrate_de_nou(d):
    """Els arxius de la carpeta han canviat per uns de més qualitat: el bitrate de la fitxa es torna a calcular
    sempre, també si era de l'Access o escrit a mà (norma de l'Ignasi, 29/12/2026: «hi haurà que actualitzar el
    bitrate a totes les fitxes on es modifiqui»); el d'abans, si no era del programa, queda a `bitrate_abans`."""
    if d.get('bitrate'):
        if 'bitrate' not in (d.get('auto') or []):
            d.setdefault('bitrate_abans', d['bitrate'])
        d.pop('bitrate', None)
    d.pop('br', None)


def treu_copies_arxius(discs, arrel, mtimes, forca=False):
    """Norma de l'Ignasi (05/11/2026): tot el que està repetit al NAS es mou a «Mi Musica\\.Paperera duplicats <data>»
    (no s'esborra; ell la revisa abans d'esborrar-la), amb un registre a dades/duplicats_moguts_<data>.txt.
    Només les carpetes que han canviat des de l'última vegada (camp dup_m). Cal que el NAS estigui connectat."""
    paperera = carpeta_paperera(arrel)
    moguts = canvi = 0
    for d in discs:
        c = d.get('carpeta')
        if c not in mtimes or not CARPETA.match(c):
            continue
        # també si la carpeta encara té còpies de conflicte del Synology, encara que no hagi canviat (28/12/2026)
        if not forca and d.get('dup_m') == mtimes[c] and not any(CONFLICTE.search(f) for _, _, fs in os.walk(os.path.join(arrel, c))
                                                   for f in fs):
            continue
        n = 0
        qualitat = False
        for x_ in copies_arxius(d, arrel):
            f, bo = x_[:2]
            desti = desti_paperera(paperera, os.path.relpath(f, arrel), f)
            try:
                os.makedirs(os.path.dirname(desti), exist_ok=True)
                if os.path.exists(desti):
                    b, e = os.path.splitext(desti)
                    desti = f'{b} ({int(time.time())}){e}'
                os.rename(f, desti)
            except OSError as e:
                log(f'  NAS: ara no puc moure la còpia «{os.path.relpath(f, arrel)}» ({e}); s\'hi tornarà a provar')
                n = -1
                break
            n += 1
            if len(x_) > 2:         # es queda la de més qualitat, amb el nom net (sense la cua de la còpia)
                qualitat = True
                if x_[2] != bo and not os.path.exists(x_[2]):
                    try:
                        os.rename(bo, x_[2])
                        bo = x_[2]
                    except OSError:
                        pass
            try:
                with open(os.path.join(comu.DADES, f'duplicats_moguts_{AVUI}.txt'), 'a', encoding='utf-8') as r:
                    r.write(f'{datetime.datetime.now():%H:%M:%S}\tarxiu repetit\t{os.path.relpath(f, arrel)}'
                            f'\t-> {os.path.relpath(desti, arrel)}\t(es queda «{os.path.basename(bo)}»)\n')
            except OSError:
                pass
        if n > 0:
            log(f'  NAS: {n} arxius repetits de «{c}» moguts a «Paperera duplicats {AVUI}»')
            mtimes[c] = os.stat(os.path.join(arrel, c)).st_mtime
            moguts += n
            if qualitat:
                bitrate_de_nou(d)
        if n >= 0:
            d['dup_m'] = mtimes[c]
            canvi += 1
    if moguts:
        log(f'NAS: {moguts} arxius repetits moguts a «Paperera duplicats {AVUI}»')
    return canvi


SENSE_PERDUA = ('.flac', '.ape', '.wav')


def bitrate_mp3_carpeta(d, ruta):
    """Bitrate dels MP3 d'una carpeta: la capçalera dels que ja són al PC (mai s'obren els «a demanda») o,
    si no, el que diu la fitxa (el bitrate de la fitxa sempre és el dels MP3). None si no se sap."""
    mp3 = []
    for root, _, files in os.walk(ruta):
        for f in files:
            if f.lower().endswith('.mp3'):
                st = os.stat(os.path.join(root, f))
                mp3.append((os.path.join(root, f), st.st_size, not getattr(st, 'st_file_attributes', 0) & NO_LOCAL))
    br = bitrate_capcaleres(mp3) if mp3 else None
    br = br or str(d.get('bitrate') or '').strip()
    return br if re.match(r'^(\d{2,3}|VBR ~\d+)$', br) else None


def formats_repetits(d, arrel):
    """El mateix tema en MP3 i en FLAC (o un altre format sense pèrdua) a la carpeta d'un disc.
    Norma de l'Ignasi (11/11/2026): només en pot quedar un; si l'MP3 és de 320 es queda l'MP3, si és de menys
    (o variable), el FLAC. Torna (format que se'n va, [rutes dels arxius que se'n van]) o None.
    Només si cada tema repetit té exactament un arxiu de cada format i se sap el bitrate. No s'obre cap àudio."""
    c = d.get('carpeta')
    m = CARPETA.match(c or '')
    ruta = os.path.join(arrel, c or '')
    if not m or not os.path.isdir(ruta):
        return None
    art, tit = comu.art_arxius(m.group(1).strip()), m.group(3).strip()     # arxius: «The Fumes - ...» (14/11/2026)
    discs = {N(t[1]): int(t[3][2:]) for t in d.get('temes') or []
             if len(t) > 3 and re.match(r'^CD\d+$', str(t[3])) and N(t[1])}
    parells = []
    for root, _, files in os.walk(ruta):
        sub = os.path.relpath(root, ruta)
        mc = re.search(r'(?:CD|Disc|Disco|Disk)\s*(\d{1,2})\b', sub, re.I) if sub != '.' else None
        grups = {}
        for f in files:
            ext = os.path.splitext(f)[1].lower()
            if ext != '.mp3' and ext not in SENSE_PERDUA:
                continue
            x = nom_arxiu(art, tit, os.path.splitext(f)[0], int(mc.group(1)) if mc else None, discs)
            if not x:
                continue
            grups.setdefault(x[0], []).append((ext, os.path.join(root, f)))
        for g in grups.values():
            exts = [e for e, _ in g]
            if len(g) < 2:
                continue
            if len(g) != 2 or exts.count('.mp3') != 1 or len(set(exts)) != 2:
                return None         # no és clar: no es toca res
            parells.append(dict(g))
    if not parells:
        return None
    br = bitrate_mp3_carpeta(d, ruta)
    if not br:
        return None
    if br == '320':
        return 'flac', [r for p in parells for e, r in p.items() if e != '.mp3']
    return 'mp3', [p['.mp3'] for p in parells]


def treu_formats_repetits(discs, arrel, mtimes):
    """Mou a la paperera de duplicats el format que sobra (vegeu formats_repetits()) i ho apunta al registre.
    Si el suport i el bitrate de la fitxa els havia posat el programa, s'actualitzen."""
    paperera = carpeta_paperera(arrel)
    canvi = 0
    for d in discs:
        c = d.get('carpeta')
        if c not in mtimes or d.get('dfm_m') == mtimes[c] or not CARPETA.match(c):
            continue
        r = formats_repetits(d, arrel)
        n = 0
        if r:
            fora, rutes = r
            for f in rutes:
                desti = desti_paperera(paperera, os.path.relpath(f, arrel), f)
                try:
                    os.makedirs(os.path.dirname(desti), exist_ok=True)
                    if os.path.exists(desti):
                        b, e = os.path.splitext(desti)
                        desti = f'{b} ({int(time.time())}){e}'
                    os.rename(f, desti)
                except OSError as e:
                    log(f'  NAS: ara no puc moure «{os.path.relpath(f, arrel)}» ({e}); s\'hi tornarà a provar')
                    n = -1
                    break
                n += 1
                try:
                    with open(os.path.join(comu.DADES, f'duplicats_moguts_{AVUI}.txt'), 'a', encoding='utf-8') as fr:
                        fr.write(f'{datetime.datetime.now():%H:%M:%S}\tformat repetit ({fora})\t'
                                 f'{os.path.relpath(f, arrel)}\t-> {os.path.relpath(desti, arrel)}\n')
                except OSError:
                    pass
            if n > 0:
                queda = 'flac' if fora == 'mp3' else 'mp3'
                log(f'  NAS: «{c}» tenia els temes en MP3 i FLAC: {n} arxius {fora.upper()} moguts a '
                    f'«Paperera duplicats {AVUI}» (es queda el {queda.upper()})')
                auto = d.get('auto') or []
                if 'suport' in auto:
                    L = [x for x in comu.suports(d) if x != fora]
                    d['suport'] = ', '.join(L)
                if fora == 'mp3' and 'bitrate' in auto:
                    d['bitrate'] = 'Flac'
                mtimes[c] = os.stat(os.path.join(arrel, c)).st_mtime
        if n >= 0:
            d['dfm_m'] = mtimes[c]
            canvi += 1
    return canvi


# ---------- Guardià del format del NAS (norma fixa, 22/11/2026) ----------
# L'Ignasi havia demanat moltes vegades que totes les carpetes siguin «Artista - Any - Títol» i tots els arxius
# «Artista - Títol - 01 - Cançó». Fallava perquè cada camí de reanomenar depenia d'una marca d'un sol cop
# («ident_temes», «art_id3», «dg_ok»...) que es perdia si es desava la fitxa des de la pàgina, i perquè una carpeta
# copiada de nou d'un disc que ja hi era quedava ignorada per sempre. El guardià no depèn de cap marca: a cada
# execució amb el NAS connectat compara TOTES les carpetes i arxius amb el format a partir de les dades de la
# fitxa, arregla el que pot i escriu dades/format_nas_informe.txt amb el que no.

def nom_esperat(d, artistes):
    """El nom «Artista - Any - Títol» que ha de dur la carpeta segons la fitxa, o None si la fitxa encara no té
    l'artista, l'any o el títol (o és la carpeta «Varios» de cançons soltes)."""
    art_nom = (artistes.get(str(d.get('artista')), '') or '').strip()
    any_ = str(d.get('any') or '').strip()
    tit = (d.get('titol') or '').strip()
    if not art_nom or not tit or not re.match(r'^\d{4}$', any_) or comu.any_solt(art_nom) \
            or cancons_soltes(art_nom, tit) or N(art_nom) in VARIOS and N(tit) in VARIOS:
        return None
    art = comu.art_carpeta(nom_carpeta(art_nom))
    tit = majuscules(nom_carpeta(tit))
    if not art or not tit:
        return None
    return f'{art} - {any_} - {tit}'


def identificat(d):
    """La fitxa ja s'ha trobat a internet (Discogs o MusicBrainz): les seves dades valen per anomenar la carpeta."""
    f = d.get('fonts') or {}
    return bool(f.get('Discogs') or f.get('MusicBrainz'))


def anys_tornats():
    """{id: any} dels discos als quals el programa ha tornat l'any d'abans (línies «tornat» de dades/anys_corregits.txt,
    l'última de cada disc): la carpeta també ha de tornar a aquest any, encara que les fonts no el confirmin
    (29/12/2026: 86 carpetes s'havien quedat amb l'any de Discogs sol). Si després canvies l'any a mà, ja no val."""
    out = {}
    try:
        with open(os.path.join(comu.DADES, 'anys_corregits.txt'), encoding='utf-8') as f:
            for li in f:
                p_ = li.rstrip('\n').split('\t')
                if len(p_) >= 6:
                    if p_[5].startswith('tornat'):
                        out[p_[1]] = p_[4]
                    else:
                        out.pop(p_[1], None)
    except OSError:
        pass
    return out


def carpetes_any_programa():
    """{carpeta d'ara: any que portava abans} de les carpetes a les quals el PROGRAMA va canviar l'any (línies del
    registre «carpeta «A - 1998 - T» reanomenada a «A - 1990 - T» (any de l'original…»). Quan un any torna al d'abans,
    la carpeta només hi torna si l'any que porta l'hi havia posat el programa: una carpeta que ja portava aquell any
    (l'Ignasi l'havia anomenat així: «Alice In Chains - 1990 - Facelift» amb fitxa 1998) no es toca (29/12/2026,
    revisió externa)."""
    out = {}
    for nom in ('registre-anterior.txt', 'registre.txt'):
        try:
            with open(os.path.join(comu.DADES, nom), encoding='utf-8', errors='replace') as f:
                for li in f:
                    if "(any de l'original" not in li:
                        continue
                    m_ = re.search(r'carpeta «(.+)» reanomenada a «(.+)» \(any de l\'original', li)
                    a_ = CARPETA.match(m_.group(1)) if m_ else None
                    if a_:
                        out[m_.group(2)] = a_.group(2)
        except OSError:
            pass
    return out


def guardia_carpetes(discs, arrel, mtimes, artistes, informe):
    """Carpetes que no tenen el format «Artista - Any - Títol»: si la fitxa ja està identificada i té l'artista,
    l'any i el títol, la carpeta passa a aquest nom (sense dependre de cap marca). També les carpetes amb format
    on el programa ha corregit l'artista de la fitxa amb Discogs («Jack Endino - 1992 - Endino's Earthworm» ->
    «Endino's Earthworm - 1992 - Endino's Earthworm»). El que no es pot arreglar va a l'informe. Torna quants
    canvis ha fet."""
    canvi = 0
    tornats = anys_tornats()
    any_prog = carpetes_any_programa() if tornats else {}
    for d in discs:
        c = d.get('carpeta')
        if c not in mtimes:
            continue
        if canvi and canvi % 20 == 0 and not comu.nas_connectat(cache=0):
            # 28/12/2026: cada 20 canvis de nom es torna a mirar que el Synology Drive segueix en marxa
            informe.append('Guardià aturat a mitja feina: el Synology Drive ha deixat de respondre')
            break
        m = CARPETA.match(c)
        art_nom = artistes.get(str(d.get('artista')), '')
        any_f = str(d.get('any') or '').strip()
        # 29/12/2026: l'any triat per l'Ignasi amb els botons de l'avís «Any del disc» (camp any_meu) també va a la carpeta
        any_cal = bool(m) and (d.get('any_ok') and any_f == d['any_ok'] or comu.any_valid(any_f) and str(d.get('any_meu') or '') == any_f or any_f and tornats.get(str(d.get('id'))) == any_f
                                and (any_prog.get(c) == any_f or d.get('carp_any') == any_f)) \
            and m.group(2) != any_f
        # «… - Welcome To The Cruel World [Album]»: l'etiqueta del tipus de disc no és del títol (29/12/2026)
        tit3 = m.group(3).strip() if m else ''
        tit_net = comu._TIPUS_DISC.sub('', tit3).strip()
        tit_cal = bool(tit_net) and tit_net != tit3 and not comu._TIPUS_DISC.search(str(d.get('titol') or ''))
        if m and (any_cal or tit_cal) and identificat(d) \
                and not cancons_soltes(art_nom, d.get('titol') or ''):
            # carpeta amb format però amb un any que no és el de l'original, comprovat amb les fonts (revisa_anys,
            # 27/12/2026): només canvia l'any; l'artista i el títol de la carpeta es queden com són
            nou = f"{m.group(1).strip()} - {any_f if any_cal else m.group(2)} - {tit_net if tit_cal else tit3}"
            if nou.lower() != c.lower() and os.path.exists(os.path.join(arrel, nou)):
                informe.append(f'Carpeta amb l\'any equivocat: «{c}» (ja hi ha una carpeta «{nou}»)')
                continue
            try:
                os.rename(os.path.join(arrel, c), os.path.join(arrel, nou))
            except OSError as e:
                log(f'  NAS: ara no puc reanomenar «{c}» ({e}); s\'hi tornarà a provar')
                informe.append(f'Carpeta amb l\'any equivocat: «{c}» (no s\'ha pogut reanomenar: {e})')
                continue
            if any_cal:
                d['carp_any'] = m.group(2)      # l'any que portava la carpeta abans que el programa el canviés
            d['carpeta'] = nou
            mtimes[nou] = mtimes.pop(c)
            canvi += 1
            log(f'  NAS: carpeta «{c}» reanomenada a «{nou}» (' + (f'any de l\'original, {any_f}' if any_cal else 'sense l\'etiqueta del tipus de disc') + ')')
            continue
        if m:
            # carpeta amb format: només si l'artista de la carpeta és el d'abans d'una correcció del programa
            # o si l'artista de la carpeta és tot en minúscules i el de la fitxa no («jetboy - 1988 - …», 09/12/2026)
            minusc = m.group(1) == m.group(1).lower() and art_nom != art_nom.lower() and re.search(r'[a-z]', m.group(1)) \
                and comu.mateix_artista(m.group(1), art_nom)
            if not minusc and not (d.get('artista_abans') and 'artista' in (d.get('auto') or [])
                    and N(comu.nom_net(m.group(1), artista=True)[0]) == N(comu.nom_net(d['artista_abans'], artista=True)[0])
                    and N(d['artista_abans']) != N(art_nom)):
                continue
        if cancons_soltes(art_nom, d.get('titol') or '') or N(c) in VARIOS:
            continue
        nou = nom_esperat(d, artistes)
        if not identificat(d) or not nou:
            falta = [x for x, v in (('artista', art_nom and not re.match(r'^\d{4}$', art_nom.strip())),
                                     ('any', re.match(r'^\d{4}$', str(d.get('any') or '').strip())),
                                     ('títol', d.get('titol')), ('trobar-lo a Discogs o MusicBrainz', identificat(d))) if not v]
            informe.append(f'Carpeta sense el format: «{c}» (a la fitxa li falta: {", ".join(falta)})')
            continue
        if nou == c:
            continue
        if nou.lower() != c.lower() and os.path.exists(os.path.join(arrel, nou)):
            informe.append(f'Carpeta sense el format: «{c}» (ja hi ha una carpeta «{nou}»)')
            continue
        try:
            os.rename(os.path.join(arrel, c), os.path.join(arrel, nou))
        except OSError as e:
            log(f'  NAS: ara no puc reanomenar «{c}» ({e}); s\'hi tornarà a provar')
            informe.append(f'Carpeta sense el format: «{c}» (no s\'ha pogut reanomenar: {e})')
            continue
        d['carpeta'] = nou
        for k in ('fmt_m', 'ident_temes'):
            d.pop(k, None)
        mtimes[nou] = mtimes.pop(c)
        canvi += 1
        log(f'  NAS: carpeta «{c}» reanomenada a «{nou}» (guardià del format, amb les dades de la fitxa)')
    return canvi


def te_format(base, pref):
    """«Artista - Títol - [Disc N - ]NN - Cançó» amb l'artista i el títol de la carpeta (pref = N(artista) + N(títol)).
    Es prova cada « - » com a final d'«Artista - Títol», perquè el títol del tema pot començar amb números
    («07 - 20 - 20 Faith», «03 - 10 Days Late»)."""
    return any(N(base[:x.start()]) == pref and FORMAT_RESTA.match(base[x.end():])
               for x in re.finditer(r'\s+[-–—]\s+', base))


def arxius_sense_format(d, arrel):
    """Els arxius de música de la carpeta que no tenen el format «Artista - Títol - 01 - Cançó» (o «Disc 2 - 01»)
    amb l'artista i el títol de la carpeta. Només mira els noms."""
    c = d.get('carpeta')
    m = CARPETA.match(c or '')
    ruta = os.path.join(arrel, c or '')
    if not m or not os.path.isdir(ruta):
        return []
    pref = N(comu.art_arxius(m.group(1).strip())) + N(m.group(3).strip())
    out = []
    for root, _, files in os.walk(ruta):
        for f in files:
            if os.path.splitext(f)[1].lower() not in EXT:
                continue
            base = os.path.splitext(f)[0]
            if comu.sense_conflicte(base) != base:
                out.append(os.path.relpath(os.path.join(root, f), ruta))     # còpia de conflicte: cal treure-li la cua
                continue
            if not te_format(base, pref):
                out.append(os.path.relpath(os.path.join(root, f), ruta))
    return out


# «(Bonus CD) - 01 - …», «Bonus Disc - 01 - …»: el disc de regals d'una edició també és un format bo (29/12/2026)
FORMAT_RESTA = re.compile(r'^(?:(?:Disc\s*\d{1,2}|\(?Bonus\s+(?:CD|Disc)\)?)\s*[-–—]\s*)?\d{2,3}\s+[-–—]\s+\S', re.I)


def qualitat_carpeta(ruta):
    """Mida mitjana per tema dels arxius de música (més gran = més qualitat; FLAC primer). No obre res."""
    mides, flac = [], 0
    for root, _, files in os.walk(ruta):
        for f in files:
            ext = os.path.splitext(f)[1].lower()
            if ext in EXT:
                try:
                    mides.append(os.stat(os.path.join(root, f)).st_size)
                except OSError:
                    pass
                flac += ext in SENSE_PERDUA
    return (1 if flac and flac * 2 >= len(mides) else 0, sum(mides) / len(mides) if mides else 0)


def firma_arxius(ruta):
    """Els arxius de música d'una carpeta amb la seva mida: [(subcarpeta/nom en minúscules, mida)], ordenats. Només
    llegeix noms i mides (no obre ni descarrega res, tampoc els arxius «a demanda» del Synology Drive)."""
    f = []
    for root, _, files in os.walk(ruta):
        sub = os.path.relpath(root, ruta)
        for a in files:
            if os.path.splitext(a)[1].lower() in EXT:
                f.append(((a if sub == '.' else os.path.join(sub, a)).lower(), os.path.getsize(os.path.join(root, a))))
    return tuple(sorted(f))


def treu_carpetes_bessones(discs, arrel, mtimes, informe):
    """Norma de l'Ignasi (05/11/2026, tot el que està repetit va a la paperera) i cas del 28/12/2026: el Synology
    Drive, tancat mentre el guardià canviava l'any de 218 carpetes, en tornar-se a obrir va tornar a baixar les
    carpetes amb el nom d'abans. Una carpeta sense fitxa que té exactament els mateixos arxius (3 o més, el mateix
    nom i la mateixa mida) que la carpeta d'una fitxa és una còpia: va a «.Paperera duplicats <data>» i es queda la
    de la fitxa. Si cap de les dues té fitxa, o en tenen totes dues, no es toca (va a l'informe). Torna quantes
    carpetes ha mogut."""
    de_fitxa = {d.get('carpeta') for d in discs if d.get('carpeta') in mtimes}
    grups = {}
    for c in mtimes:
        if c.startswith('.'):
            continue
        try:
            f = firma_arxius(os.path.join(arrel, c))
        except OSError:
            continue
        if len(f) >= 3:
            grups.setdefault(f, []).append(c)
    ig = llegeix('ignorats.json', {'artistes': [], 'discos': []})
    paperera = carpeta_paperera(arrel)
    canvi = 0
    for cs in grups.values():
        if len(cs) < 2:
            continue
        amb = [c for c in cs if c in de_fitxa]
        if len(amb) > 1:
            # totes tenen fitxa i és el mateix disc (la mateixa edició de Discogs/MusicBrainz, o el mateix grup i
            # títol): les fitxes s'ajunten en una (la que té la teva nota) i les altres carpetes són còpies
            # (29/12/2026, Buckcherry «Fifteen» 2005/2006)
            fs = [d for d in discs if d.get('carpeta') in amb]
            ed = [{(k, str(d[k])) for k in ('discogs_release', 'mb_release') if d.get(k)} for d in fs]
            nt = {(d.get('artista'), NT(d.get('titol', ''))) for d in fs}
            teus = [d for d in fs if d.get('classificacio') or d.get('notes')]
            if len(fs) == len(amb) and (all(ed) and set.intersection(*ed) or len(nt) == 1 and all(nt.pop())) and len(teus) <= 1:
                b = teus[0] if teus else max(fs, key=lambda d: (len(d.get('fonts') or []), not str(d.get('id', '')).startswith('nas')))
                for x in fs:
                    if x is not b:
                        passa_estrelles(x, b)
                        for s_ in suports(x):
                            afegeix_suport(b, s_)
                discs[:] = [d for d in discs if d is b or all(d is not x for x in fs)]
                de_fitxa -= set(amb) - {b['carpeta']}
                amb = [b['carpeta']]
                log(f'  NAS: {len(fs)} fitxes del mateix disc amb carpetes idèntiques: es queda la de «{b["carpeta"]}»')
        if len(amb) != 1:
            informe.append(f'Carpetes bessones sense tocar ({"cap té fitxa" if not amb else "totes tenen fitxa"}): '
                           + '; '.join(f'«{c}»' for c in sorted(cs)))
            continue
        queda = amb[0]
        for fora in cs:
            if fora == queda:
                continue
            desti = desti_paperera(paperera, fora, os.path.join(arrel, fora))
            try:
                os.makedirs(paperera, exist_ok=True)
                if os.path.exists(desti):
                    desti = f'{desti} ({int(time.time())})'
                os.rename(os.path.join(arrel, fora), desti)
            except OSError as e:
                log(f'  NAS: ara no puc moure la carpeta repetida «{fora}» ({e}); s\'hi tornarà a provar')
                continue
            try:
                with open(os.path.join(comu.DADES, f'duplicats_moguts_{AVUI}.txt'), 'a', encoding='utf-8') as r:
                    r.write(f'{datetime.datetime.now():%H:%M:%S}\tcarpeta bessona\t{fora}\t-> {os.path.relpath(desti, arrel)}'
                            f'\t(es queda «{queda}», la de la fitxa: els mateixos arxius)\n')
            except OSError:
                pass
            mtimes.pop(fora, None)
            ig['carpetes'] = [x for x in ig.get('carpetes', []) if x != fora]
            canvi += 1
            log(f'  NAS: «{fora}» té els mateixos arxius que «{queda}» (la de la fitxa): moguda a «Paperera duplicats {AVUI}»')
    if canvi:
        desa('ignorats.json', ig)
        log(f'  NAS: {canvi} carpetes bessones (còpies exactes) mogudes a «Paperera duplicats {AVUI}»')
    return canvi


RESTES = {'.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp', '.m3u', '.m3u8', '.pls', '.txt', '.nfo', '.log', '.cue',
          '.sfv', '.md5', '.url', '.ini', '.db', '.lnk', '.html', '.htm'}


def treu_carpetes_buides(discs, arrel, mtimes, informe):
    """29/12/2026 («BUFFALO SUMMER - SECOND SUN (2016)»: només Cover.jpg i Playlist.m3u, la resta d'una descàrrega;
    el vigilant la veia com a nova cada vegada i sortia a l'informe per sempre). Una carpeta sense fitxa que no té
    cap arxiu de música, només restes (imatges, llistes, textos) o res, i que fa una hora que no canvia, no és cap
    disc: va a «.Paperera duplicats <data>» (mai s'esborra directament). Si hi ha qualsevol altre tipus d'arxiu
    (vídeo, zip, un àudio d'un format que no coneixem), no es toca. Torna quantes n'ha mogut."""
    de_fitxa = {d.get('carpeta') for d in discs}
    ig = llegeix('ignorats.json', {'artistes': [], 'discos': []})
    paperera = carpeta_paperera(arrel)
    ara = time.time()
    canvi = 0
    for c in list(mtimes):
        if c.startswith('.') or c in de_fitxa or ara - mtimes[c] < 3600:
            continue
        ruta = os.path.join(arrel, c)
        try:
            exts, recent = set(), False
            for root, _, files in os.walk(ruta):
                recent = recent or ara - os.stat(root).st_mtime < 3600
                exts |= {os.path.splitext(f)[1].lower() for f in files}
        except OSError:
            continue
        if recent or exts - RESTES:
            continue
        desti = desti_paperera(paperera, c, os.path.join(arrel, c))
        try:
            os.makedirs(paperera, exist_ok=True)
            if os.path.exists(desti):
                desti = f'{desti} ({int(time.time())})'
            os.rename(ruta, desti)
        except OSError as e:
            log(f'  NAS: ara no puc moure la carpeta sense cançons «{c}» ({e}); s\'hi tornarà a provar')
            continue
        try:
            with open(os.path.join(comu.DADES, f'duplicats_moguts_{AVUI}.txt'), 'a', encoding='utf-8') as r:
                r.write(f'{datetime.datetime.now():%H:%M:%S}\tcarpeta sense cançons\t{c}\t-> {os.path.relpath(desti, arrel)}\n')
        except OSError:
            pass
        mtimes.pop(c, None)
        if c in ig.get('carpetes', []):
            ig['carpetes'] = [x for x in ig['carpetes'] if x != c]
            desa('ignorats.json', ig)
        canvi += 1
        log(f'  NAS: «{c}» no té cap cançó (només restes d\'una descàrrega): moguda a «Paperera duplicats {AVUI}»')
    return canvi


def treu_carpetes_repetides(discs, arrel, mtimes, informe):
    """Norma de l'Ignasi (05/11/2026): tot el que està repetit al NAS va a «.Paperera duplicats <data>». Un disc
    copiat de nou quan ja hi era («1992 - Endino's Earthworm» al costat de «Jack Endino - 1992 - Endino's
    Earthworm»): les fitxes ja s'han ajuntat i la carpeta nova havia quedat a ignorats.carpetes, sense formatar mai.
    Ara, si té els mateixos temes que la carpeta d'una fitxa, es queda la de més qualitat (FLAC, o arxius un 5 %
    més grossos per tema) i l'altra va a la paperera. No s'obre cap arxiu. Torna quants canvis ha fet."""
    ig = llegeix('ignorats.json', {'artistes': [], 'discos': []})
    ignorades = [c for c in ig.get('carpetes', []) if c in mtimes]
    # 29/12/2026 («Circus Diablo»: el mateix disc baixat de nou amb més qualitat, sense fitxa ni ignorada, s'hi quedava
    # per sempre): també les carpetes sense fitxa que fa 10 minuts que no canvien (la còpia ja ha acabat)
    de_fitxa = {d.get('carpeta') for d in discs}
    ara = time.time()
    sense_fitxa = {c for c in mtimes if c not in de_fitxa and c not in ignorades and not c.startswith('.')
                   and N(c) not in VARIOS and ara - mtimes[c] > 600}
    ignorades += sorted(sense_fitxa)
    artistes_r = llegeix('artistes.json', {}) if sense_fitxa else {}
    if not ignorades:
        return 0
    per_temes, claus_fitxa = {}, {}
    canvi = 0
    paperera = carpeta_paperera(arrel)
    for c in ignorades:
        try:
            temes_c = temes_de_noms(arxius_de(os.path.join(arrel, c)))
        except OSError:
            continue
        if len(temes_c) < 3:
            continue
        claus_c = {comu.TT(t) for t in comu.temes_nets([t[1] for t in temes_c])[0]} - {''}
        candidats = []
        for d in discs:
            cd = d.get('carpeta')
            if cd not in mtimes or cd == c:
                continue
            # per anar ràpid, primer els que comparteixen almenys 3 temes amb la fitxa
            k = id(d)
            if k not in claus_fitxa:
                claus_fitxa[k] = {comu.TT(t) for t in comu.temes_nets([t[1] for t in d.get('temes') or [] if len(t) > 1])[0]} - {''}
            if len(claus_c & claus_fitxa[k]) < 3:
                continue
            if cd not in per_temes:
                try:
                    per_temes[cd] = temes_de_noms(arxius_de(os.path.join(arrel, cd)))
                except OSError:
                    per_temes[cd] = []
            if len(per_temes[cd]) == len(temes_c) and temes_equivalents(per_temes[cd], temes_c):
                if c in sense_fitxa:
                    # una carpeta sense fitxa que ningú ha mirat encara: només si el seu nom porta el grup o el títol
                    # del disc, i no si una de les dues és «(Live)»/«(Demo)» i l'altra no (revisió externa 29/12/2026)
                    art_d = artistes_r.get(str(d.get('artista')), '')
                    nt_d, na_d = NT(d.get('titol') or ''), N(comu.nom_net(art_d, artista=True)[0])
                    marca = lambda ts: sum(1 for t in ts if re.search(r'[\(\[][^\)\]]*\b(?:live|demo|directe|directo|acoustic|remix)\b', str(t[1]), re.I))
                    if not ((len(nt_d) >= 3 and nt_d in NT(c)) or (len(na_d) >= 3 and na_d in N(c))) \
                            or (marca(temes_c) > len(temes_c) / 2) != (marca(per_temes[cd]) > len(temes_c) / 2):
                        continue
                candidats.append(d)
        if len(candidats) != 1:
            if candidats:
                informe.append(f'Carpeta repetida sense tocar: «{c}» (s\'assembla a {len(candidats)} carpetes)')
            continue
        d = candidats[0]
        cd = d['carpeta']
        q_c, q_d = qualitat_carpeta(os.path.join(arrel, c)), qualitat_carpeta(os.path.join(arrel, cd))
        nova_millor = q_c[0] > q_d[0] or (q_c[0] == q_d[0] and q_c[1] > 1.05 * q_d[1])
        fora, queda = (cd, c) if nova_millor else (c, cd)
        desti = desti_paperera(paperera, fora, os.path.join(arrel, fora))
        try:
            os.makedirs(paperera, exist_ok=True)
            if os.path.exists(desti):
                desti = f'{desti} ({int(time.time())})'
            os.rename(os.path.join(arrel, fora), desti)
        except OSError as e:
            log(f'  NAS: ara no puc moure la carpeta repetida «{fora}» ({e}); s\'hi tornarà a provar')
            continue
        try:
            with open(os.path.join(comu.DADES, f'duplicats_moguts_{AVUI}.txt'), 'a', encoding='utf-8') as r:
                r.write(f'{datetime.datetime.now():%H:%M:%S}\tcarpeta repetida\t{fora}\t-> {os.path.relpath(desti, arrel)}'
                        f'\t(es queda «{queda}», {"més qualitat" if nova_millor else "la de la fitxa"})\n')
        except OSError:
            pass
        mtimes.pop(fora, None)
        if nova_millor:
            d['carpeta'] = c
            for k in ('fmt_m', 'dup_m', 'dfm_m', 'nas_m', 'sup_m', 'br'):
                d.pop(k, None)
            # el bitrate era el dels arxius de l'altra carpeta: es torna a calcular (29/12/2026, Circus Diablo)
            bitrate_de_nou(d)
        ig['carpetes'] = [x for x in ig.get('carpetes', []) if x != c]
        canvi += 1
        log(f'  NAS: «{c}» i «{cd}» són el mateix disc: «{fora}» moguda a «Paperera duplicats {AVUI}» '
            f'(es queda «{queda}», {"més qualitat" if nova_millor else "la de la fitxa"})')
    if canvi:
        desa('ignorats.json', ig)
    return canvi


def nomes_apple(d):
    """La fitxa no és cap edició de Discogs ni de MusicBrainz (sense fonts o només Apple Music)."""
    f = d.get('fonts') or {}
    return not any(k in f for k in ('Discogs', 'MusicBrainz'))


def marca_rellegeix(b):
    """Després d'ajuntar carpetes, els temes de la fitxa es tornen a llegir dels arxius a la lectura del NAS (camp
    `rellegeix`), si els va posar el programa i no els has canviat a mà (09/12/2026: abans es quedava la llista vella)."""
    if 'temes' in (b.get('auto') or []) and b.get('nas_t') in (None, firma_temes(b.get('temes') or [])):
        b['rellegeix'] = True


def afegeix_temes_nous(b, ruta):
    """La fitxa vella té la llista de temes escrita a mà o de l'Access (no es torna a llegir dels arxius): s'hi afegeixen
    només els temes de la carpeta nova que no hi són, amb el seu número; els que hi ha (títols, compositors, ★) no es
    toquen (29/12/2026, Be Your Own PET 14 → 15, American Heartbreak 12 → 16)."""
    try:
        nous = temes_de_noms(arxius_de(ruta))
    except OSError:
        return
    nets = comu.temes_nets([t[1] for t in nous])[0]
    if len(nets) != len(nous):
        return
    meus = [t[1] for t in b['temes'] if len(t) > 1]
    ap = dict(comu.aparella_temes(nets, meus))
    # «Le Roi» (fitxa) = «Roi» (carpeta nova): l'article del principi no compta
    _a = lambda t: NT(re.sub(r"^\s*(?:the|an?|le|la|les|l'|el|els|los|las|lo|il|der|die|das)\s+", '', t or '', flags=re.I) or t)
    for i in range(len(nets)):
        if i not in ap:
            for j in range(len(meus)):
                if j not in ap.values() and _a(nets[i]) and _a(nets[i]) == _a(meus[j]):
                    ap[i] = j
                    break
    afegir = [[nous[i][0], majuscules(nets[i]), '', nous[i][3] if len(nous[i]) > 3 else '', 0, 0, 0] for i in range(len(nous))
              if i not in ap and not tema_de_farciment(nets[i])]
    # «vull que tot el disc sigui el que hi ha a cada carpeta» (Ignasi, 29/12/2026): els temes de la fitxa que no són
    # a la carpeta nova (pocs: 1, o com a molt el 20 %) surten de la llista; es guarden sencers (★, compositor) a
    # `temes_vella` per si tornen (Redhead «Ursula Major, Ursula Minor», Kerosene Hat «Take Me Back To You»)
    usats = set(ap.values())
    fora = [j for j in range(len(meus)) if j not in usats and not tema_de_farciment(meus[j])]
    if fora and len(fora) <= max(1, len(meus) // 5) and len(meus) == len(b['temes']):
        trets = [b['temes'][j] for j in fora]
        b['temes_vella'] = (b.get('temes_vella') or []) + trets
        b['temes'] = [t for j, t in enumerate(b['temes']) if j not in fora]
        # l'estrella d'un tema tret es queda al mateix número de pista (Ignasi, 29/12/2026: «mantén l'estrella al
        # número de pista que li correspongui»; Redhead, pista 14)
        for tv in trets:
            if len(tv) > 6 and tv[6]:
                for t in b['temes'] + afegir:
                    if str(t[0]).lstrip('0') == str(tv[0]).lstrip('0') and str(t[3] if len(t) > 3 else '') == str(tv[3] if len(tv) > 3 else ''):
                        while len(t) < 7:
                            t.append(0)
                        t[6] = 1
                        break
    elif not afegir:
        return
    b['temes'] = b['temes'] + afegir
    try:
        b['temes'].sort(key=lambda t: (str(t[3]) if len(t) > 3 else '', int(t[0]) if str(t[0]).isdigit() else 10 ** 4))
    except (TypeError, ValueError):
        pass


def originals_de_fitxa(b):
    """Els temes del disc ORIGINAL d'una fitxa (versió principal de Discogs o, si no, la primera edició oficial de
    MusicBrainz), per saber si un tema que només és en una de dues carpetes és del disc o un extra d'una reedició.
    Torna una llista de títols o None si no es pot saber (sense fonts o la font no respon)."""
    f = b.get('fonts') or {}
    try:
        m = re.search(r'/release/(\d+)', str(f.get('Discogs') or ''))
        rel = DG.release(m.group(1)) if m else None
        t = temes_originals(rel) if rel else None
        if t:
            return [x for x in t if not tema_de_farciment(x)]
    except Exception:
        pass
    try:
        m = re.search(r'release-group/([0-9a-f-]{36})', str(f.get('MusicBrainz') or ''))
        eds = fonts.mb_edicions_temes(m.group(1)) if m else None
        if eds:
            return [x for x in eds[0] if NT(x) and not tema_de_farciment(x)] or None
    except Exception:
        pass
    return None


def falten_en_altra_carpeta(discs, mtimes):
    """29/12/2026 (Gun «Taking On The World»: la carpeta «Deluxe Edition» només porta el CD de bonus i la fitxa deia
    que hi faltaven els 10 temes del disc, que són a la carpeta del costat): un tema no «falta» si és a la carpeta
    d'una altra fitxa del mateix grup amb el mateix títol (o un títol que conté l'altre). Aquests temes passen de
    `falten` a `falten_altra` {c: carpeta, t: [títols]} (informació). Cada carpeta continua sent un disc: no es mou res."""
    per_art = {}
    for d in discs:
        if d.get('carpeta') in mtimes and d.get('titol') and d.get('artista'):
            per_art.setdefault(str(d['artista']), []).append(d)
    canvi = 0
    for d in discs:
        clau = 'falten' if d.get('falten') else 'falten_dub'       # també els no confirmats (MusicBrainz no responia)
        if not d.get(clau):
            if d.get('falten_altra') and d.get('falt_c') != d.get('carpeta'):
                d.pop('falten_altra', None)
                canvi += 1
            continue
        nt = NT(d.get('titol') or '')
        for x in per_art.get(str(d.get('artista')), []):
            ntx = NT(x.get('titol') or '')
            mateixa_ed = bool(d.get('discogs_release')) and d.get('discogs_release') == x.get('discogs_release')   # dos discos d'una edició, una carpeta cadascun (Vintage Trouble «EP II»)
            if x is d or not mateixa_ed and (len(nt) < 3 or len(ntx) < 3 or not (nt in ntx or ntx in nt)):
                continue
            tx = [t[1] for t in x.get('temes') or [] if len(t) > 1 and NT(t[1])]
            hi_son = [u for u in d[clau] if any(comu.tema_igual(u, t) for t in tx)]
            if len(hi_son) >= 2 or (hi_son and len(hi_son) == len(d[clau])):
                d[clau] = [u for u in d[clau] if u not in hi_son]
                d['falten_altra'] = {'c': x['carpeta'], 't': hi_son}
                if not d[clau]:
                    d.pop(clau, None)
                    if clau == 'falten':
                        d.pop('falt_f2', None)
                canvi += 1
                break
    return canvi


def substitueix_incomplets(discs, arrel, mtimes, informe):
    """Norma de l'Ignasi (28/12/2026): «descarregaré de nou els discos que falten per completar; quan els passi a la
    carpeta de música hi haurà discos duplicats: en completar els nous, els antics s'han d'esborrar». Família de
    casos, per a tots els discos. La carpeta vella és la d'una fitxa ja trobada (Discogs o MusicBrainz) amb temes que
    hi falten. Una carpeta nova (sense fitxa, ignorada o amb una fitxa que no té nota ni notes teves) la substitueix si:
    - té TOTS els temes de la vella (aparellats un a un, 3 o més) i més temes que la vella;
    - és el mateix disc: porta almenys la meitat dels temes que faltaven (`falten`), o la seva fitxa és la mateixa
      edició de Discogs o MusicBrainz;
    - hi ha lligam pel nom: el mateix artista i títol a les fitxes, el títol del disc o el grup al nom de la carpeta, o
      la seva fitxa és del mateix grup.
    29/12/2026 (Last Splash, Kerosene Hat): els silencis («[silence]») no compten; l'article del principi tampoc
    («Le Roi» = «Roi»); i si a la nova li falta 1 tema de la vella (o com a molt el 20 %), aquest arxiu passa a la
    carpeta nova abans de moure la vella (no es perd res). Si en falten més, va a l'informe amb els temes.
    Llavors la carpeta vella va a «.Paperera duplicats <data>» (mai s'esborra directament ni s'obre cap arxiu) i es
    queda una sola fitxa, la vella (amb la teva nota, notes, estrelles, CD i vinil), que passa a apuntar a la carpeta
    nova: els temes, el bitrate, el suport digital, l'edició i les cançons que falten es tornen a calcular amb els arxius
    nous. Si la vella té algun tema que la nova no té, o hi ha més d'una carpeta candidata, no es toca res i va a
    l'informe. Només amb el NAS connectat (formata_tots). Torna quants canvis ha fet."""
    ig = llegeix('ignorats.json', {'artistes': [], 'discos': []})
    ignorades = set(ig.get('carpetes', []))
    artistes = llegeix('artistes.json', {})
    per_carpeta = {}
    for d in discs:
        if d.get('carpeta') in mtimes:
            per_carpeta.setdefault(d['carpeta'], d)
    velles = [d for d in discs if d.get('carpeta') in mtimes and identificat(d) and d.get('titol')
              and N(d['carpeta']) not in VARIOS and not str(d['carpeta']).startswith('.')]
    if not velles:
        return 0
    temes, arxius_t = {}, {}

    def temes_de(c):
        """Els temes nets de la carpeta, sense els silencis («[silence]»: un CD amb pistes de silenci abans de la
        pista amagada, 29/12/2026). A `arxius_t[c]`, cada tema amb el seu arxiu (si es poden aparellar)."""
        if c not in temes:
            try:
                arx = arxius_de(os.path.join(arrel, c))
                # un arxiu sense títol («10 - -.mp3») no compta i no es mou (Arctic Monkeys, 29/12/2026)
                tits = [(temes_de_noms([x])[0][1] or '', x) for x in arx]
                tits = [(t, x) for t, x in tits if re.sub(r'[\W_]', '', t)
                        and not re.search(r'(?:^|\s)[-–—_]+\s*$', os.path.splitext(x[1])[0])]
                nets = comu.temes_nets([t for t, _ in tits])[0]
                if len(nets) == len(tits):
                    parells = [(n, x) for n, (_, x) in zip(nets, tits) if not tema_de_farciment(n)]
                    temes[c] = [n for n, _ in parells]
                    arxius_t[c] = [x for _, x in parells]
                else:
                    temes[c] = [t for t in comu.temes_nets([t[1] for t in temes_de_noms(arx)])[0] if not tema_de_farciment(t)]
                    arxius_t[c] = None
            except OSError:
                temes[c] = []
                arxius_t[c] = None
        return temes[c]

    # «Le Roi» (carpeta vella) = «Roi» (Discogs i la nova): l'article del principi no compta per aparellar
    _art = re.compile(r"^\s*(?:the|an?|le|la|les|l'|el|els|los|las|lo|il|der|die|das)\s+", re.I)
    sense_article = lambda ts: [_art.sub('', t) or t for t in ts]

    def edicio(d):
        f = d.get('fonts') or {}
        return {(k, str(f[k])) for k in ('Discogs', 'MusicBrainz') if f.get(k)} | \
            ({('master', str(d['discogs_master']))} if d.get('discogs_master') else set())
    # carpetes que poden ser la descàrrega nova: totes menys les de fitxes amb nota o notes teves
    noves = [c for c in mtimes if not c.startswith('.') and N(c) not in VARIOS
             and not ((per_carpeta.get(c) or {}).get('classificacio') or (per_carpeta.get(c) or {}).get('notes'))]
    noms_c = {c: (NT(c), N(c)) for c in noves}
    ed_c = {c: edicio(per_carpeta[c]) for c in noves if c in per_carpeta}
    per_ed = {}
    for c, e in ed_c.items():
        for k in e:
            per_ed.setdefault(k, []).append(c)
    parelles = []
    dits = set()        # cada parella de carpetes surt un sol cop a l'informe (Chesterfield Kings, en els dos sentits)

    def avisa(cb, c, text):
        if frozenset((cb, c)) not in dits:
            dits.add(frozenset((cb, c)))
            informe.append(text)
    avisats = {}
    _orig = {}

    def menys_temes(b, c, tb, tx, millor, calla=False):
        """NORMA (Ignasi, 29/12/2026 09:26): «si el nou té menys temes que el que teníem, s'ha d'avisar i detectar el
        perquè abans de descartar-lo»; «mai combinarem els temes antics amb els del nou». Una altra carpeta del mateix
        disc a la qual falten temes de la vella: no es mou res; la fitxa ho avisa amb el motiu (camp `nova_dif`):
        temes extra d'una reedició que no són del disc original, la nova és incompleta, o no s'ha pogut comprovar."""
        if id(b) not in _orig:
            _orig[id(b)] = originals_de_fitxa(b)
        orig = _orig[id(b)]
        sols_v = [tb[i] for i in range(len(tb)) if i not in millor]
        sols_n = [tx[j] for j in range(len(tx)) if j not in set(millor.values())]
        es_orig = lambda t: any(comu.tema_igual(t, o) for o in orig or [])
        parts = []
        if orig:
            ext = [t for t in sols_v if not es_orig(t)]
            falt = [t for t in sols_v if es_orig(t)]
            if ext:
                parts.append(f'aquesta carpeta té {len(ext)} ' + ('tema extra que no és' if len(ext) == 1 else 'temes extra que no són')
                             + ' del disc original (' + ', '.join(ext[:6]) + ')')
            if falt:
                parts.append("a l'altra hi " + ('falta' if len(falt) == 1 else 'falten') + ' del disc original: ' + ', '.join(falt[:6]))
            fb = [o for o in orig if not any(comu.tema_igual(o, t) for t in tb)]
            fn = [o for o in orig if not any(comu.tema_igual(o, t) for t in tx)]
            if not fn:
                parts.append("l'altra porta el disc original sencer")
            if fb:
                parts.append('a aquesta hi ' + ('falta' if len(fb) == 1 else 'falten') + ' del disc original: ' + ', '.join(fb[:6]))
        else:
            parts.append("no s'ha pogut comprovar amb les fonts quins temes són del disc original")
            if sols_v:
                parts.append("a l'altra no hi ha: " + ', '.join(sols_v[:6]))
        if sols_n and not orig:
            parts.append("l'altra porta: " + ', '.join(sols_n[:6]))
        text = '; '.join(parts)
        if calla and orig and not any(es_orig(t) for t in sols_v):
            return orig, sols_v         # només extres de reedició: se substituirà
        avisats[id(b)] = {'c': c, 'nv': len(tb), 'nn': len(tx), 'motiu': text}
        avisa(b['carpeta'], c, f'Dues carpetes del mateix disc, no es toca res: «{b["carpeta"]}» ({len(tb)} temes) i «{c}» ({len(tx)} temes): {text}')
        return orig, sols_v
    for b in velles:
        cb = b['carpeta']
        falten = b.get('falten') or []
        art_b = artistes.get(str(b.get('artista')), '')
        nt_b, na_b = NT(b['titol']), N(comu.nom_net(art_b, artista=True)[0]) if art_b else ''
        ed_b = edicio(b)
        tb = None
        # sense cançons que falten, només una fitxa nova de la mateixa edició
        cands = noves if falten else sorted({c for k in ed_b for c in per_ed.get(k, [])})
        # 29/12/2026 (Bowie «The Man Who Sold The World»: dues fitxes d'edicions diferents de Discogs, la vella sense
        # «falten»): només per AVISAR (mai per moure res), també les carpetes del mateix grup i títol
        nomes_avis = set()
        if not falten:
            ja = set(cands)
            for c in noves:
                if c in ja or c == cb:
                    continue
                x = per_carpeta.get(c)
                if (x is not None and str(x.get('artista')) == str(b.get('artista')) and NT(x.get('titol')) == nt_b) or \
                        (x is None and len(nt_b) >= 3 and len(na_b) >= 3 and nt_b in noms_c[c][0] and na_b in noms_c[c][1]):
                    nomes_avis.add(c)
            cands = list(cands) + sorted(nomes_avis)
        for c in cands:
            if c == cb:
                continue
            x = per_carpeta.get(c)
            if x is b:
                continue
            if c in nomes_avis:
                if tb is None:
                    tb = temes_de(cb)
                tx = temes_de(c)
                if len(tb) < 3 or len(tx) < 3:
                    continue
                ap_ = comu.aparella_temes(sense_article(tb), sense_article(tx))
                # la vella té temes que l'altra no té, i s'assemblen prou per ser el mateix disc
                if len(ap_) < len(tb) and len(ap_) >= max(3, (min(len(tb), len(tx)) + 1) // 2) \
                        and (len(tx) < len(tb) or len(ap_) < len(tx)):
                    menys_temes(b, c, tb, tx, ap_)
                continue
            mateix_grup = x is not None and str(x.get('artista')) == str(b.get('artista'))
            mateix_titol = mateix_grup and NT(x.get('titol')) == nt_b
            lligam = mateix_titol or mateix_grup or (len(nt_b) >= 3 and nt_b in noms_c[c][0]) \
                or (len(na_b) >= 3 and na_b in noms_c[c][1])
            if not lligam:
                continue
            if tb is None:
                tb = temes_de(cb)
            if len(tb) < 3:
                break
            tx = temes_de(c)
            if len(tx) < 3:
                continue
            if len(tx) + max(1, len(tb) // 5) <= len(tb):
                # la nova té força menys temes: mai se substitueix sola; si és el mateix disc, s'avisa amb el motiu
                mateix_disc = mateix_titol or (len(nt_b) >= 3 and nt_b in noms_c[c][0])
                if mateix_disc and not (x is not None and (x.get('classificacio') or x.get('notes'))):
                    ap_ = comu.aparella_temes(sense_article(tb), sense_article(tx))
                    if len(ap_) >= max(3, (len(tx) + 1) // 2):
                        menys_temes(b, c, tb, tx, ap_)
                continue
            mateixa_ed = bool(ed_b & ed_c.get(c, set()))
            porta_falten = falten and sum(1 for f in falten if any(comu.tema_igual(t, f) for t in tx)) * 2 >= len(falten)
            # o la fitxa nova ja és el mateix disc a Discogs/MusicBrainz (mateix grup i títol): «Kerosene Hat», els
            # «falten» de la vella eren silencis (29/12/2026)
            if not (porta_falten or mateixa_ed or (mateix_titol and (falten or identificat(x)))):
                continue
            ap = comu.aparella_temes(tb, tx)
            ap2 = comu.aparella_temes(sense_article(tb), sense_article(tx))
            millor = ap2 if len(ap2) >= len(ap) else ap
            # la nova ha de portar algun tema que la vella no té
            if len(tx) - len(millor) < 1:
                continue
            sols = [i for i in range(len(tb)) if i not in millor]
            if sols:
                # temes de la vella que no són a la nova: si són pocs (1, o com a molt el 20 %), els seus arxius passen
                # a la carpeta nova (no es perd res); si són més, és un altre disc i no es toca (29/12/2026, Cracker
                # «Kerosene Hat»: «Take Me Back To You» només a la vella)
                # 29/12/2026 (Chesterfield Kings, dues fitxes de la mateixa edició de Discogs): la nova és la mateixa
                # edició, ja comprovada sencera (cap cançó hi falta), i porta totes les que faltaven a la vella: els
                # temes de la vella que no s'aparellen són els mateixos escrits diferent («Little White Lies» / «I
                # Told Those Little White Lies», dos temes en un arxiu); la vella va sencera a la paperera
                # (la revisió de «falten» de la nova val amb qualsevol versió: les versions noves només treuen avisos)
                completa = (mateixa_ed and mateix_grup and falten and not x.get('falten') and not x.get('falten_dub')
                            and x.get('falt_c', c) == c and x.get('falt_rev') and len(millor) * 2 >= len(tb)
                            and all(any(comu.tema_igual(t, f) for t in tx) for f in falten))
                if completa:
                    parelles.append((b, c, [arxius_t[cb][i] for i in sols] if arxius_t.get(cb) else []))
                    continue
                if len(sols) > max(1, len(tb) // 5) or arxius_t.get(cb) is None:
                    if len(sols) * 2 < len(tb):     # un altre disc del grup amb el mateix nom no fa soroll a l'informe
                        menys_temes(b, c, tb, tx, millor)
                    continue
                # NORMA (Ignasi, 29/12/2026 09:26): la vella té algun tema que la nova no té. Abans de descartar la
                # vella s'ha de saber per què: només se substitueix si aquests temes NO són del disc original (extres
                # d'una reedició; «Take Me Back To You», Kerosene Hat). Si són del disc original (la nova és
                # incompleta; «Ursula Major», Redhead) o no es pot comprovar, no es toca res i la fitxa ho avisa
                orig, sols_v = menys_temes(b, c, tb, tx, millor, calla=True)
                if not orig or any(comu.tema_igual(t, o) for t in sols_v for o in orig):
                    continue
            parelles.append((b, c, [arxius_t[cb][i] for i in sols]))
    # l'avís de «dues carpetes del mateix disc» a la fitxa: el d'ara, o cap si ja no passa
    n_avis = 0      # els avisos també són canvis: formata_tots() només desa si n'hi ha
    for d in discs:
        nou = avisats.get(id(d))
        if nou:
            if d.get('nova_dif') != nou:
                d['nova_dif'] = nou
                n_avis += 1
        elif d.get('nova_dif'):
            d.pop('nova_dif', None)
            n_avis += 1
    if not parelles:
        return n_avis
    per_vella, per_nova = {}, {}
    for b, c, _ in parelles:
        per_vella.setdefault(id(b), []).append(c)
        per_nova.setdefault(c, []).append(b)
    paperera = carpeta_paperera(arrel)
    canvi = 0
    fora = set()
    for b, c, sols in parelles:
        cb = b['carpeta']
        if len(per_vella[id(b)]) > 1 or len(per_nova[c]) > 1:
            informe.append(f'Disc incomplet sense substituir: «{cb}» (hi ha més d\'una carpeta nova candidata: ' +
                           ', '.join(f'«{y}»' for y in per_vella[id(b)]) + ')' if len(per_vella[id(b)]) > 1 else
                           f'Disc incomplet sense substituir: «{c}» s\'assembla a més d\'un disc vell')
            continue
        if c not in mtimes or cb not in mtimes:
            continue
        ruta_b, ruta_c = os.path.join(arrel, cb), os.path.join(arrel, c)
        # NORMA (Ignasi, 29/12/2026): «no vull barrejar cançons de descàrregues noves i velles; vull que tot el disc
        # sigui el que hi ha a cada carpeta». Cap arxiu de la carpeta vella passa a la nova: si la vella tenia algun
        # tema que la nova no té, es queda a la paperera amb la vella i l'informe ho diu
        if sols:
            informe.append(f'Disc incomplet substituït: «{cb}» -> «{c}»; a la nova no hi ha ' +
                           ', '.join(f'«{f}»' for _, f in sols) + f' (és a la carpeta vella, a «Paperera duplicats {AVUI}»)')
        sols = []
        desti = desti_paperera(paperera, cb, os.path.join(arrel, cb))
        try:
            os.makedirs(paperera, exist_ok=True)
            if os.path.exists(desti):
                desti = f'{desti} ({int(time.time())})'
            os.rename(os.path.join(arrel, cb), desti)
        except OSError as e:
            log(f'  NAS: ara no puc moure la carpeta incompleta «{cb}» ({e}); s\'hi tornarà a provar')
            continue
        n_b, n_c = len(temes_de(cb)), len(temes_de(c))
        try:
            with open(os.path.join(comu.DADES, f'duplicats_moguts_{AVUI}.txt'), 'a', encoding='utf-8') as r:
                r.write(f'{datetime.datetime.now():%H:%M:%S}\tdisc incomplet substituït\t{cb}\t-> {os.path.relpath(desti, arrel)}'
                        f'\t(es queda «{c}»: {n_c} temes, la vella en tenia {n_b})\n')
        except OSError:
            pass
        mtimes.pop(cb, None)
        x = per_carpeta.get(c)
        if x is not None and x is not b:
            passa_estrelles(x, b)
            for k in ('classificacio', 'notes'):
                if x.get(k) and not b.get(k):
                    b[k] = x[k]
            for s in suports(x):
                afegeix_suport(b, s)
            fora.add(id(x))
        b['carpeta'] = c
        marca_rellegeix(b)
        auto = b.get('auto') or []
        if not b.get('rellegeix') and b.get('temes'):
            afegeix_temes_nous(b, ruta_c)
        # el bitrate era el dels arxius vells: es torna a calcular amb els nous (el d'abans queda a `bitrate_abans`)
        bitrate_de_nou(b)
        for k in ('fmt_m', 'nas_m', 'nas_t', 'falten', 'falt_rev', 'extres_ed', 'dup_m', 'dfm_m', 'sup_m',
                  'ver_rev', 'ver_m', 'tcor_rev', 'nova_dif', 'falten_altra'):
            b.pop(k, None)
        b['reintenta'] = True
        b['completa_ara'] = True        # el botó «Busca discos nous al NAS» i el vigilant la completen de seguida
        if c in ignorades:
            ig['carpetes'] = [y for y in ig.get('carpetes', []) if y != c]
            ignorades.discard(c)
            desa('ignorats.json', ig)
        canvi += 1
        log(f'  NAS: «{c}» ({n_c} temes) és el disc complet de «{cb}» ({n_b} temes)' +
            (f'; {len(sols)} tema(es) que només eren a la vella passats a la nova' if sols else '') + ': la vella moguda a '
            f'«Paperera duplicats {AVUI}» i la fitxa passa a la carpeta nova')
    if fora:
        discs[:] = [d for d in discs if id(d) not in fora]
    return canvi + n_avis


def ajunta_carpetes_partides(discs, arrel, mtimes, informe):
    """Un disc que ha arribat al NAS en dues carpetes (08/12/2026, Ignasi: la còpia des de Baixades es va tallar i
    després va passar la resta: «Mojo Monkeys - 1999 - Hang» amb les pistes 2-5, 10 i 11 i «Hang (1999)» amb la 1 i
    de la 6 a la 9). Família de casos, per a tots els discos. La carpeta bona és la d'una fitxa ja trobada (fonts)
    i, entre dues del mateix artista i títol, la que ja té el nom «Artista - Any - Títol» o més temes. Una carpeta
    nova (pendent, sense fonts, ignorada o amb el mateix artista i títol que la bona) hi va si el seu nom porta el
    títol o l'artista del disc, o la seva fitxa té el mateix artista, i:
    - només porta temes que falten a la bona (els de la llista `falten` de Discogs, o, amb el mateix títol, cap tema
      en comú i cap número de pista repetit): els arxius passen a la carpeta bona (es formataran després) i la
      carpeta nova, ja sense música, va a «.Paperera duplicats <data>»;
    - tots els seus temes (3 o més, o tots si és el mateix títol) ja són a la bona (una còpia més petita del mateix
      disc, «Stagger Lee» amb 4 dels 11 temes de Marc Broussard): la carpeta nova va a la paperera.
    Si encaixa amb més d'una carpeta bona, o comparteixen només una part dels temes, no es toca res i va a l'informe.
    La fitxa de la carpeta nova s'ajunta amb la bona (només si no té nota ni notes teves). Mai s'obre cap arxiu.
    Només amb el NAS connectat (formata_tots). Torna quants canvis ha fet."""
    ig = llegeix('ignorats.json', {'artistes': [], 'discos': []})
    ignorades = set(ig.get('carpetes', []))
    artistes = llegeix('artistes.json', {})
    per_carpeta = {}
    for d in discs:
        if d.get('carpeta') in mtimes:
            per_carpeta.setdefault(d['carpeta'], d)
    bones = [d for d in discs if d.get('carpeta') in mtimes and (d.get('fonts') or {}) and d.get('titol')
             and N(d['carpeta']) not in VARIOS and not str(d['carpeta']).startswith('.')]
    titol_art = {}
    for d in bones:
        titol_art.setdefault((str(d.get('artista')), NT(d['titol'])), []).append(d)
    # carpetes que poden ser un tros o una còpia: ignorades, de fitxes sense fonts o pendents, o del mateix disc que
    # una altra fitxa
    noves = {c for c in mtimes if c not in per_carpeta}          # ignorades i carpetes sense fitxa
    noves |= {d['carpeta'] for d in discs if d.get('carpeta') in mtimes and (not d.get('fonts') or d.get('estat') == 'pendent')}
    # i les identificades només per Apple Music (no són cap edició de Discogs ni MusicBrainz): poden ser uns quants
    # temes d'un disc que ja tens («Stagger Lee»: 4 temes de Marc Broussard «S.O.S. V», 08/12/2026)
    noves |= {d['carpeta'] for d in discs if d.get('carpeta') in mtimes and nomes_apple(d)}
    for g in titol_art.values():
        if len(g) > 1:
            noves |= {d['carpeta'] for d in g}
    noves = {c for c in noves if not c.startswith('.') and N(c) not in VARIOS}
    temes = {}

    def temes_de(c):
        if c not in temes:
            try:
                temes[c] = temes_de_noms(arxius_de(os.path.join(arrel, c)))
            except OSError:
                temes[c] = []
        return temes[c]
    canvi = 0
    paperera = carpeta_paperera(arrel)

    def registre(txt):
        try:
            with open(os.path.join(comu.DADES, f'duplicats_moguts_{AVUI}.txt'), 'a', encoding='utf-8') as r:
                r.write(f'{datetime.datetime.now():%H:%M:%S}\t{txt}\n')
        except OSError:
            pass

    def a_paperera(c):
        desti = desti_paperera(paperera, c, os.path.join(arrel, c))
        os.makedirs(paperera, exist_ok=True)
        if os.path.exists(desti):
            desti = f'{desti} ({int(time.time())})'
        os.rename(os.path.join(arrel, c), desti)
        mtimes.pop(c, None)
        return desti
    nums = lambda ts: {(t[3], t[0]) for t in ts if t[0]}
    fetes = set()
    claus_b = {}
    for c in sorted(noves):
        if c in fetes or c not in mtimes:
            continue
        x = per_carpeta.get(c)
        if x is not None and (x.get('classificacio') or x.get('notes')):
            continue
        tx = temes_de(c)
        nets_x = comu.temes_nets([t[1] for t in tx])[0]
        if not nets_x:
            continue
        nc, ntc = N(c), NT(c)
        nt_x = NT(x.get('titol')) if x is not None else None
        trobades = []
        for b in bones:
            cb = b['carpeta']
            if cb == c or cb in fetes or b is x:
                continue
            # les claus de cada fitxa bona es calculen un sol cop (abans, a cada carpeta × fitxa: 25 s de guardià;
            # revisió de rendiment del 29/12/2026)
            kb = claus_b.get(id(b))
            if kb is None:
                art_ = artistes.get(str(b.get('artista')), '')
                kb = claus_b[id(b)] = (art_, NT(b['titol']), N(comu.nom_net(art_, artista=True)[0]) if len(N(art_)) >= 3 else '')
            art_b, nt_b, na_b = kb
            mateix_titol = x is not None and str(x.get('artista')) == str(b.get('artista')) and nt_x == nt_b
            lligam = mateix_titol or (len(nt_b) >= 3 and nt_b in ntc) \
                or (bool(na_b) and na_b in nc) \
                or (x is not None and str(x.get('artista')) == str(b.get('artista')))
            if not lligam:
                continue
            if mateix_titol and len(temes_de(cb)) < len(tx) and CARPETA.match(c) and not CARPETA.match(cb):
                continue        # la bona és l'altra: ja es mirarà des d'allà
            tb = temes_de(cb)
            if not tb:
                continue
            nets_b = comu.temes_nets([t[1] for t in tb])[0]
            # el nom del grup davant del tema, també si la carpeta només en té un («11 - Ed Kowalczyk - Cornerstone»)
            arts_b = [a for a in {art_b, comu.nom_net(art_b, artista=True, the_davant=True)[0]} if N(a)]
            # i el grup amb els músics separats per «;» («Marc Broussard; …; Terry Scott - Hallelujah…»), tema per tema
            sense_grup = lambda t: next((re.sub(r'^\s*' + re.escape(a) + r'(?:\s*;[^-–—]*)?\s*[-–—]\s*', '', t, flags=re.I)
                                         for a in arts_b if re.match(r'^\s*' + re.escape(a) + r'(?:\s*;[^-–—]*)?\s*[-–—]\s*\S', t, re.I)), t)
            nets_x = [sense_grup(t) for t in nets_x]
            nets_b = [sense_grup(t) for t in nets_b]
            comuns = comu.temes_coincidents(nets_x, nets_b)
            falten = b.get('falten') or []
            # còpia més petita: només si és el mateix disc pel nom (mateix artista i títol a les fitxes o el títol a
            # la carpeta); uns altres discos del grup amb els mateixos temes («Junkyard - Unreleased Album», maquetes)
            # poden ser unes altres gravacions i no es toquen
            titol_c = len(NT(b['titol'])) >= 3 and NT(b['titol']) in NT(c)
            # o bé, si la fitxa nova no és cap edició coneguda (sense fonts o només Apple Music) i és del mateix grup,
            # 3 temes o més i tots a la bona («Stagger Lee» dins «S.O.S. V»)
            sense_edicio = x is not None and nomes_apple(x) and str(x.get('artista')) == str(b.get('artista'))
            if comuns == len(nets_x) and len(tb) > len(tx) and (mateix_titol or ((titol_c or sense_edicio) and len(nets_x) >= 3)):
                trobades.append(('copia', b, comuns))
            elif comuns == 0 and len(tx) < len(tb) and not (nums(tx) & nums(tb)) and (
                    (falten and all(any(comu.tema_igual(t, f) for f in falten) for t in nets_x))
                    or (mateix_titol and not falten and len(nums(tx)) == len(tx))):
                trobades.append(('falten', b, 0))
            elif x is None and comuns == 0 and len(tx) > len(tb) and not (nums(tx) & nums(tb)) and falten \
                    and (all(any(comu.tema_igual(t, f) for f in falten) for t in nets_x)
                         or all(any(comu.tema_igual(t, f) for f in falten) for t in nets_b)):
                # (la llista `falten` pot ser de quan la fitxa apuntava a la carpeta gran: llavors hi ha els temes
                # de la petita)
                # al revés: la fitxa apunta a la carpeta petita i la gran no té fitxa («[2020] Painted Shield» amb
                # les pistes 4 i 8, i «Painted Shield - 2020 - Painted Shield» amb la resta)
                trobades.append(('revers', b, 0))
            elif comuns and mateix_titol:
                trobades.append(('part', b, comuns))
        if not trobades:
            continue
        if len(trobades) > 1 or trobades[0][0] == 'part':
            informe.append(f'Carpeta d\'un disc que ja tens sense ajuntar: «{c}» (' +
                           ', '.join(f'«{b["carpeta"]}»' for _, b, _ in trobades) + ')')
            continue
        tipus, b, _ = trobades[0]
        cb = b['carpeta']
        try:
            if tipus == 'revers':
                ruta_x, ruta_b = os.path.join(arrel, c), os.path.join(arrel, cb)
                arx = arxius_de(ruta_b)
                if any(os.path.exists(os.path.join(ruta_x, f)) for _, f in arx):
                    informe.append(f'Carpeta amb temes que falten sense ajuntar: «{cb}» -> «{c}» (hi ha arxius amb el mateix nom)')
                    continue
                for sub, f in arx:
                    os.rename(os.path.join(ruta_b, sub, f), os.path.join(ruta_x, f))
                    registre(f'tema que faltava\t{cb}\\{f}\t-> {c}')
                desti = a_paperera(cb)
                registre(f'carpeta buidada\t{cb}\t-> {os.path.relpath(desti, arrel)}')
                b['carpeta'] = c
                marca_rellegeix(b)
                for k in ('fmt_m', 'nas_m', 'nas_t', 'falten', 'falt_rev', 'dup_m', 'dfm_m'):
                    b.pop(k, None)
                b['reintenta'] = True
                fetes.add(cb)
                log(f'  NAS: «{cb}» portava {len(arx)} temes que faltaven a «{c}»: passats a «{c}», que ara és la '
                    f'carpeta de la fitxa, i la buida moguda a «Paperera duplicats {AVUI}»')
                x = None
            elif tipus == 'copia':
                desti = a_paperera(c)
                registre(f'carpeta repetida (part)\t{c}\t-> {os.path.relpath(desti, arrel)}\t(tots els temes ja són a «{cb}»)')
                log(f'  NAS: tots els temes de «{c}» ja són a «{cb}»: «{c}» moguda a «Paperera duplicats {AVUI}»')
            else:
                ruta_x, ruta_b = os.path.join(arrel, c), os.path.join(arrel, cb)
                arx = arxius_de(ruta_x)
                if any(os.path.exists(os.path.join(ruta_b, f)) for _, f in arx):
                    informe.append(f'Carpeta amb temes que falten sense ajuntar: «{c}» -> «{cb}» (hi ha arxius amb el mateix nom)')
                    continue
                for sub, f in arx:
                    os.rename(os.path.join(ruta_x, sub, f), os.path.join(ruta_b, f))
                    registre(f'tema que faltava\t{c}\\{f}\t-> {cb}')
                desti = a_paperera(c)
                registre(f'carpeta buidada\t{c}\t-> {os.path.relpath(desti, arrel)}')
                marca_rellegeix(b)
                for k in ('fmt_m', 'nas_m', 'nas_t', 'falten', 'falt_rev', 'dup_m', 'dfm_m'):
                    b.pop(k, None)
                b['reintenta'] = True
                temes.pop(cb, None)
                log(f'  NAS: «{c}» portava {len(arx)} temes que faltaven a «{cb}»: passats a «{cb}» i la carpeta '
                    f'buida moguda a «Paperera duplicats {AVUI}»')
        except OSError as e:
            log(f'  NAS: ara no puc ajuntar «{c}» amb «{cb}» ({e}); s\'hi tornarà a provar')
            continue
        fetes.add(c)
        if x is not None:
            passa_estrelles(x, b)
            discs.remove(x)
        if c in ignorades:
            ig['carpetes'] = [y for y in ig.get('carpetes', []) if y != c]
            desa('ignorats.json', ig)
        canvi += 1
    return canvi


def escriu_informe_format(informe, arrel, mtimes, discs):
    """dades/format_nas_informe.txt: el que el guardià no ha pogut posar al format (es torna a escriure sencer)."""
    amb_fitxa = {d.get('carpeta') for d in discs}
    ig = set(llegeix('ignorats.json', {}).get('carpetes', []))
    sense = sorted(c for c in mtimes if c not in amb_fitxa and c not in ig and not c.startswith('.'))
    # avís general (05/12/2026): discos nous del NAS que el programa no ha sabut reconèixer o llegir, perquè es vegin
    # al registre abans que l'Ignasi els hagi de trobar (cas «Sponge_Recuerda Tu Muerte_01_Beef Relief»)
    no_rec = sorted(d['carpeta'] for d in discs if d.get('carpeta') in mtimes and str(d.get('id', '')).startswith('nas')
                    and d.get('estat') == 'pendent' and not d.get('fonts'))
    no_rec = [c for c in no_rec if N(c) not in VARIOS]           # «Varios»: cançons soltes, no és cap disc
    sense_num = sorted(d['carpeta'] for d in discs if d.get('carpeta') in mtimes and 'temes' in (d.get('auto') or [])
                       and d.get('temes') and sum(1 for t in d['temes'] if not str(t[0]).strip()) * 2 > len(d['temes'])
                       and N(d['carpeta']) not in VARIOS and d['carpeta'] not in no_rec)
    linies = list(informe) + [f'Carpeta sense fitxa: «{c}»' for c in sense] + \
        [f'Disc nou no reconegut: «{c}»' for c in no_rec] + [f'Temes sense número de pista: «{c}»' for c in sense_num]
    if no_rec or sense_num:
        log(f'AVÍS: {len(no_rec)} discos nous no reconeguts i {len(sense_num)} carpetes amb els temes sense número de '
            f"pista: {'; '.join((no_rec + sense_num)[:15])}" + (' …' if len(no_rec) + len(sense_num) > 15 else ''))
    try:
        with open(os.path.join(comu.DADES, 'format_nas_informe.txt'), 'w', encoding='utf-8') as f:
            f.write(f'Guardià del format del NAS · {datetime.datetime.now():%Y-%m-%d %H:%M}\n')
            f.write('\n'.join(linies) + '\n' if linies else 'Totes les carpetes i arxius tenen el format.\n')
    except OSError:
        pass
    n_c = sum(1 for x in linies if x.startswith('Carpeta'))
    n_a = sum(1 for x in linies if x.startswith('Arxius'))
    log(f'Guardià del format del NAS: {len(mtimes)} carpetes repassades; ' +
        (f'{n_c} carpetes i {n_a} carpetes amb arxius encara sense el format (detall a dades\\format_nas_informe.txt)'
         if linies else 'tot té el format'))


def formata_tots():
    """Cada vegada: les carpetes sense l'any passen a «Artista - Any - Títol» (si la fitxa ja té l'any), i els
    arxius de les carpetes noves o canviades, al format «Artista - Disc - 01 - Cançó».
    Si els temes de la fitxa són els que es van treure dels noms dels arxius, es tornen a llegir."""
    arrel = CFG.get('carpeta_musica', r'C:\SynologyMusic\Mi Musica')
    if not os.path.isdir(arrel) or not comu.nas_connectat():
        return          # sense connexió amb el NAS, els noms es canvien la propera vegada
    discs = llegeix('discs.json', [])
    abans_tot = instantania(discs)
    # 29/12/2026 (fase 2): el recorregut ja no té les dades bloquejades (1-2 minuts); en acabar, `desa_fusionant()`
    # posa els canvis sobre l'arxiu d'aquell moment. Només hi ha una feina alhora (`comu.agafa_feina`).
    with contextlib.nullcontext():
        mtimes = {e.name: e.stat().st_mtime for e in os.scandir(arrel) if e.is_dir()}
        canvi = total = 0
        informe = []
        # 28/12/2026: carpetes bessones (els mateixos arxius, amb el mateix nom i la mateixa mida, que la carpeta d'una
        # fitxa), com les que va tornar a baixar el Synology Drive amb el nom d'abans d'un canvi d'any: a la paperera
        try:
            canvi += treu_carpetes_bessones(discs, arrel, mtimes, informe)
        except Exception as e:
            log(f'  NAS: error buscant carpetes bessones {e!r}')
        try:
            canvi += treu_carpetes_buides(discs, arrel, mtimes, informe)
        except Exception as e:
            log(f'  NAS: error buscant carpetes sense cançons {e!r}')
        # guardià (22/11/2026): un disc copiat de nou quan ja hi era (dues carpetes amb els mateixos temes): una a la paperera
        try:
            canvi += treu_carpetes_repetides(discs, arrel, mtimes, informe)
        except Exception as e:
            log(f'  NAS: error buscant carpetes repetides {e!r}')
        # 28/12/2026: un disc incomplet descarregat de nou sencer: la carpeta vella va a la paperera i la fitxa passa a la nova
        try:
            canvi += substitueix_incomplets(discs, arrel, mtimes, informe)
            canvi += falten_en_altra_carpeta(discs, mtimes)
        except Exception as e:
            log(f'  NAS: error substituint discos incomplets {e!r}')
        # 08/12/2026: un disc arribat en dues carpetes (còpia tallada i la resta després): els temes que falten van a la
        # carpeta bona; una còpia més petita del mateix disc, a la paperera
        try:
            canvi += ajunta_carpetes_partides(discs, arrel, mtimes, informe)
        except Exception as e:
            log(f'  NAS: error ajuntant carpetes del mateix disc {e!r}')
        # primer, els arxius repetits (el mateix tema amb dos noms): si no, la carpeta no es pot formatar
        try:
            canvi += treu_copies_arxius(discs, arrel, mtimes)
        except Exception as e:
            log(f'  NAS: error buscant arxius repetits {e!r}')
        try:
            canvi += treu_formats_repetits(discs, arrel, mtimes)
        except Exception as e:
            log(f'  NAS: error buscant temes repetits en MP3 i FLAC {e!r}')
        artistes = llegeix('artistes.json', {})
        vells = set()
        for d in discs:
            c = d.get('carpeta')
            if d.get('art_vell'):
                vells.add(str(d.pop('art_vell')))
                canvi += 1
            if c in mtimes and d.get('ident_temes'):
                # disc reconegut pels temes de dins la carpeta: «Artista - Any - Títol» amb les dades de Discogs
                if posa_nom_identificat(d, arrel, artistes):
                    mtimes[d['carpeta']] = mtimes.pop(c)
                    canvi += 1
                continue
            if c not in mtimes or CARPETA.match(c):
                continue
            if identificat(d) and nom_esperat(d, artistes):
                continue        # ja identificat: el guardià hi posa el nom amb les dades de la fitxa (22/11/2026)
            try:
                v = artista_de_etiquetes(d, arrel, artistes)
            except Exception as e:
                v = False
                log(f'  NAS: no puc llegir l\'etiqueta dels arxius de «{c}» ({e!r})')
            if v:
                vells.add(str(v))
                canvi += 1
            if neteja_titol_nou(d):
                canvi += 1
            if posa_artista_carpeta(d, arrel, artistes) or posa_any_carpeta(d, arrel) or posa_nom_complet(d, arrel, artistes):
                mtimes[d['carpeta']] = mtimes.pop(c)
                canvi += 1
        # guardià (22/11/2026): totes les carpetes sense el format, amb les dades de la fitxa, sense dependre de marques
        try:
            canvi += guardia_carpetes(discs, arrel, mtimes, artistes, informe)
        except Exception as e:
            log(f'  NAS: error al guardià del format de les carpetes {e!r}')
        # l'artista equivocat («2009») sense cap altre disc: fora
        orfes = vells - {str(d.get('artista')) for d in discs}
        if orfes:
            for k in orfes:
                artistes.pop(k, None)
        if vells:
            desa('artistes.json', artistes)
        fetes = llegeix('migracions.json', {})
        for d in discs:
            c = d.get('carpeta')
            m = CARPETA.match(c or '')
            if c not in mtimes or not m:
                continue
            if not fetes.get('the_arxius') and re.search(r',\s*the$', m.group(1).strip(), re.I):
                d.pop('fmt_m', None)        # norma del 14/11/2026: els arxius passen a «The X - ...»
            nou_a = comu.art_carpeta(m.group(1).strip())
            if nou_a != m.group(1).strip():
                nou = f'{nou_a} - {m.group(2)} - {m.group(3).strip()}'
                if os.path.exists(os.path.join(arrel, nou)) and nou.lower() != c.lower():
                    log(f'  NAS: no reanomeno «{c}»: ja hi ha una carpeta «{nou}»')
                    continue
                try:
                    os.rename(os.path.join(arrel, c), os.path.join(arrel, nou))
                except OSError as e:
                    log(f'  NAS: ara no puc reanomenar «{c}» ({e}); s\'hi tornarà a provar')
                    continue
                d['carpeta'] = nou
                d.pop('fmt_m', None)
                mtimes[nou] = mtimes.pop(c)
                canvi += 1
                log(f'  NAS: carpeta «{c}» reanomenada a «{nou}» (grup amb «The»: «{nou_a}»)')
        if not fetes.get('the_arxius'):
            fetes['the_arxius'] = AVUI
            desa('migracions.json', fetes)
            canvi += 1
        for d in discs:
            c = d.get('carpeta')
            if c in mtimes:
                try:
                    if neteja_temes_fitxa(d, artistes.get(str(d.get('artista')), ''), os.path.join(arrel, c)):
                        canvi += 1
                except Exception as e:
                    log(f'  NAS: error netejant els temes de «{c}» {e!r}')
        # guardià (22/11/2026): una carpeta amb arxius sense el format es torna a formatar encara que ja s'hagués fet
        pendents_fmt = set()
        for d in discs:
            c = d.get('carpeta')
            if c in mtimes and CARPETA.match(c) and not cancons_soltes(artistes.get(str(d.get('artista')), ''), d.get('titol') or ''):
                try:
                    if arxius_sense_format(d, arrel):
                        d.pop('fmt_m', None)
                        pendents_fmt.add(c)
                except OSError:
                    pass
        # les carpetes amb arxius sense format: primer se'n treuen les còpies del mateix arxiu amb el nom vell, que
        # impedien formatar la resta (dos arxius amb el mateix número; 29/12/2026)
        if pendents_fmt:
            try:
                canvi += treu_copies_arxius([d for d in discs if d.get('carpeta') in pendents_fmt], arrel, mtimes, forca=True)
            except Exception as e:
                log(f'  NAS: error traient còpies d\'arxius {e!r}')
        for d in discs:
            c = d.get('carpeta')
            # fmt_v 2: també els discos dobles («Disc 2»); les carpetes ja repassades es tornen a mirar un cop
            if c not in mtimes or (d.get('fmt_m') == mtimes[c] and d.get('fmt_v') == 2) or not CARPETA.match(c):
                continue
            n = formata_arxius(d, arrel)
            ruta = os.path.join(arrel, c)
            mt = os.stat(ruta).st_mtime
            if n >= 0:
                d['fmt_m'], d['fmt_v'] = mt, 2         # si un arxiu no s'ha pogut canviar, es torna a provar la propera vegada
            if n > 0:
                total += n
                if 'temes' in d.get('auto', []) and d.get('nas_t') == firma_temes(d.get('temes', [])):
                    relleeix_temes(d, ruta, mt)
                elif d.get('nas_m'):
                    d['nas_m'] = mt
            canvi += 1
        for d in discs:
            c = d.get('carpeta')
            if c in pendents_fmt:
                try:
                    resten = arxius_sense_format(d, arrel)
                except OSError:
                    resten = []
                if bool(resten) != bool(d.get('fmt_pend')):
                    canvi += 1
                if resten:
                    d['fmt_pend'] = 1       # `revisa_falten()` hi desarà l'ordre dels temes de Discogs (`ordre_dg`)
                else:
                    d.pop('fmt_pend', None)
                    d.pop('ordre_dg', None)
                if resten:
                    informe.append(f'Arxius sense el format a «{c}» ({len(resten)}): ' + '; '.join(resten[:5])
                                   + (' …' if len(resten) > 5 else ''))
        if canvi:
            desa_fusionant(discs, abans_tot)
    if total:
        log(f'NAS: {total} arxius amb el format «Artista - Disc - 01 - Cançó»')
    try:
        escriu_informe_format(informe, arrel, mtimes, discs)
    except Exception as e:
        log(f'  NAS: error escrivint l\'informe del format {e!r}')


def corregeix_artista(d, nou, vell, artistes):
    """El disc és d'un artista relacionat (el cantant en solitari, o el grup): la fitxa passa a l'artista bo.
    L'anterior es guarda a «artista_abans» i a dades/titols_corregits.txt. La carpeta del NAS no es toca."""
    d.setdefault('artista_abans', vell)
    d['artista'] = id_artista(nou, artistes)
    log(f'  Artista: «{vell} - {d.get("titol", "")}» és de «{nou}» segons Discogs')
    try:
        with open(os.path.join(comu.DADES, 'titols_corregits.txt'), 'a', encoding='utf-8') as f:
            f.write(f"{AVUI}\tartista\t{vell}\t{nou}\t{d.get('titol', '')}\n")
    except OSError:
        pass
    return nou


def revisa_titols(n=100):
    """Entrades antigues que Discogs no ha trobat mai: es tornen a buscar (també amb el títol mal escrit),
    unes quantes cada nit. Si es troben, el disc es torna a completar en aquesta mateixa tanda."""
    discs = llegeix('discs.json', [])
    artistes = llegeix('artistes.json', {})
    cua = [d for d in discs if 'Discogs' not in (d.get('fonts') or {}) and not d.get('tit_rev')
           and artistes.get(str(d.get('artista'))) and d.get('titol')
           and not cancons_soltes(artistes.get(str(d.get('artista'))), d.get('titol'))][:n]
    if not cua:
        return
    estat('Revisant títols a Discogs…')
    desador, trobats, corregits = Desador(), 0, 0
    try:
        for d in cua:
            abans = json.loads(json.dumps(d))
            nom_art = artistes.get(str(d['artista']), '')
            temes = [t[1] for t in d.get('temes') or [] if len(t) > 1]
            try:
                temes = temes or temes_carpeta(d)
                dg = DG.cerca(nom_art, d['titol'], d.get('any', ''), temes) or DG.cerca_aprox(nom_art, d['titol'], temes, d.get('any', '')) \
                    or DG.cerca_relacionat(nom_art, d['titol'], d.get('any', ''))
            except Exception as e:
                log(f"  Discogs: error {e!r}")
                break
            d['tit_rev'] = AVUI
            if dg:
                trobats += 1
                d['reintenta'] = True
                if dg.get('relacionat'):
                    nom_art = corregeix_artista(d, dg['artista'], nom_art, artistes)
                    d['auto'] = sorted(set(d.get('auto', [])) | {'artista'})
                    corregits += 1
                if dg.get('aprox'):
                    corregeix_titol(d, dg['titol'], nom_art)
                    d['auto'] = sorted(set(d.get('auto', [])) | {'titol'})
                    corregits += 1
            desador.afegeix(abans, d)
    finally:
        desador.desa()
    log(f'Títols: {len(cua)} discos antics buscats a Discogs, {trobats} trobats, {corregits} títols o artistes corregits')
    return len(cua)


# ------------------------------------------------------------------ completar un disc
def mb_encaixa(mb, d, dg, temes_d):
    """MusicBrainz només busca per artista i títol, i hi ha artistes que es diuen igual (el «Borracho» de la maqueta
    de 1994 i el grup d'stoner de Washington). El disc trobat només es fa servir si s'hi assembla: almenys la meitat
    dels temes iguals o, si no hi ha temes per comparar, el mateix any que la fitxa o que Discogs."""
    meus = list(dict.fromkeys(t for t in temes_d or [] if NT(t) and not tema_de_farciment(t)))
    seus = [t.get('titol') for t in mb.get('temes') or [] if NT(t.get('titol')) and not tema_de_farciment(t.get('titol'))]
    if meus and seus:
        return comu.temes_coincidents(meus, seus) >= max(1, min(len(meus), len(seus)) // 2)
    anys = {str(d.get('any') or '')[:4], str((dg or {}).get('any') or '')[:4]} - {''}
    if anys and mb.get('any'):
        return mb['any'] in anys
    return True


VARIOS = {'varios', 'various', 'variousartists', 'va', 'varis', 'diversos', 'sueltas', 'soltes', 'solts'}


def cancons_soltes(nom_art, titol):
    """La carpeta «Varios» (artista i títol genèrics) són cançons soltes, no un disc: no es busca a internet ni es
    reanomena. Els recopilatoris de veritat («Varios - Grease») tenen títol propi i sí que es busquen."""
    return N(nom_art) in VARIOS and N(titol) in VARIOS


def dg_encaixa(dg, temes_d):
    """El disc de Discogs trobat per artista i títol és el de la carpeta: almenys la meitat dels temes iguals (o
    molt semblants). Si no hi ha prou temes per comparar (menys de 3), es dona per bo."""
    # sense els silencis («[silence]», «[No Song]», «(no audio)»): un CD amb 83 pistes de silenci abans de la
    # pista amagada no deixava reconèixer el disc (Cracker «Kerosene Hat», 29/12/2026)
    meus = [t for t in temes_d or [] if NT(t) and not tema_de_farciment(t)]
    seus = [t.get('titol') for t in dg.get('temes') or [] if NT(t.get('titol')) and not tema_de_farciment(t.get('titol'))]
    if len(meus) < 3 or not seus:
        return True
    iguals = comu.temes_coincidents(meus, seus)
    return iguals >= max(2, min(len(meus), len(seus)) // 2)


def variants_cerca(nom_art, titol, art_temes):
    """Altres maneres de buscar un disc nou del NAS que no s'ha trobat tal com ve la carpeta (norma del 13/11/2026):
    l'artista i el títol nets de soroll («[1978] Rose Tattoo» -> «Rose Tattoo», «Magpie Salute, The 2017» -> «The
    Magpie Salute», «High Water I 320» -> «High Water I») i l'artista que porten davant els noms dels arxius («Dozer -
    Rising»). Torna una llista de (artista, títol) diferents de la primera cerca, com a màxim 4."""
    a_net = comu.nom_net(nom_art, artista=True, the_davant=True)[0]
    t_net = comu.nom_net(titol)[0]
    vist = {(N(nom_art), NT(titol))}
    out = []

    def afegeix(a, t):
        k = (N(a), NT(t))
        if not k[0] or not k[1] or re.match(r'^\d{4}$', k[0]) or k in vist:
            return
        vist.add(k)
        out.append((a, t))
    for a in (a_net, art_temes, nom_art):
        for t in (t_net, titol):
            afegeix(a, t)
    out = out[:4]           # les de sempre, en el mateix ordre (no fer passes enrere)
    # 14/11/2026, sense excepcions per disc: el país enganxat al final («jetboy - Feel The Shake usa»), el que va
    # entre parèntesis al final («(Live, 1990)») i l'artista i el títol girats («Acoustic Voodoo-MAD JUANA»: el disc
    # «Acoustic Voodoo» de Mad Juana). Cada variant només s'accepta si els temes encaixen (`encaixa()`).
    t_pais = comu.sense_pais(t_net)
    t_par = comu.sense_parentesi(t_net)[0]
    for a in dict.fromkeys(x for x in (a_net, art_temes, comu.sense_pais(a_net)) if x):
        for t in (t_pais, t_par, comu.sense_pais(t_par)):
            afegeix(a, t)
    if N(a_net) != N(t_net) and not re.match(r'^\d{4}$', N(a_net)):
        afegeix(comu.sense_pais(t_net), comu.sense_pais(a_net))
    # 08/12/2026: l'any enganxat al principi del títol, sense guió («almighty, the - 1993 powertrippin»)
    t_any = comu.sense_any_davant(t_net)[0]
    if t_any != t_net:
        for a in dict.fromkeys(x for x in (a_net, art_temes) if x):
            afegeix(a, t_any)
    # 27/12/2026: noms d'escena amb un guionet dins del nom del grup («Blink-182-Enema_Of_The_State-1999-GRP» es llegeix
    # «Blink» / «182 - Enema Of The State»): el primer tros curt del títol torna amb l'artista
    m = re.match(r'^([^\s-][^-]{0,3}?)\s+-\s+(.+)$', t_net)
    if m and a_net:
        afegeix(f'{a_net}-{m.group(1).strip()}', m.group(2))
    return out[:11]


def treu_dades_dg(d, dg, auto, fonts_d):
    """S'havia agafat un disc equivocat de Discogs (un altre artista amb el mateix nom de disc): se'n treuen l'enllaç
    i les dades que havia posat el programa (només les d'«auto»: els camps de l'Ignasi no es toquen), perquè es
    tornin a omplir amb el disc bo. L'enllaç de MusicBrainz posat amb el mateix nom equivocat també es treu."""
    if not (fonts_d.get('Discogs') and (fonts_d.get('Discogs') == dg.get('url') or d.get('discogs_release') == dg.get('id'))):
        return
    fonts_d.pop('Discogs', None)
    fonts_d.pop('MusicBrainz', None)
    d.pop('discogs_release', None)
    trets = []
    for k in ('segell', 'edicio', 'catno', 'barcode', 'any', 'genere', 'estil', 'interprets', 'bitrate', 'caratula'):
        if k in auto and d.get(k):
            d.pop(k, None)
            auto.discard(k)
            trets.append(k)
    if 'caratula' in trets:
        d.pop('cv', None)
    if trets:
        log(f"  Dades del disc equivocat de Discogs tretes: {', '.join(trets)}")


def treu_dades_mb(d, mb, dg, auto, fonts_d, estils_meus):
    """Si abans s'havia agafat aquest disc de MusicBrainz per error, se'n treuen l'enllaç i l'estil que havia posat el
    programa (només si és a «auto» i no ve de Discogs: els camps de l'Ignasi no es toquen mai)."""
    if fonts_d.get('MusicBrainz') == mb.get('url'):
        fonts_d.pop('MusicBrainz', None)
    gens = mb.get('generes') or []
    seus = {N(estils_meus.get(N(x), x)) for x in gens} | {N(x) for x in gens}
    de_dg = {N(x) for x in (dg or {}).get('estils', [])}
    if 'estil' in auto and d.get('estil') and N(d['estil']) in seus and N(d['estil']) not in de_dg:
        log(f"  Estil «{d['estil']}» tret: venia del disc equivocat de MusicBrainz")
        d.pop('estil', None)
        auto.discard('estil')


def comu_estil(estils_meus, x):
    """L'estil que ja fas servir, encara que la font l'escrigui diferent («Blues-Rock» → «Blues Rock»)."""
    return estils_meus.get(N(x)) or estils_meus.get(comu.clau_estil(x))


def completa(d, artistes, estils_meus):
    nom_art = artistes.get(str(d['artista']), '')
    titol = d.get('titol', '')
    auto = set(d.get('auto', []))
    fonts_d = dict(d.get('fonts', {}))
    canvis = []
    # fonts que no han respost en aquesta passada (error de xarxa, MusicBrainz carregat, una descàrrega que falla):
    # el disc es torna a provar sol (`font_fallada`, tanda()), no queda a mitges fins que algú premi «Completa
    # aquest disc» (07/12/2026, cas «Furiosity» de Monster Truck: MusicBrainz 503 i sense caràtula ni compositors)
    fallades = set()

    def omple(k, v):
        if v and not d.get(k):
            d[k] = v
            auto.add(k)
            canvis.append(k)

    # 0. Carpeta de cançons soltes sense relació entre elles («Varios»: temes inèdits d'Aerosmith i altres que l'Ignasi
    # ha anat trobant, 11/11/2026): no és cap disc, no es busca enlloc. Si abans s'hi havia posat un disc equivocat de
    # Discogs (un recopilatori «Varios» de 1985), se'n treuen l'enllaç i les dades automàtiques.
    if cancons_soltes(nom_art, titol):
        if fonts_d.get('Discogs'):
            treu_dades_dg(d, {'url': fonts_d['Discogs'], 'id': d.get('discogs_release')}, auto, fonts_d)
            canvis.append('fonts')
        d['fonts'] = fonts_d
        d['auto'] = sorted(auto)
        d['proc'] = AVUI
        d.pop('reintenta', None)
        return canvis, False, False, False

    # 1. Discogs: per codi de barres o número de catàleg si en tenim; si no, per artista i títol
    dg = None
    temes_d = []
    nas_nou = str(d.get('id', '')).startswith('nas') and not (d.get('barcode') or d.get('catno'))
    temes_crus = [t[1] for t in d.get('temes', []) if len(t) > 1] or temes_carpeta(d)
    # els temes nets per buscar i comparar: sense números de pista ni el nom del grup davant («Dozer - Rising»)
    temes_nets, art_temes = comu.temes_nets(temes_crus, titol)
    variant = None
    try:
        if d.get('barcode') or d.get('catno'):
            dg = DG.per_codi(d.get('barcode'), None if d.get('barcode') else d.get('catno'))
        if not dg and nom_art and titol:
            temes_d = temes_crus
            dg = DG.cerca(nom_art, titol, d.get('any', ''), temes_d) or DG.cerca_aprox(nom_art, titol, temes_d, d.get('any', '')) \
                or DG.cerca_relacionat(nom_art, titol, d.get('any', ''))
    except Exception as e:
        log(f'  Discogs: error {e!r}')
        fallades.add('Discogs')
    # 1a. disc nou del NAS: el de Discogs trobat pel nom només serveix si té els mateixos temes que la carpeta (la
    # carpeta «Touch» de Noiseworks i el «Touch» del grup austríac Touch, 11/11/2026). Es comparen els temes tal com
    # són i també nets («Dozer - Rising» = «Rising»).
    encaixa = lambda x: x.get('aprox') or dg_encaixa(x, temes_nets) or dg_encaixa(x, temes_crus)
    if dg and nas_nou and not encaixa(dg):
        log(f"  Discogs: «{nom_art} - {titol}» de Discogs ({dg.get('url')}) té uns altres temes, no és aquest disc")
        treu_dades_dg(d, dg, auto, fonts_d)
        dg = None
    # 1a'. disc nou del NAS que no s'ha trobat tal com ve la carpeta: es busca amb l'artista i el títol nets de soroll
    # i amb l'artista que porten davant els noms dels arxius (norma del 13/11/2026)
    if not dg and nas_nou and nom_art and titol and 'Discogs' not in fonts_d:
        for a, t in variants_cerca(nom_art, titol, art_temes):
            try:
                x = DG.cerca(a, t, d.get('any', ''), temes_nets) or DG.cerca_aprox(a, t, temes_nets, d.get('any', ''))
            except Exception as e:
                log(f'  Discogs: error {e!r}')
                fallades.add('Discogs')
                break
            if x and encaixa(x):
                dg, variant = x, (a, t)
                break
    # 1a''. carpeta sense l'artista («2010 - Love Is In The Missile», «Mothership Connection [1975]»): l'artista es
    # busca a Discogs pel títol, l'any i els temes aquí mateix, sense esperar que el NAS estigui connectat (abans només
    # es feia a formata_tots(), que no fa res sense connexió; 13/11/2026). Un cop cada 30 dies (camp art_dg).
    if not dg and nas_nou and titol and 'Discogs' not in fonts_d and 'titol' in auto and not d.get('art_id3') \
            and not dg_provat(d) and not cancons_soltes(nom_art, titol):
        sa = sense_artista(d.get('carpeta') or '')
        c = d.get('carpeta') or ''
        if sa and N(nom_art) in (N(sa[0]), N(c), N(comu.nom_net(c)[0])):
            d['art_dg'] = AVUI
            try:
                t_net = comu.nom_net(titol)[0]
                # també sense el país ni el que va entre parèntesis al final («... (Live, 1990)», 14/11/2026)
                t_par, any_par = comu.sense_parentesi(t_net)
                for t_prova, any_prova in dict.fromkeys([(t_net, ''), (comu.sense_pais(t_net), ''), (t_par, any_par)]):
                    if not NT(t_prova):
                        continue
                    a = DG.artista_per_titol(t_prova, temes_nets, sa[0] or str(d.get('any') or '') or any_prova)
                    x = DG.cerca(a, t_prova, d.get('any', ''), temes_nets) if a else None
                    if x and encaixa(x):
                        dg, variant = x, (a, t_prova)
                        break
            except Exception as e:
                log(f'  Discogs (artista pel títol): error {e!r}')
                d.pop('art_dg', None)       # no ha respost: no compta com a provat (30 dies)
                fallades.add('Discogs')
    # 1a-bis. trobat a Discogs (temes comprovats) però l'artista de la fitxa és només l'any de la carpeta («(1994)  -
    # In The Trees»): l'artista passa al de Discogs i la carpeta es reanomenarà (21/12/2026, The Watchmen)
    if dg and not variant and str(d.get('id', '')).startswith('nas') and comu.any_solt(nom_art) \
            and not d.get('art_id3') and dg.get('artista') and not comu.any_solt(dg.get('artista')):
        variant = (nom_art, titol)
    if dg:
        d['dg_ok'] = True       # comprovat amb els temes: la carpeta ja es pot reanomenar amb aquestes dades
    if dg and variant:
        nom_art, titol = identificat_per_temes(d, dg, nom_art, artistes, 'netejant el nom de la carpeta')
        auto |= {'artista', 'titol'}
        canvis.append('titol')
        dg.pop('aprox', None)
    # 1b. disc nou d'una carpeta del NAS que no s'ha trobat pel nom (la carpeta no porta l'artista o el títol bons):
    # es busca pels temes de dins (els noms dels arxius), un cop cada 30 dies
    # 27/12/2026: també les fitxes antigues (de l'Access) amb carpeta i sense cap font («The Deep End, Vol. 2» de
    # Gov't Mule, Monk «At Caranje Hall»), però a aquestes mai se'ls canvia l'artista ni el títol que vas escriure:
    # només s'accepta un disc del mateix grup, i la fitxa queda enllaçada amb Discogs
    antiga = not str(d.get('id', '')).startswith('nas') and not fonts_d and bool(d.get('carpeta'))
    if not dg and d.get('carpeta') and (str(d.get('id', '')).startswith('nas') and 'titol' in auto or antiga) \
            and 'Discogs' not in fonts_d and not dg_provat(d, 'id_temes'):
        try:
            d['id_temes'] = AVUI
            # els artistes possibles: el que porten davant els arxius i, si la carpeta en porta, el de la carpeta i
            # el títol (per si estan girats: «Acoustic Voodoo-MAD JUANA»), sense el país del final (14/11/2026)
            a_c, t_c = comu.nom_net(nom_art, artista=True, the_davant=True)[0], comu.nom_net(titol)[0]
            arts = [art_temes]
            if N(a_c) and N(a_c) != N(t_c) and not re.match(r'^\d{4}$', N(a_c)):
                arts += [comu.sense_pais(a_c), comu.sense_pais(t_c)]
            try:
                ruta_c = os.path.join(CFG.get('carpeta_musica', r'C:\SynologyMusic\Mi Musica'), d.get('carpeta') or '')
                art_n = artista_de_noms(ruta_c, d.get('carpeta') or '', titol) if os.path.isdir(ruta_c) else ''
            except OSError:
                art_n = ''
            if art_n and N(art_n) not in {N(a) for a in arts}:
                arts.insert(0, art_n)          # «pod; Levee Walkers-12-Freedom Song» (08/12/2026)
            if N(a_c) and N(a_c) != N(t_c) and not re.match(r'^\d{4}$', N(a_c)):
                pass
            elif N(a_c) and not re.match(r'^\d{4}$', N(a_c)) and len(temes_nets or temes_crus) == 2:
                # senzill de 2 temes en una carpeta amb només el nom del grup («Levee Walkers (2017)», 08/12/2026)
                arts.append(a_c)
            titols = [comu.sense_parentesi(comu.sense_pais(t_c))[0]]
            if comu.sense_any_davant(titols[0])[1]:                     # «1993 powertrippin» (08/12/2026)
                titols.append(comu.sense_any_davant(titols[0])[0])
            if len(arts) > 1:
                titols.append(comu.sense_pais(a_c))
            dg = DG.cerca_per_temes(temes_nets or [t for t in temes_crus if t],
                                    d.get('any', '') or comu.sense_parentesi(t_c)[1] or comu.sense_any_davant(t_c)[1],
                                    titols, [a for a in dict.fromkeys(arts) if N(a)])
        except Exception as e:
            log(f'  Discogs (per temes): error {e!r}')
            d.pop('id_temes', None)         # no ha respost: no compta com a provat (30 dies)
            fallades.add('Discogs')
        if dg and antiga:
            art_dg = re.sub(r'\s*\(\d+\)$', '', dg.get('artista') or '').strip()
            if comu.mateix_artista(art_dg, nom_art) or comu.mateixos_musics(art_dg, nom_art) \
                    or comu.mateix_artista(comu.artista_principal(art_dg), nom_art) \
                    or artista_variant(art_dg, nom_art, dg.get('titol'), titol):
                log(f"  Reconegut pels temes «{nom_art} - {titol}»: és el disc de Discogs «{art_dg} - {dg.get('titol')}» "
                    f"(l'artista i el títol de la fitxa no es toquen)")
            else:
                log(f"  Pels temes surt «{art_dg} - {dg.get('titol')}», d'un altre artista: no es fa servir a «{nom_art} - {titol}»")
                dg = None
        elif dg:
            # un senzill amb convidat («Levee Walkers, Ayron Jones»): l'artista és el de la carpeta, sense el convidat
            princ = comu.artista_principal(dg.get('artista'))
            if princ and N(princ) != N(dg.get('artista')) and any(comu.mateix_artista(princ, a) for a in arts if N(a)):
                dg = dict(dg, artista=princ)
            nom_art, titol = identificat_per_temes(d, dg, nom_art, artistes)
            auto |= {'artista', 'titol'}
            canvis.append('titol')
    if dg and dg.get('relacionat'):
        nom_art = corregeix_artista(d, dg['artista'], nom_art, artistes)
        auto.add('artista')
        canvis.append('artista')
    if dg and dg.get('aprox'):
        corregeix_titol(d, dg['titol'], nom_art)
        auto.add('titol')
        canvis.append('titol')
    # 1b'. grup amb un guionet al nom («Lo-Pro»): el programa havia partit la carpeta pel guionet (artista «Lo»). Si el
    # disc trobat (temes comprovats) és d'un artista el nom sencer del qual surt a la carpeta i comença pel que tenia
    # la fitxa, l'artista bo és el de Discogs, i la carpeta es reanomena (07/12/2026). No és corregir una falta:
    # l'artista de Discogs és literalment al nom de la carpeta.
    if dg and str(d.get('id', '')).startswith('nas') and ('artista' in auto or 'titol' in auto):
        art_dg = re.sub(r'\s*\(\d+\)$', '', dg.get('artista') or '').strip()
        carp = N(comu.sense_ids(d.get('carpeta') or ''))
        if art_dg and re.search(r'\w\s*[-–—]\s*\w', art_dg) and N(art_dg) != N(nom_art) and N(nom_art) \
                and N(art_dg).startswith(N(nom_art)) and N(art_dg) in carp:
            nom_art, titol = identificat_per_temes(d, dg, nom_art, artistes, 'amb el guionet del nom del grup a')
            auto |= {'artista', 'titol'}
            canvis.append('artista')
    # 1c. l'edició de Discogs es tria pel nombre de temes i pels títols (norma del 21/11/2026): si la trobada no té
    # els mateixos temes que la fitxa o la carpeta, es busca la que hi encaixa entre les altres edicions del disc
    if dg and not cancons_soltes(nom_art, titol):
        try:
            dg = millor_edicio(temes_nets or temes_crus, dg)
        except Exception as e:
            log(f'  Discogs (edició amb els mateixos temes): error {e!r}')
    if dg and d.get('discogs_release') and d['discogs_release'] != dg['id']:
        # l'edició que ja tenia la fitxa es queda si hi encaixa igual de bé (pot ser la del teu CD de la col·lecció);
        # si la nova hi encaixa millor, les dades d'edició que havia posat el programa (segell i edició) es tornen a
        # omplir amb la bona. Els teus camps, i el número de catàleg i el codi de barres, no es toquen.
        meus_e = temes_nets or temes_crus
        try:
            vella = DG.release(d['discogs_release'])
        except Exception as e:
            log(f'  Discogs (edició de la fitxa): error {e!r}')
            vella = None
        pv = punts_edicio(meus_e, vella) if vella and vella.get('temes') else None
        if pv and len([t for t in meus_e if NT(t)]) >= 3 and pv[1] >= TEMES_ENCAIXA * len([t for t in meus_e if NT(t)]) \
                and pv >= punts_edicio(meus_e, dg):
            if dg.get('master') and not vella.get('master'):
                vella['master'] = dg['master']
            dg = vella
        else:
            for k in ('segell', 'edicio'):      # omple() les torna a posar amb l'edició bona
                if k in auto and d.get(k):
                    d.pop(k, None)
                    auto.discard(k)
    if dg:
        if not nom_art and dg.get('artista'):
            d['artista'] = id_artista(dg['artista'], artistes)
            nom_art = dg['artista']
        omple('titol', dg.get('titol'))
        titol = d.get('titol', titol)
        fonts_d['Discogs'] = dg.get('url') or ''
        d['discogs_release'] = dg['id']
        omple('segell', dg.get('segell'))
        omple('edicio', ' '.join(x for x in [dg.get('pais'), dg.get('any')] if x))
        if any(s in suports(d) for s in ('cd', 'lp')):     # números d'edició només per als físics
            omple('catno', dg.get('catno'))
            omple('barcode', dg.get('barcode'))

    # 1d. 29/12/2026: una fitxa ja enllaçada a una edició de Discogs que ara no s'ha trobat pel nom (error de la cerca,
    # o una fitxa reconeguda pels temes amb el nom escrit diferent) fa servir la seva edició: sense això es quedava
    # sense compositors, intèrprets ni caràtula de Discogs i depenia només de MusicBrainz
    if not dg and d.get('discogs_release') and 'Discogs' in fonts_d and not cancons_soltes(nom_art, titol):
        try:
            dg = DG.release(d['discogs_release'])
        except Exception as e:
            log(f'  Discogs (edició de la fitxa): error {e!r}')
            fallades.add('Discogs')
    # 2. AllMusic: ja no es consulta (bloqueja l'accés automàtic des del 28/10/2026; decisió de l'Ignasi, 10/11/2026)
    am = None
    d.pop('am_error', None)
    # 2b. MusicBrainz (API oberta, permet l'accés automàtic)
    mb = None
    if not am and nom_art and titol:
        try:
            m_rg = re.search(r'/release-group/([0-9a-f-]{36})', str(fonts_d.get('MusicBrainz') or ''))
            mb = fonts.musicbrainz(nom_art, titol, rg_id=m_rg.group(1) if m_rg else '')
            if mb and mb.pop('parcial', None):
                fallades.add('MusicBrainz')     # ha respost a mitges: es fa servir el que hi ha i es torna a provar
        except fonts.MBEnPausa:
            fallades.add('MusicBrainz')
            d['_mb_pausa'] = True       # no s'hi ha preguntat (pausa després d'un 503): no gasta cap intent
        except Exception as e:
            log(f'  MusicBrainz: error {e!r}')
            fallades.add('MusicBrainz')
    if mb and not mb_encaixa(mb, d, dg, temes_nets or temes_crus):
        # un altre artista amb el mateix nom («Borracho»): ni l'enllaç ni les seves dades
        log(f"  MusicBrainz: el disc que hi ha ({mb['url']}) no és aquest (temes o any diferents), no es fa servir")
        treu_dades_mb(d, mb, dg, auto, fonts_d, estils_meus)
        mb = None
    if mb:
        fonts_d['MusicBrainz'] = mb['url']
    if am:
        fonts_d['AllMusic'] = am['url']
        omple('any', am.get('any') or str(((dg or {}).get('master') or {}).get('year') or ''))
        omple('genere', GEN.get(N(am.get('genere', '').split(',')[0]), am.get('genere', '').split(',')[0]))
        est = next((comu_estil(estils_meus, x) for x in am.get('estils', []) if comu_estil(estils_meus, x)), (am.get('estils') or [None])[0])
        omple('estil', est)
        omple('clasamg', am.get('amg'))
    elif dg or mb:
        dg_, mb_ = dg or {}, mb or {}
        omple('any', str((dg_.get('master') or {}).get('year') or mb_.get('any') or dg_.get('any') or ''))
        # gènere ampli: el de Discogs; si no n'hi ha, el primer de MusicBrainz que encaixi amb els teus (Rock, Jazz...)
        omple('genere', GEN.get(N((dg_.get('generes') or [''])[0]), (dg_.get('generes') or [None])[0])
              or next((GEN[N(x)] for x in mb_.get('generes', []) if N(x) in GEN), None))
        # estil: primer un dels que ja fas servir, després el de Discogs i, si no, el de MusicBrainz
        cands = dg_.get('estils', []) + mb_.get('generes', [])
        est = next((comu_estil(estils_meus, x) for x in cands if comu_estil(estils_meus, x)), None) or \
            (dg_.get('estils') or [None])[0] or ' '.join(w.capitalize() for w in (mb_.get('generes') or [''])[0].split()) or None
        omple('estil', est)

    # 2c. L'estil que diuen més fonts (norma del 21/11/2026), un sol cop per disc (EST_VERSIO)
    # (si MusicBrainz no ha respost, l'estil no es decideix ara amb una font menys: ho farà revisa_estils())
    if (dg or mb) and d.get('est_v') != EST_VERSIO and not cancons_soltes(nom_art, titol) \
            and 'MusicBrainz' not in fallades:
        try:
            d['auto'] = sorted(auto)            # vots_estil() mira si l'estil l'havia posat el programa
            vots = fonts_estil(d, nom_art, dg or {}, mb or {})
            nou, detall = decideix_estil(d, vots, estils_vocabulari(), estils_meus)
            if aplica_estil(d, nou, detall, auto):
                canvis.append('estil')
        except Exception as e:
            log(f'  Estil per coincidència de fonts: error {e!r}')

    # 3. Temes: conservem els teus noms i hi afegim el compositor
    ref = (am or {}).get('temes') or (dg or {}).get('temes') or (mb or {}).get('temes') or []
    ref_dg = (dg or {}).get('temes') or []
    ref_mb = (mb or {}).get('temes') or []
    temes = [list(x) + [''] * (6 - len(x)) for x in d.get('temes', [])]
    abans_n = firma_temes(temes)
    if normalitza_numeros(temes):           # «101, 102… 201» -> «Disc 1 01» (21/11/2026)
        canvis.append('discs')
        if d.get('nas_t') == abans_n:
            d['nas_t'] = firma_temes(temes)
        d.pop('fmt_m', None)
    if not temes and ref:
        temes = [[t['n'], t['titol'], '', '', 0, 0] for t in ref]
        auto.add('temes'); canvis.append('temes')
    posat = False
    for t in temes:
        if t[2]:
            continue
        for llista in (ref, ref_dg, ref_mb):
            m = tema_de_llista(llista, t[1])
            if m:
                t[2] = ' / '.join(m['compositors'])
                posat = True
                break
    # 29/12/2026 (Ignasi: «queden aturats per una font... s'haurien de completar amb diverses fonts»; Black Light
    # Burns «Cruel Melody», MusicBrainz no responia): si encara hi ha temes sense compositor, es miren les altres
    # edicions del mateix disc a Discogs (la principal primer; com a molt 4, un cop cada 30 dies per disc)
    if dg and dg.get('master_id') and any(not t[2] and NT(t[1]) for t in temes) \
            and not cancons_soltes(nom_art, d.get('titol', '')) and str(d.get('comp_ed') or '') < fa_dies(30):
        try:
            altres = DG.compositors_edicions(dg['master_id'], salta=dg.get('id'))
            d['comp_ed'] = AVUI
            n_alt = 0
            for t in temes:
                if t[2]:
                    continue
                m = tema_de_llista(altres, t[1])
                if m:
                    t[2] = ' / '.join(m['compositors'])
                    posat = True
                    n_alt += 1
            if n_alt:
                log(f"  Compositors: {n_alt} temes, d'una altra edició del disc a Discogs")
        except Exception as e:
            log(f'  Compositors (altres edicions): error {e!r}')
            fallades.add('Discogs')
    if posat:
        auto.add('compositors'); canvis.append('compositors')
    firma_abans = firma_temes(temes)
    if posa_discs(temes, ref_dg + ref_mb):
        canvis.append('discs')
        if d.get('nas_t') == firma_abans:
            d['nas_t'] = firma_temes(temes)     # l'ordre nou no vol dir que hagis canviat els temes
        d.pop('fmt_m', None)                    # els arxius es tornaran a anomenar amb el seu disc
    d['temes'] = temes

    # 3a. Temes mal escrits: es corregeixen amb els de Discogs (norma del 14/11/2026)
    if dg:
        try:
            if corregeix_temes(d, dg.get('temes')):
                canvis.append('temes')
            d['tcor_rev'], d['tcor_v'] = AVUI, TCOR_VERSIO
        except Exception as e:
            log(f'  Temes mal escrits: error {e!r}')
    # 3b. Cançons que falten a la carpeta respecte a Discogs (norma del 14/11/2026)
    if dg and d.get('carpeta'):
        marca_falten(d, dg.get('temes'), temes_originals(dg))
        desa_ordre_dg(d, dg.get('temes'))

    # 4. Intèrprets
    if not d.get('interprets'):
        P, vist = [], {}
        credits = list((am or {}).get('credits', [])) + list((dg or {}).get('credits', [])) + list((mb or {}).get('credits', []))
        for n, rol in credits:
            if not n or N(n) == N(nom_art):
                continue
            rols = [x.strip() for x in re.split(r',(?![^\[]*\])', rol) if x.strip()]
            conv = any(re.search(r'guest|featuring|played with', x, re.I) for x in rols)
            interpreta = any(re.match(r'performer', x, re.I) for x in rols)
            mus = [re.sub(r'\s*\[.*?\]', '', x).strip() for x in rols
                   if not NO_MUSICA.search(x) and not re.search(r'guest artist|^performer', x, re.I)]
            mus = [x for x in mus if x]
            if not mus and not conv and not interpreta:
                continue
            k = N(n)
            if k in vist:
                p = P[vist[k]]
                p[1] = ', '.join(dict.fromkeys([x for x in p[1].split(', ') if x] + [x for x in mus if x]))
                p[2] = p[2] or (1 if conv else 0)
            else:
                vist[k] = len(P)
                P.append([n, ', '.join(x for x in mus if x), 1 if conv else 0])
        if dg and len(P) < 3:
            try:
                for m in DG.membres(dg.get('artista_id')):
                    if N(m) not in vist:
                        P.append([m, '', 0])
            except Exception:
                fallades.add('Discogs')
        if P:
            d['interprets'] = P
            auto.add('interprets'); canvis.append('interprets')

    # 4b. Bitrate: de la capçalera dels MP3 que ja són al PC; si no, mida de l'arxiu / durada dels temes
    variable = d.get('bitrate') == 'VBR'        # sabem que és variable però encara no en tenim la mitjana
    if (not d.get('bitrate') or variable) and d.get('carpeta'):
        d['br'] = 3          # ja s'ha provat amb el mètode nou
        try:
            br = bitrate_estimat(d, (am or {}).get('temes') or [], (dg or {}).get('temes') or [], variable, ref_mb,
                                 lambda: fonts.lastfm_temes(nom_art, titol, LFM) if nom_art and titol else [])
            if br:
                d['bitrate'] = br
                auto.add('bitrate'); canvis.append('bitrate')
        except Exception as e:
            log(f'  Bitrate: error {e!r}')

    # 5. Caràtula
    reserva = None
    if not d.get('caratula'):
        # totes les imatges de l'edició de Discogs (no només la principal) i, si cap no es pot baixar, la de la versió
        # principal (17/12/2026, «Reloaded» de Green Apple Quick Step: Discogs en té portada però no es baixava)
        urls = [(am or {}).get('caratula')] + list((dg or {}).get('caratules') or [(dg or {}).get('caratula')]) \
            + [(mb or {}).get('caratula')]
        b, reserva, motius, provades = tria_caratula(urls, (dg or {}).get('master_id'))
        if b:
            posa_caratula(d, b)
            auto.add('caratula'); canvis.append('caratula')
        elif reserva:
            log("  Caràtula: les fonts només en tenen una de no quadrada (casset o escanejada de costat): "
                "primer es mira Apple Music")
        if provades and not d.get('caratula') and not reserva:
            # si totes les imatges diuen «no existeix (404)», la font no en té (Cover Art Archive sense portada:
            # «Barenaked Recess», 27/12/2026): no és una font que no respon, no cal tornar-ho a provar
            if not motius or not all(m.endswith('no existeix (404)') for m in motius):
                fallades.add('caràtula')        # la font en té, però la descàrrega ha fallat
            log(f"  Caràtula: no s'ha pogut baixar ({'; '.join(dict.fromkeys(motius))[:300]})")
    # si cap font no en té (Discogs sense imatges, Cover Art Archive buit), la portada d'Apple Music (05/12/2026)
    # i també si el disc no és a cap font (ni Discogs ni MusicBrainz) però sí a Apple Music: llavors, a més del mateix
    # artista i títol, ha de tenir el mateix any i el mateix nombre de temes (07/12/2026, Wiser Time «All Fired Up»)
    # Un disc que no és a cap font i que Apple Music té amb els mateixos temes queda identificat (surt de Pendents)
    ap = False
    ap_temes = None
    trobat = bool(fonts_d or (d.get('fonts') or {}))
    # 08/12/2026: disc nou del NAS que no és a Discogs ni a MusicBrainz i que la carpeta no diu de qui és («Stagger
    # Lee», 4 temes de Marc Broussard): es busca a Apple Music pels temes. Si hi és (temes comprovats), l'artista i el
    # títol passen als d'Apple Music i el pas següent el dona per identificat. Un cop cada 30 dies (camp ap_temes).
    if not trobat and str(d.get('id', '')).startswith('nas') and 'titol' in auto and d.get('carpeta') \
            and not dg_provat(d, 'ap_temes') and not cancons_soltes(nom_art, titol):
        try:
            import so
            d['ap_temes'] = AVUI
            a_c = comu.nom_net(nom_art, artista=True, the_davant=True)[0]
            arts = [a for a in dict.fromkeys([art_temes, a_c]) if N(a) and N(a) != N(titol) and not re.match(r'^\d{4}$', N(a))]
            alb, pais_ap = so.busca_per_temes(temes_nets or [t for t in temes_crus if t], arts)
            if not alb and arts:
                alb, pais_ap = so.busca_per_temes(temes_nets or [t for t in temes_crus if t])
            if not alb:     # senzill de 2 temes: amb l'artista de la carpeta o dels arxius (09/12/2026)
                alb, pais_ap = so.busca_per_temes(temes_nets or [t for t in temes_crus if t], senzill=art_temes or a_c)
            if alb:
                ap_temes = (alb, pais_ap)
                t_ap = re.sub(r'\s+-\s+(EP|Single)$', '', alb.get('collectionName') or '', flags=re.I).strip()
                nom_art, titol = identificat_per_temes(d, {'artista': alb.get('artistName'), 'titol': t_ap}, nom_art,
                                                       artistes, 'pels temes a Apple Music,')
                auto |= {'artista', 'titol'}
                canvis.append('titol')
        except Exception as e:
            log(f'  Apple Music (per temes): error {e!r}')
            d.pop('ap_temes', None)         # no ha respost: no compta com a provat (30 dies)
            fallades.add('Apple Music')
    if (not d.get('caratula') or not trobat) and nom_art and titol and not cancons_soltes(nom_art, titol):
        try:
            abans = {k: d.get(k) for k in ('any', 'genere')}
            if caratula_apple(d, nom_art, titol, comprova=not trobat, trobat_ap=ap_temes):
                auto.add('caratula'); canvis.append('caratula')
            if (d.get('fonts') or {}).get('Apple Music'):
                fonts_d.setdefault('Apple Music', d['fonts']['Apple Music'])
            if d.pop('ap_ident', None):
                ap = True
                for k, v in abans.items():
                    if not v and d.get(k):
                        auto.add(k); canvis.append(k)
                log(f'  {nom_art} - {titol}: identificat per Apple Music (mateixos temes): {fonts_d["Apple Music"]}')
        except Exception as e:
            log(f'  Caràtula d\'Apple Music: error {e!r}')
            fallades.add('Apple Music')
            d.pop('cv_ap', None)            # no ha respost: no compta com a provat (es tornaria a mirar al cap de 90 dies)
    if reserva and not d.get('caratula'):
        posa_caratula(d, reserva)           # cap font no en té cap de quadrada: millor aquesta que cap
        auto.add('caratula'); canvis.append('caratula')

    # 6. Recomanacions de l'artista (com a màxim un cop cada 6 mesos)
    try:
        recomana(d, nom_art, am, dg)
    except Exception as e:
        log(f'  Recomanacions: error {e!r}')

    d['fonts'] = fonts_d
    d['auto'] = sorted(auto)
    d['proc'] = AVUI
    if fallades:
        d['font_fallada'] = sorted(fallades)
    else:
        d.pop('font_fallada', None)
    # 29/12/2026: «Incomplets» no es buidava mai perquè a molts discos cap font té els compositors. Si totes les
    # fonts han respost (Discogs amb les altres edicions, MusicBrainz) i encara en falten, s'apunta (`comp_cap`):
    # el disc ja no compta com a incomplet per això i la fitxa diu «cap font en té»
    sense_c = any(len(t) > 2 and not t[2] and not _SENSE_AUTOR.match(str(t[1] or '')) for t in d.get('temes') or [])
    if not sense_c:
        d.pop('comp_cap', None)
    elif not fallades and (dg or mb) and (d.get('comp_ed') or not (dg and dg.get('master_id'))):
        d['comp_cap'] = AVUI
    if not fallades:
        d['comp_v'] = COMP_VERSIO
    if d.get('estat') == 'pendent' and (am or dg or mb or ap):
        d.pop('estat')
    if ap:
        d.pop('no_trobat', None)
    return canvis, bool(am), bool(dg), bool(mb)


def tema_de_llista(llista, titol):
    """El tema d'una font (amb compositors) que és `titol`: primer el mateix tema amb les regles de sempre
    (`comu.tema_igual`: «Killing Time (Original Demo Version)» = «Killing Time») i, si no, el que s'hi assembla més
    (75 %). 29/12/2026: abans només la semblança, i un tema amb parèntesi quedava sense compositor per sempre."""
    amb = [r for r in llista or [] if r.get('compositors')]
    for r in amb:
        if comu.tema_igual(r.get('titol') or '', titol):
            return r
    m = max(amb, key=lambda r: sim(r['titol'], titol), default=None)
    return m if m and sim(m['titol'], titol) > 0.75 else None


def disc_de(r):
    """Número de CD d'un tema de Discogs («1-05», «CD2-03») o de MusicBrainz (camp «disc»); 0 si no en té."""
    if r.get('disc'):
        return int(r['disc'])
    m = re.match(r'^(?:CD|Disc)?\s*(\d{1,2})\s*[-.]\s*\d+$', str(r.get('n') or ''), re.I)
    return int(m.group(1)) if m else 0


def posa_discs(temes, refs):
    """Disc doble amb els números de pista repetits (dos «1», dos «2»...) i sense dir de quin CD és cada tema
    (els arxius no ho diuen): es mira a la llista de Discogs o MusicBrainz i s'endrecen per CD i número.
    Només si es troben tots els temes; si no, no es toca res."""
    nums_ = [str(t[0]).strip() for t in temes if str(t[0]).strip()]
    if not temes or any(str(t[3]).strip() for t in temes) or len(nums_) == len(set(nums_)):
        return False
    discs = {}
    for r in refs:
        k = disc_de(r)
        if k and N(r.get('titol')):
            discs.setdefault(N(r['titol']), k)
    if len(set(discs.values())) < 2:
        return False
    trobats = []
    for t in temes:
        k = discs.get(N(t[1])) or next((v for kk, v in discs.items() if SequenceMatcher(None, kk, N(t[1])).ratio() > 0.85), None)
        if not k:
            return False
        trobats.append(k)
    for t, k in zip(temes, trobats):
        t[3] = f'CD{k}'
    num = lambda t: int(re.sub(r'\D', '', str(t[0])) or 10 ** 4)
    temes.sort(key=lambda t: (int(t[3][2:]), num(t)))
    return True


def segons(t):
    p = [int(x) for x in re.findall(r'\d+', str(t or ''))]
    if len(p) == 2:
        return p[0] * 60 + p[1]
    if len(p) == 3:
        return p[0] * 3600 + p[1] * 60 + p[2]
    return 0


ESTANDARD = [96, 112, 128, 160, 192, 224, 256, 320]


# MP3 (MPEG-1 i 2/2.5, capa III): kbps per índex i freqüències de mostreig
KBPS = {1: (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),
        2: (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)}
HZ = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000), 0: (11025, 12000, 8000)}
# Windows: arxius «a demanda» (Synology Drive, OneDrive...) que encara no s'han baixat al PC
NO_LOCAL = 0x1000 | 0x40000 | 0x400000        # OFFLINE | RECALL_ON_OPEN | RECALL_ON_DATA_ACCESS


def _trama(b, i):
    """Capçalera de trama MP3 a la posició i: (kbps, Hz, mostres per trama, llargada, versió, mono) o None."""
    if i + 4 > len(b) or b[i] != 0xFF or b[i + 1] & 0xE0 != 0xE0:
        return None
    ver, capa = b[i + 1] >> 3 & 3, b[i + 1] >> 1 & 3
    ib, ihz = b[i + 2] >> 4, b[i + 2] >> 2 & 3
    if ver == 1 or capa != 1 or ib in (0, 15) or ihz == 3:
        return None
    m1 = ver == 3
    kbps, hz = KBPS[1 if m1 else 2][ib], HZ[ver][ihz]
    mostres = 1152 if m1 else 576
    llarg = (144 if m1 else 72) * kbps * 1000 // hz + (b[i + 2] >> 1 & 1)
    return kbps, hz, mostres, llarg, m1, b[i + 3] >> 6 == 3


def capcalera_mp3(ruta, mida):
    """Qualitat real d'un MP3 que ja és al PC, llegint només la capçalera (uns pocs kB, mai l'àudio sencer).
    Torna (kbps, segons, fix) o None si no s'entén."""
    with open(ruta, 'rb') as f:
        cap = f.read(10)
        inici = 0
        if cap[:3] == b'ID3' and len(cap) == 10:          # etiqueta ID3v2 (pot dur la caràtula): se salta
            inici = 10 + (cap[6] << 21 | cap[7] << 14 | cap[8] << 7 | cap[9]) + (10 if cap[5] & 0x10 else 0)
        f.seek(inici)
        b = f.read(16384)
    for i in range(min(len(b) - 4, 8192)):
        t = _trama(b, i)
        if not t:
            continue
        kbps, hz, mostres, llarg, m1, mono = t
        seg = _trama(b, i + llarg)
        if not seg or seg[1] != hz:              # una sincronia falsa: cal que la trama següent també encaixi
            continue
        o = i + 4 + ((17 if mono else 32) if m1 else (9 if mono else 17))
        etiq = b[o:o + 4]
        if etiq in (b'Xing', b'Info') and len(b) >= o + 16:
            flags = int.from_bytes(b[o + 4:o + 8], 'big')
            trames = int.from_bytes(b[o + 8:o + 12], 'big') if flags & 1 else 0
            octets = int.from_bytes(b[o + 12:o + 16], 'big') if flags & 1 and flags & 2 else 0
            if trames:
                s = trames * mostres / hz
                octets = octets or (mida - inici - i)
                if etiq == b'Info':                   # LAME en mode fix: la trama d'informació du el bitrate
                    return kbps, s, True
                return octets * 8 / s / 1000, s, False
        if b[i + 36:i + 40] == b'VBRI' and len(b) >= i + 58:          # capçalera de Fraunhofer
            octets = int.from_bytes(b[i + 46:i + 50], 'big')
            trames = int.from_bytes(b[i + 50:i + 54], 'big')
            if trames:
                s = trames * mostres / hz
                return octets * 8 / s / 1000, s, False
        # sense capçalera VBR: fix si les trames següents tenen el mateix bitrate
        j, vistos = i, set()
        for _ in range(6):
            t2 = _trama(b, j)
            if not t2:
                break
            vistos.add(t2[0])
            j += t2[3]
        if len(vistos) == 1:
            return kbps, (mida - inici - i) * 8 / (kbps * 1000), True
        return None
    return None


def bitrate_capcaleres(mp3, variable=False):
    """Bitrate del disc a partir de la capçalera dels MP3 que ja són al PC (no en descarrega cap)."""
    llegits = []
    for ruta, mida, local in mp3:
        if not local:
            continue
        try:
            r = capcalera_mp3(ruta, mida)
        except OSError:
            r = None
        if r:
            llegits.append(r)
    if not llegits or len(llegits) < min(3, len(mp3)):
        return None
    fixos = {round(k) for k, _, fix in llegits if fix}
    if not variable and len(fixos) == 1 and all(fix for *_, fix in llegits):
        return str(fixos.pop())
    kbps = sum(k * s for k, s, _ in llegits) / sum(s for _, s, _ in llegits)
    return f'VBR ~{round(kbps)}'


def bitrate_estimat(d, temes_am, temes_dg, variable=False, temes_mb=(), temes_extra=None):
    """Bitrate dels MP3 del NAS. Primer, la capçalera dels arxius que ja són al PC (exacte, només uns kB);
    si són «a demanda» i no s'han baixat, no s'obren: mida de l'arxiu / durada del tema.
    Cada arxiu s'aparella amb el seu tema pel número o pel nom, així funciona encara que hi hagi
    temes extra o en faltin. temes_extra és una funció que dona més durades (Last.fm) si cal."""
    carpeta = os.path.join(CFG.get('carpeta_musica', r'C:\SynologyMusic\Mi Musica'), d['carpeta'])
    if not os.path.isdir(carpeta):
        return None
    mp3, flac = [], False
    for root, _, files in os.walk(carpeta):
        for f in files:
            ext = os.path.splitext(f)[1].lower()
            if ext == '.flac':
                flac = True
            if ext == '.mp3':
                st = os.stat(os.path.join(root, f))
                local = not getattr(st, 'st_file_attributes', 0) & NO_LOCAL
                mp3.append((f, st.st_size, os.path.join(root, f), local))
    if flac and not mp3:
        return 'Flac'
    if not mp3:
        return None
    br = bitrate_capcaleres([(r, m, l) for _, m, r, l in mp3], variable)
    if br:
        return br
    mp3 = [(f, mida) for f, mida, _, _ in mp3]
    refs = [temes_am, temes_dg, temes_mb]
    if temes_extra:
        refs.append(temes_extra)
    for ref in refs:
        if callable(ref):
            try:
                ref = ref() or []
            except Exception as e:
                log(f'  Last.fm (durades): error {e!r}')
                ref = []
        temes = [(str(t.get('titol') or ''), segons(t.get('durada'))) for t in ref]
        temes = [x for x in temes if x[1] > 0]
        if not temes:
            continue
        # 1) mateix nombre d'arxius i de temes: tots en ordre
        if len(temes) == len(mp3):
            parells = [(m[1], t[1]) for m, t in zip(sorted(mp3), temes)]
        else:
            # 2) aparellar pel nom del tema dins del nom de l'arxiu
            parells, usats = [], set()
            for f, mida in mp3:
                nom = N(re.sub(r'^[\d\s._-]+', '', os.path.splitext(f)[0]))
                millor, s = None, 0
                for k, (tt, dur) in enumerate(temes):
                    if k in usats or not N(tt):
                        continue
                    q = 1.0 if N(tt) in nom else SequenceMatcher(None, N(tt), nom[-len(N(tt)) - 2:]).ratio()
                    if q > s:
                        millor, s = k, q
                if millor is not None and s >= 0.8:
                    usats.add(millor)
                    parells.append((mida, temes[millor][1]))
            if len(parells) < max(3, len(mp3) * 0.6):
                continue
        kbps = sum(m for m, _ in parells) * 8 / sum(s for _, s in parells) / 1000
        prop = min(ESTANDARD, key=lambda x: abs(x - kbps))
        # valor fix (192, 320...) o variable amb la mitjana real del disc: «VBR ~208»
        if variable or abs(prop - kbps) / prop >= 0.06:
            return f'VBR ~{round(kbps)}'
        return str(prop)
    return None


RECS_V = 2      # 2: amb l'enllaç de cada font i discos dels artistes similars de Last.fm


_RECS_FETS = set()


def recomana(d, nom_art, am, dg):
    k = str(d['artista'])
    if k in _RECS_FETS:              # un sol cop per artista i execució (29/12/2026)
        return
    _RECS_FETS.add(k)
    recs = llegeix('recs.json', {})
    vell = recs.get(k)
    # 29/12/2026 (revisió d'agilitat): abans es demanava Last.fm i 3 fonts; Last.fm refusa la clau des de l'1/12 i
    # AllMusic no es consulta, així que es tornava a calcular a cada disc (fins a 6 pàgines d'Apple Music, 12-18 s).
    # Ara: recents (30 dies) no es refan mai; fins a 180 dies, si ja tenen 2 fonts.
    if vell and vell.get('v', 1) >= RECS_V:
        dies = lambda n: (datetime.date.today() - datetime.timedelta(days=n)).isoformat()
        if vell.get('updatedAt', '') > dies(30) or (vell.get('updatedAt', '') > dies(180) and len(vell.get('fonts', [])) >= 2):
            return
    me = N(nom_art)
    A, D = {}, {}

    def addA(nom, font, pos, url=''):
        n = N(nom)
        if not n or n == me:
            return
        e = A.setdefault(n, {'nom': re.sub(r'\s*\(\d+\)$', '', nom), 'fonts': [], 'pos': 0, 'urls': {}})
        if font not in e['fonts']:
            e['fonts'].append(font); e['pos'] += pos
        if url and font not in e['urls']:
            e['urls'][font] = url

    def addD(titol, artista, font, pos, any_='', url=''):
        # sense artista = un altre disc del mateix artista (Apple Music no repeteix el nom): no és una descoberta
        if not titol or not str(artista or '').strip() or N(artista) == me:
            return
        t = re.sub(r'\s*[\(\[](deluxe|remaster|expanded|\d+th anniversary|anniversary)[^\)\]]*[\)\]]', '', titol, flags=re.I).replace(' - EP', '').strip()
        key = N(artista) + '|' + N(t)
        e = D.setdefault(key, {'artista': re.sub(r'\s*\(\d+\)$', '', artista), 'titol': t, 'any': any_, 'fonts': [], 'pos': 0, 'urls': {}})
        if font not in e['fonts']:
            e['fonts'].append(font); e['pos'] += pos
        if url and font not in e['urls']:
            e['urls'][font] = url
        if any_ and not e['any']:
            e['any'] = any_

    usades = []
    if am:
        usades.append('AllMusic')
        for p, x in enumerate(am.get('artistes_similars', [])): addA(x, 'AllMusic', p)
        for p, x in enumerate(am.get('similars', [])): addD(x['titol'], x['artista'], 'AllMusic', p, x.get('any', ''))
    tinc = {N(v) for v in llegeix('artistes.json', {}).values()}
    if LFM:
        try:
            L = fonts.lastfm_similars(nom_cerca(nom_art), LFM)
            if L:
                usades.append('Last.fm')
            for p, x in enumerate(L): addA(x['nom'], 'Last.fm', p, x['url'])
            # discos: els més escoltats dels primers artistes similars que encara no tens
            for p, x in enumerate([x for x in L if N(x['nom']) not in tinc][:8]):
                for q, al in enumerate(fonts.lastfm_discos(x['nom'], LFM)):
                    addD(al['titol'], al['artista'], 'Last.fm', p + q, url=al['url'])
        except Exception as e:
            log(f'  Last.fm: error {e!r}')
    try:
        ap = fonts.apple(nom_cerca(nom_art), d.get('titol', ''))
        if ap['artistes'] or ap['discos']:
            usades.append('Apple Music')
        for p, x in enumerate(ap['artistes']): addA(x['nom'], 'Apple Music', p, x['url'])
        for p, x in enumerate(ap['discos']): addD(x['titol'], x['artista'], 'Apple Music', p, url=x['url'])
    except Exception as e:
        log(f'  Apple Music: error {e!r}')
    if dg:
        rr = DG.recomanacions(dg['id'])
        if rr:
            usades.append('Discogs')
        for p, x in enumerate(rr):
            addD(x['titol'], x['artista'], 'Discogs', p, url=x.get('url', ''))
            addA(x['artista'], 'Discogs', p)
    for e in D.values():
        a = A.get(N(e['artista']))
        if a:
            for f in e['fonts']:
                if f not in a['fonts']:
                    a['fonts'].append(f)
    for e in A.values():
        e['score'] = len(e['fonts'])
    for e in D.values():
        e['score'] = 2 * len(e['fonts']) + A.get(N(e['artista']), {}).get('score', 0)
    srt = lambda L: sorted(L, key=lambda e: (-e['score'], e['pos'] / max(1, len(e['fonts']))))
    if not A and not D:
        return
    recs = llegeix('recs.json', {})
    recs[k] = {'artista': nom_art, 'fonts': usades, 'updatedAt': AVUI, 'v': RECS_V,
               'artistes': [{x: e[x] for x in ('nom', 'fonts', 'score', 'urls')} for e in srt(A.values())][:40],
               'discos': [{x: e[x] for x in ('artista', 'titol', 'any', 'fonts', 'score', 'urls')} for e in srt(D.values())][:40]}
    desa('recs.json', recs)


CLAUS = ('any', 'genere', 'estil', 'clasamg', 'segell', 'bitrate', 'caratula', 'temes', 'interprets')


# Camps que compten per a «complet del tot»: CLAUS sense la nota d'AllMusic (clasamg), que ja no es pot
# omplir perquè AllMusic bloqueja l'accés (14/11/2026). La pàgina fa el mateix (faltaDades()).
CLAUS_COMPLET = tuple(k for k in CLAUS if k != 'clasamg')


# un silenci o una pista sense títol no tenen compositor: no fan el disc incomplet per sempre (29/12/2026)
_SENSE_AUTOR = re.compile(r'^\W*(silence|silent( track)?|no song|no audio|empty track|untitled(\s*#?\d+)?|sense t[ií]tol|'
                          r'sin t[ií]tulo|hidden track|blank|data track|no title)\W*$|^\W*$', re.I)


COMP_VERSIO = 1     # manera de buscar compositors (crèdits generals i altres edicions de Discogs, 29/12/2026)


def incomplet(d):
    if any(not d.get(k) for k in CLAUS_COMPLET):
        return True
    if d.get('comp_cap'):        # cap font té els compositors que falten (29/12/2026): no fa el disc incomplet
        return False
    # temes sense compositor (un silenci o una pista sense títol no en tenen: no fan el disc incomplet per sempre)
    return any(len(t) > 2 and not t[2] and not _SENSE_AUTOR.match(str(t[1] or '')) for t in d.get('temes', []))


def resum():
    discs = llegeix('discs.json', [])
    fets = sum(1 for d in discs if d.get('proc'))
    complets = sum(1 for d in discs if not incomplet(d))
    return f'{fets}/{len(discs)} repassats · {complets} complets del tot'


def clau_rec(s):
    """La mateixa clau que fa servir la pàgina per comparar noms (tok2)."""
    import unicodedata
    s = unicodedata.normalize('NFD', str(s or '').lower())
    s = ''.join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r'^the\s+|,\s*the$', '', s)
    return re.sub(r'[^a-z0-9]', '', s)


def nom_cerca(nom):
    """«Afghan Whigs, The» -> «The Afghan Whigs» per buscar-lo a Last.fm."""
    m = re.match(r'^(.*),\s*(the|los|las|el|la|les)$', str(nom or '').strip(), re.I)
    return f'{m.group(2)} {m.group(1)}' if m else str(nom or '').strip()


def perfil_lastfm(maxim=600):
    """Etiquetes d'estil i oients de Last.fm: primer dels teus artistes (per fer el teu perfil musical)
    i després dels artistes recomanats (per saber quant s'hi assemblen i si són molt coneguts)."""
    if not LFM:
        log('Perfil musical: falta la clau de Last.fm')
        return 0
    lf = llegeix('lastfm.json', {})
    fa1any = (datetime.date.today() - datetime.timedelta(days=365)).isoformat()
    meus = llegeix('artistes.json', {})
    amb_discs = {str(d.get('artista')) for d in llegeix('discs.json', [])}
    noms = {}
    for k, v in meus.items():
        if k in amb_discs:
            noms.setdefault(clau_rec(v), v)
    for r in llegeix('recs.json', {}).values():
        for x in (r or {}).get('artistes', []):
            noms.setdefault(clau_rec(x.get('nom')), x.get('nom'))
        for x in (r or {}).get('discos', []):
            noms.setdefault(clau_rec(x.get('artista')), x.get('artista'))
    falten = [(k, v) for k, v in noms.items() if k and (k not in lf or lf[k].get('d', '') < fa1any)][:maxim]
    if falten:
        log(f'Perfil musical: consultant {len(falten)} artistes a Last.fm')
    fets = 0
    for k, nom in falten:
        try:
            x = fonts.lastfm_info(nom_cerca(nom), LFM)
        except Exception:
            x = None
        lf[k] = dict(x or {'o': None, 't': []}, d=AVUI)
        fets += 1
        if fets % 100 == 0:
            desa('lastfm.json', lf)
    if fets:
        desa('lastfm.json', lf)
        log(f'Perfil musical: {fets} artistes actualitzats')
    return fets


def marca_dobles():
    """Un sol cop: els discos amb números de pista repetits i sense CD (discos dobles com «The Fragile») es tornen
    a completar, perquè Discogs o MusicBrainz diguin de quin CD és cada tema."""
    fetes = llegeix('migracions.json', {})
    if fetes.get('discs_dobles'):
        return
    with comu.BLOC:
        discs = llegeix('discs.json', [])
        n = 0
        for d in discs:
            t = d.get('temes') or []
            nums_ = [str(x[0]).strip() for x in t if x and str(x[0]).strip()]
            if len(nums_) != len(set(nums_)) and not any(len(x) > 3 and str(x[3]).strip() for x in t):
                d['reintenta'] = True
                n += 1
        if n:
            desa('discs.json', discs)
    fetes['discs_dobles'] = AVUI
    desa('migracions.json', fetes)
    log(f'Discos dobles: {n} discos es tornaran a completar per saber de quin CD és cada tema')


def repara_guionet():
    """Un sol cop (07/12/2026, cas «Lo - 2003 - Lo-Pro»): fitxes de carpetes noves on el programa havia partit pel
    guionet el nom d'un grup que en porta («Lo-Pro» -> artista «Lo»). Sense consultar res: només els discos amb Discogs
    on l'enllaç de Discogs no diu «Artista-Títol» de la fitxa i la carpeta porta l'artista de la fitxa enganxat a un
    guionet («Lo-P…»). Es tornen a completar (`reintenta`) i la regla de `completa()` hi posa l'artista de Discogs."""
    fetes = llegeix('migracions.json', {})
    if fetes.get('repara_guionet'):
        return
    with comu.BLOC:
        discs = llegeix('discs.json', [])
        artistes = llegeix('artistes.json', {})
        n = 0
        for d in discs:
            dg = (d.get('fonts') or {}).get('Discogs') or ''
            art = artistes.get(str(d.get('artista')), '')
            m = re.search(r'/release/\d+-([^/?#]+)', dg)
            if not (m and art and str(d.get('id', '')).startswith('nas') and 'titol' in (d.get('auto') or [])):
                continue
            slug = N(m.group(1))
            if slug == N(art + ' ' + d.get('titol', '')) or not slug.startswith(N(art)):
                continue
            if re.search(r'(?<!\w)' + re.escape(art) + r'[-–—]\w', d.get('carpeta') or '', re.I):
                d['reintenta'] = True
                n += 1
        if n:
            desa('discs.json', discs)
    fetes['repara_guionet'] = AVUI
    desa('migracions.json', fetes)
    log(f'Grups amb guionet al nom: {n} discos es tornaran a completar per arreglar-ne l\'artista')


def rellegeix_ajuntades():
    """Un sol cop (09/12/2026): les fitxes de les carpetes ajuntades el 08-09/12 (abans de `rellegeix`) tornen a llegir
    els temes dels arxius. Les carpetes es treuen dels registres `duplicats_moguts_*.txt` («tema que faltava … -> C»)."""
    fetes = llegeix('migracions.json', {})
    if fetes.get('rellegeix_ajuntades'):
        return
    cs = set()
    for f in glob.glob(os.path.join(comu.DADES, 'duplicats_moguts_*.txt')):
        try:
            with open(f, encoding='utf-8') as r:
                for l in r:
                    p = l.rstrip('\n').split('\t')
                    if len(p) >= 4 and p[1] == 'tema que faltava' and p[3].startswith('-> '):
                        cs.add(p[3][3:])
        except OSError:
            pass
    n = 0
    with comu.BLOC:
        discs = llegeix('discs.json', [])
        for d in discs:
            if d.get('carpeta') in cs:
                marca_rellegeix(d)
                n += bool(d.get('rellegeix'))
        if n:
            desa('discs.json', discs)
    fetes['rellegeix_ajuntades'] = AVUI
    desa('migracions.json', fetes)
    log(f'Carpetes ajuntades: {n} fitxes tornaran a llegir els temes dels arxius')


def titols_grup_featuring():
    """Un sol cop (09/12/2026, «Levee Walkers Featuring Jaz Coleman»): discos identificats amb una edició de Discogs
    que té el nom del grup per títol. Si el títol el va posar el programa i la versió principal en té un altre
    («Freedom Song / Tears For The West»), passa a aquest (`DG.release()` ja el dona) i la carpeta es reanomena."""
    fetes = llegeix('migracions.json', {})
    if fetes.get('titols_grup_featuring'):
        return
    discs = llegeix('discs.json', [])
    artistes = llegeix('artistes.json', {})
    canvis = {}
    for d in discs:
        art = artistes.get(str(d.get('artista')), '')
        m = re.search(r'/release/(\d+)', (d.get('fonts') or {}).get('Discogs') or '')
        if not (m and art and 'titol' in (d.get('auto') or [])):
            continue
        if not re.match(r'^\s*' + re.escape(art) + r'\s*(?:$|(?:feat(?:uring)?\.?|ft\.)\s)', d.get('titol') or '', re.I):
            continue
        try:
            nou = (DG.release(m.group(1)) or {}).get('titol') or ''
        except Exception:
            nou = ''
        if nou and N(nou) != N(d.get('titol')):
            canvis[d['id']] = (art, nou)
    if canvis:
        with comu.BLOC:
            frescos = llegeix('discs.json', [])
            for d in frescos:
                if d.get('id') in canvis:
                    art, nou = canvis[d['id']]
                    corregeix_titol(d, nou, art)
                    d.pop('fmt_m', None)
            desa('discs.json', frescos)
    fetes['titols_grup_featuring'] = AVUI
    desa('migracions.json', fetes)
    log(f'Títols amb el nom del grup: {len(canvis)} discos amb el títol de la versió principal de Discogs')


def artistes_minuscules():
    """Un sol cop (09/12/2026, «almighty, the»): els noms d'artista tot en minúscules (copiats del nom de la carpeta)
    passen al de Discogs d'un dels seus discos, si Discogs l'escriu amb majúscules (`nom_minuscules()`); les carpetes
    les arregla el guardià del format."""
    fetes = llegeix('migracions.json', {})
    if fetes.get('artistes_minuscules'):
        return
    discs = llegeix('discs.json', [])
    artistes = llegeix('artistes.json', {})
    canviats = set()
    for k, v in list(artistes.items()):
        if v != v.lower() or not re.search(r'[a-z]', v):
            continue
        for d in discs:
            m = re.search(r'/release/(\d+)', (d.get('fonts') or {}).get('Discogs') or '')
            if str(d.get('artista')) != k or not m:
                continue
            try:
                nom = (DG.release(m.group(1)) or {}).get('artista') or ''
            except Exception:
                nom = ''
            if nom and comu.mateix_artista(v, nom):
                nom_minuscules(v, nom, artistes, k)
                if artistes[k] != v:
                    log(f'  Artista en minúscules: «{v}» -> «{artistes[k]}» (Discogs)')
                    canviats.add(k)
            break
    n = len(canviats)
    if n:
        with comu.BLOC:
            frescos = llegeix('discs.json', [])
            for x in frescos:
                if str(x.get('artista')) in canviats:
                    x.pop('fmt_m', None)        # els arxius es tornen a formatar amb el nom bo
            desa('discs.json', frescos)
    fetes['artistes_minuscules'] = AVUI
    desa('migracions.json', fetes)
    log(f'Artistes en minúscules: {n} noms arreglats amb Discogs')


def reintenta_fallats():
    """Un sol cop (07/12/2026): els discos completats des de l'1/12 sense MusicBrainz i amb dades que falten
    (caràtula, compositors o intèrprets) es tornen a completar. Aquells dies MusicBrainz deia 503 sovint i el programa
    encara no apuntava quines fonts no havien respost (cas «Furiosity» de Monster Truck)."""
    fetes = llegeix('migracions.json', {})
    if fetes.get('reintenta_fallats'):
        return
    with comu.BLOC:
        discs = llegeix('discs.json', [])
        n = 0
        for d in discs:
            if (d.get('proc') or '') < '2026-12-01' or not d.get('fonts') or 'MusicBrainz' in d['fonts']:
                continue
            t = d.get('temes') or []
            if not d.get('caratula') or not d.get('interprets') or (t and not all(len(x) > 2 and x[2] for x in t)):
                d['reintenta'] = True
                n += 1
        if n:
            desa('discs.json', discs)
    fetes['reintenta_fallats'] = AVUI
    desa('migracions.json', fetes)
    log(f'Fonts que no responien: {n} discos completats des de l\'1/12 es tornaran a completar')


def deixa_allmusic():
    """Un sol cop (10/11/2026): AllMusic ja no es consulta, així que els discos que esperaven tornar-hi a provar
    (marca `am_error`) deixen d'esperar. Les dades que ja tenien d'AllMusic es queden igual."""
    fetes = llegeix('migracions.json', {})
    if fetes.get('allmusic_deixat'):
        return
    with comu.BLOC:
        discs = llegeix('discs.json', [])
        n = 0
        for d in discs:
            if d.pop('am_error', None) is not None:
                n += 1
        if n:
            desa('discs.json', discs)
    fetes['allmusic_deixat'] = AVUI
    desa('migracions.json', fetes)
    log(f"AllMusic: ja no es consulta; {n} discos deixen d'esperar-lo")


# Textos en castellà de les entrades antigues, en català. Només es canvien els valors que coincideixen
# exactament (sense distingir majúscules): la resta de textos que hagis escrit no es toquen.
QUALITAT_CA = {
    'buena': 'bona', 'bueno': 'bona', 'buen': 'bona', 'buens': 'bona', 'bunea': 'bona', 'bguena': 'bona',
    'media': 'mitjana', 'mala': 'dolenta', 'excelente': 'excel·lent', 'distorsionado': 'distorsionada',
    'saturado': 'saturada', 'ruidos': 'sorolls', 'sonido flojo': 'so fluix',
    'mal ripeado': 'mal ripejada', 'mal rippeado': 'mal ripejada',
}
NOTES_CA = {
    'directo': 'En directe', 'live': 'En directe', 'disco directo': 'Disc en directe',
    'disco en directo': 'Disc en directe', 'album en directo': 'Àlbum en directe',
    'acoustic': 'Acústic', 'unreleased': 'Inèdit',
    'bajando torrent': 'baixant torrent', 'se oye flojo': 'se sent fluix',
    'ultima se oye mal 21-7-14 hay q bajarlo de nuevo': "l'última se sent malament 21-7-14, cal tornar-lo a baixar",
    'libro 2001 discos': 'Llibre 2001 discos', 'bajando nuevo 320': 'baixant-ne un de nou a 320',
    'bajando nuevo a 320': 'baixant-ne un de nou a 320', '10 mal': 'la 10 malament',
    'falta tema 11': 'falta el tema 11', 'mal ripeado': 'mal ripejat', 'buscar mas discos': 'buscar més discos',
    'buscar mas pasar carlos': 'buscar-ne més, passar a Carlos',
    'distorsionado bajando otra version': 'distorsionat, baixant una altra versió', 'bajando nuevo': 'baixant-ne un de nou',
    'disco de rarezas solo en vinilo': 'Disc de rareses només en vinil',
    'la 4 mal ripeaada, bajando nuevo': 'la 4 mal ripejada, baixant-ne un de nou', 'bajando a 320': 'baixant a 320',
    'miembro de storyville': 'membre de Storyville', 'suena un poco flojo': 'sona una mica fluix',
    'descargando otro': 'baixant-ne un altre',
}


def tradueix_catala():
    """Passa al català la qualitat i les notes que encara són en castellà (també les que arribin del mòbil).
    El primer cop guarda una còpia de discs.json a dades\\copies\\catala-discs-abans.json."""
    with comu.BLOC:
        discs = llegeix('discs.json', [])
        n = 0
        for d in discs:
            for camp, dicc in (('qualitat', QUALITAT_CA), ('notes', NOTES_CA)):
                v = d.get(camp)
                nou = dicc.get(str(v).strip().lower()) if isinstance(v, str) else None
                if nou and nou != v:
                    d[camp] = nou
                    n += 1
        if n:
            copia = os.path.join(comu.COPIES, 'catala-discs-abans.json')
            if not os.path.exists(copia):
                shutil.copy2(os.path.join(comu.DADES, 'discs.json'), copia)
            desa('discs.json', discs)
            log(f'Català: {n} textos de les entrades traduïts')


NOTES_NUM = ('classificacio', 'clasamg')


def decimal(v):
    """«7,5» → «7.5»: les notes sempre amb punt decimal. Només toca els números escrits amb coma."""
    if isinstance(v, str) and re.fullmatch(r'\s*\d*,\d+\s*', v):
        return v.strip().replace(',', '.')
    return v


def normalitza_notes():
    """Posa el punt decimal a la meva nota i a la d'AllMusic (també a les que arribin del mòbil).
    El primer cop guarda una còpia de discs.json a dades\\copies\\notes-punt-discs-abans.json."""
    with comu.BLOC:
        discs = llegeix('discs.json', [])
        n = 0
        for d in discs:
            for camp in NOTES_NUM:
                nou = decimal(d.get(camp))
                if nou != d.get(camp):
                    d[camp] = nou
                    n += 1
        if n:
            copia = os.path.join(comu.COPIES, 'notes-punt-discs-abans.json')
            if not os.path.exists(copia):
                shutil.copy2(os.path.join(comu.DADES, 'discs.json'), copia)
            desa('discs.json', discs)
            log(f'Notes: {n} notes passades a punt decimal')


def unifica_estils():
    """Norma de l'Ignasi (14/11/2026): cada estil i cada gènere surt un sol cop, amb el nom més usat a les fonts
    (vegeu comu.unifica_estils_llista). Es fa a cada execució, també amb el que arriba del mòbil i dels discos nous.
    El primer cop guarda una còpia de discs.json a dades\\copies\\estils-discs-abans.json."""
    lf = llegeix('lastfm.json', {})
    with comu.BLOC:
        discs = llegeix('discs.json', [])
        n, canvis = 0, {}
        for camp in ('estil', 'genere'):
            comptats = {}
            for d in discs:
                v = d.get(camp)
                if isinstance(v, str) and v.strip():
                    comptats[v] = comptats.get(v, 0) + 1
            mapa = comu.unifica_estils_llista(list(comptats), lf, comptats)
            for d in discs:
                v = d.get(camp)
                if isinstance(v, str) and v in mapa and mapa[v] != v:
                    canvis.setdefault((camp, v, mapa[v]), 0)
                    canvis[(camp, v, mapa[v])] += 1
                    d[camp] = mapa[v]
                    n += 1
        if n:
            copia = os.path.join(comu.COPIES, 'estils-discs-abans.json')
            if not os.path.exists(copia):
                shutil.copy2(os.path.join(comu.DADES, 'discs.json'), copia)
            desa('discs.json', discs)
            for (camp, v, b), k in sorted(canvis.items()):
                log(f'  {camp.capitalize()}: «{v}» → «{b}» ({k})')
            log(f'Estils: {n} estils i gèneres escrits diferent unificats')


# ------------------------------------------------------------------ l'estil que diuen més fonts (21/11/2026)
# Norma de l'Ignasi: l'estil de cada disc és el que té més coincidències entre les fonts: AllMusic (el que ja hi ha a la
# fitxa, que ve de l'Access o d'AllMusic), Discogs, MusicBrainz, la Wikipedia (gèneres de Wikidata del disc que enllaça
# MusicBrainz) i Last.fm. No el de la primera font que es va trobar. Els noms escrits diferent ja s'ajunten a part
# (unifica_estils); aquí es tria QUIN estil és.
EST_VERSIO = 1          # quan canvia la manera de triar, es puja i tots els discos es tornen a mirar
# els gèneres amplis no són estils: mai guanyen, i un estil així a la fitxa («Rock») no es defensa amb els vots del
# gènere (MusicBrainz i Last.fm hi posen gairebé sempre «rock»)
ESTILS_AMPLIS = {'rock', 'pop', 'jazz', 'blues', 'electronic', 'electronica', 'folk', 'country', 'metal', 'punk',
                 'alternative', 'indie', 'soul', 'funk', 'reggae', 'classical', 'hiphop', 'rap', 'randb', 'rb',
                 'world', 'latin', 'music', 'instrumental', 'vocal', 'acoustic'}
_E_VOCAB = []


def estils_vocabulari(discs=None):
    """El vocabulari d'estils (etiquetes de Last.fm desades i paraules dels estils de la discoteca), un sol cop."""
    if not _E_VOCAB:
        meus = {}
        for d in discs if discs is not None else llegeix('discs.json', []):
            for w in set(re.findall(r'[a-z0-9]+', comu._sense_accents(d.get('estil') or '').lower())):
                meus[w] = meus.get(w, 0) + 1
        _E_VOCAB.append(comu.Estils(llegeix('lastfm.json', {}), meus))
    return _E_VOCAB[0]


def estils_de_la_discoteca(discs):
    out = {}
    for d in discs:
        if d.get('estil'):
            out.setdefault(N(d['estil']), d['estil'])
            out.setdefault(comu.clau_estil(d['estil']), d['estil'])
    return out


def vots_estil(d, dg=None, mb=None, wd=None, lf=None):
    """Els estils que dona cada font per a aquest disc: {font: [estils]}. L'estil que ja hi ha a la fitxa compta com a
    vot d'AllMusic/Access si no l'havia posat el programa (o d'AllMusic si el va posar amb AllMusic); si el va posar el
    programa amb Discogs o MusicBrainz, ja compta com a vot d'aquella font i no es compta dues vegades."""
    v = {}
    if d.get('estil'):
        if 'estil' not in (d.get('auto') or []):
            v['AllMusic/Access'] = [d['estil']]
        elif (d.get('fonts') or {}).get('AllMusic'):
            v['AllMusic'] = [d['estil']]
    if dg and dg.get('estils'):
        v['Discogs'] = list(dg['estils'])
    if mb and mb.get('generes'):
        v['MusicBrainz'] = list(mb['generes'])
    if wd:
        v['Wikipedia'] = list(wd)
    if lf:
        v['Last.fm'] = list(lf)[:10]
    return v


def decideix_estil(d, vots, E=None, estils_meus=None):
    """Quin estil ha de tenir el disc segons les fonts. Torna (estil nou o None si es queda el que hi ha, {estil: [fonts]}).
    - cada font vota una vegada cada estil que dona (escrit de qualsevol manera: «Alternative Rock» = «alternative rock»);
    - Last.fm només confirma estils que dona una altra font (les seves etiquetes porten soroll: «welsh», «2010»);
    - guanya l'estil amb més fonts, si n'hi ha com a mínim 2; a igualtat, el que ja hi ha a la fitxa i després el de
      Discogs; els gèneres amplis («Rock», «Pop», «Jazz»…) no guanyen mai;
    - l'estil de la fitxa només es canvia si un altre té MÉS fonts (o si a la fitxa hi ha un gènere ampli)."""
    E = E or estils_vocabulari()
    estils_meus = estils_meus or {}
    clau = lambda x: comu.clau_estil(x, E)
    k_gen = clau(d.get('genere')) if d.get('genere') else ''
    ampli = lambda k: k in ESTILS_AMPLIS or k == k_gen
    per_k, nom, ordre = {}, {}, {}
    for font, llista in vots.items():
        if font == 'Last.fm':
            continue
        for x in llista:
            k = clau(x)
            if not k:
                continue
            per_k.setdefault(k, set()).add(font)
            ordre.setdefault(k, len(ordre))
            if k not in nom or (font == 'Discogs' and nom[k][1] != 'Discogs'):
                nom[k] = (x, font)
    for x in vots.get('Last.fm') or []:
        k = clau(x)
        if k in per_k:
            per_k[k].add('Last.fm')
    nom_bo = lambda k: estils_meus.get(k) or (nom[k][0] if nom[k][1] in ('Discogs', 'AllMusic', 'AllMusic/Access')
                                               else comu._titol_estil(nom[k][0]))
    detall = {nom_bo(k): sorted(f) for k, f in sorted(per_k.items(), key=lambda kv: (-len(kv[1]), ordre[kv[0]]))[:6]}
    actual = d.get('estil') or ''
    k_act = clau(actual) if actual else ''
    cands = [k for k in per_k if not ampli(k)]
    if not cands:
        return None, detall
    millor = max(cands, key=lambda k: (len(per_k[k]), k == k_act, 'Discogs' in per_k[k], -ordre[k]))
    if len(per_k[millor]) < 2 or millor == k_act:
        return None, detall
    if actual and not ampli(k_act) and len(per_k.get(k_act, ())) >= len(per_k[millor]):
        return None, detall
    return nom_bo(millor), detall


def aplica_estil(d, nou, detall, auto=None):
    """Desa la decisió: l'estil nou (si n'hi ha), el d'abans a `estil_abans` (el primer cop) i les fonts de cada estil
    a `est_fonts`. Torna True si ha canviat l'estil."""
    d['est_v'], d['est_rev'] = EST_VERSIO, AVUI
    if detall:
        d['est_fonts'] = detall
    if not nou or nou == d.get('estil'):
        return False
    vell = d.get('estil') or ''
    d.setdefault('estil_abans', vell)
    d['estil'] = nou
    if auto is not None:
        auto.add('estil')
    else:
        d['auto'] = sorted(set(d.get('auto') or []) | {'estil'})
    fonts_nou = ', '.join((detall or {}).get(nou) or [])
    log(f"  Estil de «{d.get('titol', '')}»: «{vell}» -> «{nou}» ({fonts_nou})")
    try:
        with open(os.path.join(comu.DADES, 'estils_canviats.txt'), 'a', encoding='utf-8') as f:
            f.write(f"{AVUI}\t{d.get('id')}\t{d.get('titol', '')}\t{vell}\t{nou}\t{fonts_nou}\n")
    except OSError:
        pass
    return True


def copia_estils_abans(discs):
    """El primer cop, una còpia de l'estil de cada disc abans de triar-lo per les fonts (per poder-ho desfer)."""
    fetes = llegeix('migracions.json', {})
    if fetes.get('estils_consens'):
        return
    copia = os.path.join(comu.COPIES, 'estils-consens-abans.json')
    if not os.path.exists(copia):
        with open(copia, 'w', encoding='utf-8') as f:
            json.dump({str(d.get('id')): d.get('estil') or '' for d in discs}, f, ensure_ascii=False)
    fetes['estils_consens'] = AVUI
    desa('migracions.json', fetes)


def fonts_estil(d, nom_art, dg=None, mb=None):
    """Recull el que diuen les fonts de l'estil d'un disc. `dg`/`mb`: el que ja s'ha consultat (completa); si no, el
    disc de Discogs de la fitxa i el de MusicBrainz que ja té enllaçat. Torna els vots ({font: [estils]})."""
    if dg is None and d.get('discogs_release'):
        dg = DG.release(d['discogs_release'])
    if mb is None:
        m = re.search(r'/release-group/([0-9a-f-]{36})', str((d.get('fonts') or {}).get('MusicBrainz') or ''))
        mb = fonts.mb_grup(m.group(1)) if m else None
    wd = []
    try:
        wd = fonts.wikidata_generes((mb or {}).get('wikidata'))
    except Exception as e:
        log(f'  Wikidata: error {e!r}')
    lf = []
    try:
        lf = fonts.lastfm_etiquetes_disc(nom_cerca(nom_art), d.get('titol', ''), LFM) if nom_art and d.get('titol') else []
    except Exception as e:
        log(f'  Last.fm (etiquetes del disc): error {e!r}')
    return vots_estil(d, dg, mb, wd, lf)


def revisa_estils(n=200):
    """Cada nit, una tanda de discos: l'estil que diuen més fonts (`decideix_estil()`). Unes 4 consultes per disc
    (Discogs, que sol ser a la memòria de la mateixa nit, MusicBrainz, Wikidata i Last.fm). Si mentrestant has canviat
    l'estil d'un disc, es respecta. Un cop mirat (`est_v`), el disc no es torna a mirar fins que canviï la manera de
    triar (EST_VERSIO), així que si després el canvies a mà, es queda el teu."""
    with comu.BLOC:
        discs = llegeix('discs.json', [])
    artistes = llegeix('artistes.json', {})
    copia_estils_abans(discs)
    cua = [d for d in discs if d.get('est_v') != EST_VERSIO
           and (d.get('discogs_release') or (d.get('fonts') or {}).get('MusicBrainz'))
           and not cancons_soltes(artistes.get(str(d.get('artista')), ''), d.get('titol', ''))]
    if not cua:
        return 0
    E, estils_meus = estils_vocabulari(discs), estils_de_la_discoteca(discs)
    resultat = {}
    seguits = 0
    for d in cua:
        if len(resultat) >= n:
            break
        try:
            vots = fonts_estil(d, artistes.get(str(d.get('artista')), ''))
            seguits = 0
        except Exception as e:
            # 29/12/2026: un disc on una font no respon no atura la tanda (abans el primer error de MusicBrainz
            # deixava els 200 discos de la nit sense mirar); aquell disc queda per a un altre dia
            seguits += 1
            if seguits >= 8:
                log(f'  Estils: 8 errors seguits ({e!r}); la resta es mirarà un altre dia')
                break
            if isinstance(e, fonts.MBEnPausa) and 0 < fonts.mb_pausa() <= 60:
                time.sleep(fonts.mb_pausa() + 1)
            continue
        resultat[d['id']] = (d.get('estil'), *decideix_estil(d, vots, E, estils_meus))
    canviats = 0
    with comu.BLOC:
        discs = llegeix('discs.json', [])
        for d in discs:
            if d.get('id') in resultat:
                abans, nou, detall = resultat[d['id']]
                if d.get('estil') != abans:
                    continue                # l'has canviat mentrestant: mana el teu
                canviats += aplica_estil(d, nou, detall)
        desa('discs.json', discs)
    log(f'Estils per coincidència de fonts: {len(resultat)} discos mirats, {canviats} canviats')
    return len(resultat)


REINTENTS_FONT = 4      # quantes vegades es torna a provar sol un disc on alguna font no ha respost


def tanda(mode, n, id_=None):
    artistes = llegeix('artistes.json', {})
    discs = llegeix('discs.json', [])
    # un estil de Discogs o MusicBrainz escrit diferent («Pop-Rock», «Blues-Rock») agafa el nom que ja fas servir
    estils_meus = {}
    for d in discs:
        if d.get('estil'):
            estils_meus.setdefault(N(d['estil']), d['estil'])
            estils_meus.setdefault(comu.clau_estil(d['estil']), d['estil'])
    if mode == 'disc':
        cua = [d for d in discs if str(d.get('id')) == str(id_)]
    else:
        fa7 = (datetime.date.today() - datetime.timedelta(days=7)).isoformat()
        pend = [d for d in discs if d.get('reintenta') or (d.get('estat') == 'pendent' and (not d.get('proc') or d['proc'] < fa7))
                or (d.get('font_fallada') and (d.get('fall_proper') or AVUI) <= AVUI)]
        pend.sort(key=lambda d: d.get('proc') or '')
        if mode == 'pendents':
            cua = pend
        elif mode == 'nous':
            # «Busca discos nous al NAS» i el vigilant: només els discos que s'acaben de llegir (fitxes noves que no
            # s'han completat mai) i els que s'acaben de substituir; la resta de pendents, a la tasca diària
            cua = [d for d in discs if d.get('completa_ara') or (d.get('estat') == 'pendent' and not d.get('proc'))]
        else:
            # 1r pendents, 2n tota la resta de la biblioteca que encara no s'ha repassat mai,
            # 3r els que es van repassar fa més de 90 dies i encara els falta alguna dada
            fa90 = (datetime.date.today() - datetime.timedelta(days=90)).isoformat()
            mai = [d for d in discs if d.get('estat') != 'pendent' and not d.get('proc') and not d.get('reintenta')]
            falten = [d for d in discs if d.get('estat') != 'pendent' and d.get('proc') and d['proc'] < fa90 and incomplet(d)]
            falten.sort(key=lambda d: d['proc'])
            # discos ja repassats que es van quedar sense bitrate: es tornen a provar un cop
            sense_br = [d for d in discs if d.get('carpeta') and (not d.get('bitrate') and d.get('proc') or d.get('bitrate') == 'VBR')
                        and (d.get('br') or 0) < 3 and d.get('estat') != 'pendent']
            # discos ja repassats als quals falten compositors: un cop més amb la manera nova de buscar-los
            # (crèdits generals i altres edicions de Discogs, memòria de MusicBrainz), sense esperar els 90 dies
            comp = [d for d in discs if d.get('estat') != 'pendent' and d.get('proc') and d.get('comp_v') != COMP_VERSIO
                    and incomplet(d) and not d.get('font_fallada')]
            ja = {id(x) for x in pend + sense_br}
            cua = pend + sense_br + mai + [d for d in falten if id(d) not in ja]
            ja = {id(x) for x in cua}
            cua += [d for d in comp if id(d) not in ja]
    total = min(n, len(cua))
    log(f'Tanda «{mode}»: {total} discos')
    fets, compte = 0, {'dg': 0, 'mb': 0}
    desador = Desador()
    repetir = []        # discos on alguna font no ha respost: es tornen a provar al final d'aquesta mateixa tanda

    def fes(d, i, total, segona=False):
        nonlocal fets
        nom = f"{artistes.get(str(d['artista']), '?')} - {d.get('titol', '')}"
        estat(f"{'Segona passada · ' if segona else ''}{i}/{total} · {nom}")
        abans = json.loads(json.dumps(d))
        try:
            d.pop('reintenta', None)
            d.pop('completa_ara', None)
            canvis, am, dg, mb = completa(d, artistes, estils_meus)
            ff = d.get('font_fallada') or []
            pausa = d.pop('_mb_pausa', False)
            ap = 'Apple Music' in (d.get('fonts') or {}) and not d.get('estat')
            log(f"  {nom}: {', '.join(canvis) or 'res de nou'} (Discogs {'sí' if dg else 'no'}"
                f", MusicBrainz {'sí' if mb else 'no'}{'; no han respost: ' + ', '.join(ff) if ff else ''})")
            if not segona:
                compte['dg'] += 1 if dg else 0
                compte['mb'] += 1 if mb else 0
            if not am and not dg and not mb and not ap and not ff:
                d['no_trobat'] = AVUI
            elif am or dg or mb or ap:
                d.pop('no_trobat', None)
            fets += 1 if canvis and not segona else 0
            if ff:
                # només compta com a intent si s'ha preguntat a la font i no ha respost; si MusicBrainz estava en
                # pausa (no s'hi ha preguntat), el disc es torna a provar sense gastar intents
                # 29/12/2026: com a molt un intent per dia (la segona passada, el vigilant i els botons en gastaven
                # quatre en una tarda), i «Completa aquest disc» no en gasta cap
                if [f for f in ff if not (f == 'MusicBrainz' and pausa)] and mode != 'disc' \
                        and d.get('fall_d') != AVUI:
                    d['fall_n'] = d.get('fall_n', 0) + 1
                    d['fall_d'] = AVUI
                if d.get('fall_n', 0) <= REINTENTS_FONT:
                    d['reintenta'] = True       # si tampoc respon a la segona passada, a la propera execució
                    d.pop('fall_proper', None)
                    if not segona:
                        repetir.append(d)
                else:
                    # ja no cada dia, però tampoc aparcat 90 dies: es torna a provar sol cada setmana
                    d['fall_proper'] = (datetime.date.today() + datetime.timedelta(days=7)).isoformat()
                    log(f"  {nom}: {', '.join(ff)} no ha respost en {REINTENTS_FONT} dies; es tornarà a provar "
                        f"el {d['fall_proper']}")
            else:
                for k in ('fall_n', 'fall_d', 'fall_proper'):
                    d.pop(k, None)
        except Exception as e:
            log(f'  {nom}: ERROR {e!r}')
            d['proc'] = AVUI
            d['proc_error'] = str(e)[:200]
            # 29/12/2026 (revisió de fiabilitat): abans el disc quedava aparcat 7-90 dies; ara es torna a provar a la
            # passada següent, com quan una font no respon, com a molt REINTENTS_FONT vegades
            d['fall_n'] = d.get('fall_n', 0) + 1
            if d['fall_n'] <= REINTENTS_FONT:
                d['reintenta'] = True
            else:
                d.pop('fall_n', None)
        else:
            d.pop('proc_error', None)
        desador.afegeix(abans, d)

    try:
        i = 0
        for d in cua:
            if i >= total:
                break
            i += 1
            fes(d, i, total)
        # segona passada: els discos on una font no ha respost (MusicBrainz carregat, un error de xarxa) es tornen a
        # completar aquí mateix, perquè no quedin a mitges. Si MusicBrainz deia 503, s'espera que s'acabi la seva
        # pausa només si en queda poc (com a molt 90 s: la tanda no s'allarga); si torna a dir 503, els discos que
        # el necessiten no es repeteixen més en aquesta tanda (sense gastar intents) i queden per a la passada
        # següent. «Completa aquest disc» (mode disc) no s'espera.
        if repetir and mode != 'disc':
            cal_mb = lambda x: 'MusicBrainz' in (x.get('font_fallada') or [])
            espera = int(fonts.mb_pausa()) + 2 if any(cal_mb(x) for x in repetir) and fonts.mb_pausa() > 0 else 0
            if espera > 90:
                deixats = [x for x in repetir if cal_mb(x)]
                repetir = [x for x in repetir if not cal_mb(x)]
                log(f"Segona passada: MusicBrainz encara no respon; {len(deixats)} discos es tornaran a provar a la "
                    f"passada següent")
                espera = 0
            if repetir:
                log(f"Segona passada: {len(repetir)} discos on alguna font no ha respost"
                    f"{f' (espero {espera} s que MusicBrainz torni a respondre)' if espera else ''}")
                if espera:
                    estat(f'Espero {espera} s que MusicBrainz torni a respondre per completar {len(repetir)} discos')
                    time.sleep(espera)
                saltats = 0
                for j, d in enumerate(repetir, 1):
                    if cal_mb(d) and fonts.mb_pausa() > 0:
                        saltats += 1            # MusicBrainz ha tornat a dir 503: no es perd temps repetint-los
                        continue
                    fes(d, j, len(repetir), segona=True)
                if saltats:
                    log(f"Segona passada: MusicBrainz ha tornat a dir 503; {saltats} discos es tornaran a provar a "
                        f"la passada següent")
    finally:
        desador.desa()
    if cua:
        log(f"Fonts en aquesta tanda: Discogs {compte['dg']} discos · MusicBrainz {compte['mb']} discos (AllMusic ja no es consulta)")
    return fets


# ------------------------------------------------------------------ Discogs: col·lecció física
ALIES = {('ledzeppelin', 'untitled'): 'ledzeppeliniv', ('ledzeppelin', 'fourlights'): 'ledzeppeliniv'}


def iguals(t1, t2):
    a, b = net_titol(t1), net_titol(t2)
    if a == b:
        return True
    # sense cap parèntesi: "Excerpts From Outside (The Nathan Adler Diaries...)"
    a2, b2 = N(re.sub(r'[\(\[].*?[\)\]]', '', str(t1 or ''))), N(re.sub(r'[\(\[].*?[\)\]]', '', str(t2 or '')))
    return bool(a2) and a2 == b2


def net_titol(t):
    t = re.sub(r'\s*[\(\[][^\)\]]*(remaster\w*|deluxe|edition|edici\w*|expanded|anniversary|bonus|reissue|version|mono\b|stereo|ep\b)[^\)\]]*[\)\]]', '', str(t or ''), flags=re.I)
    return N(t)


def sincronitza_discogs():
    usuari = CFG.get('usuari_discogs', 'itutzo')
    if not DG.h:
        log('Falta la clau de Discogs a config.ini')
        return
    estat('Llegint la col·lecció de Discogs…')
    col = DG.coleccio(usuari)
    log(f'Discogs: {len(col)} edicions a la col·lecció de {usuari}')
    artistes = llegeix('artistes.json', {})
    discs = llegeix('discs.json', [])
    abans_tot = instantania(discs)
    per_art = {}
    for d in discs:
        per_art.setdefault(N(artistes.get(str(d['artista']), '')), []).append(d)
    nous, actualitzats, informe = 0, 0, []
    ed_col = {}         # edicions de la teva col·lecció per disc i suport: quin CD i quin vinil tens (14/11/2026)
    for r in col:
        b = r.get('basic_information', {})
        art = re.sub(r'\s*\(\d+\)$', '', (b.get('artists') or [{}])[0].get('name', ''))
        tit = b.get('title', '')
        fmt = ' '.join(f.get('name', '') + ' ' + ' '.join(f.get('descriptions', [])) for f in b.get('formats', [])).lower()
        sup = 'lp' if ('vinyl' in fmt or ' lp' in ' ' + fmt) else 'cd' if 'cd' in fmt else None
        if not sup:
            continue
        cands = per_art.get(N(art), [])
        if not cands:   # "Black Crowes, The" / "The Black Crowes" / "Tool (2)"
            cands = [x for k, L in per_art.items() if k and (k in N(art) or N(art) in k) and min(len(k), len(N(art))) > 3 for x in L]
        tit_cmp = ALIES.get((N(art), N(tit)), tit)
        d = next((x for x in cands if not str(x.get('id')).startswith('dg') and
                  (iguals(x.get('titol'), tit) or N(x.get('titol')) == tit_cmp)), None) or \
            next((x for x in cands if iguals(x.get('titol'), tit)), None)
        if not d and cands:
            m = max(cands, key=lambda x: SequenceMatcher(None, net_titol(x.get('titol')), net_titol(tit)).ratio())
            if SequenceMatcher(None, net_titol(m.get('titol')), net_titol(tit)).ratio() > 0.8:
                d = m
        seg = ', '.join(dict.fromkeys(re.sub(r'\s*\(\d+\)$', '', l['name']) for l in b.get('labels', [])))
        cat = ', '.join(dict.fromkeys(l.get('catno', '') for l in b.get('labels', []) if l.get('catno') and l.get('catno') != 'none'))
        dup = next((x for x in discs if str(x.get('id')) == f"dg{b.get('id')}"), None)
        if d and dup and d is not dup and dup.get('estat') == 'pendent' and not dup.get('updatedAt'):
            discs.remove(dup)           # duplicat creat abans: el fusionem amb el teu disc
            per_art.get(N(art), []).remove(dup) if dup in per_art.get(N(art), []) else None
            informe.append(f"FUSIONAT {art} - {tit}")
        if d:
            desc = [x for f in b.get('formats', []) for x in (f.get('descriptions') or []) if x not in ('Album', 'LP', 'Stereo')]
            e = {'dg': b.get('id'), 'any': str(b.get('year') or '') if b.get('year') else '', 'segell': seg, 'catno': cat,
                 'format': ', '.join(dict.fromkeys(desc))}
            llista = ed_col.setdefault(str(d['id']), {}).setdefault(sup, [])
            if not any(x['dg'] == e['dg'] for x in llista):
                llista.append({k: v for k, v in e.items() if v})
            canvi = afegeix_suport(d, sup)
            if not d.get('discogs_release'):
                d['discogs_release'] = b.get('id'); canvi = True
            for k, v in (('segell', seg), ('catno', cat)):
                if v and not d.get(k):
                    d[k] = v; canvi = True
                    d['auto'] = sorted(set(d.get('auto', [])) | {k})
            if canvi:
                d['auto'] = sorted(set(d.get('auto', [])) | {'suport'})
                actualitzats += 1
                informe.append(f"MARCAT {sup.upper():3} {art} - {tit}  ->  {artistes.get(str(d['artista']))} - {d.get('titol')}")
        else:
            d = {'id': f"dg{b.get('id')}", 'artista': id_artista(art, artistes), 'titol': tit, 'suport': sup,
                 'any': str(b.get('year') or '') or None, 'discogs_release': b.get('id'), 'estat': 'pendent',
                 'data': (r.get('date_added') or AVUI)[:10], 'temes': [], 'interprets': [], 'segell': seg, 'catno': cat,
                 'auto': ['titol', 'suport', 'segell', 'catno']}
            if any(str(x.get('id')) == d['id'] for x in discs):
                continue
            d = {k: v for k, v in d.items() if v not in (None, '')}
            discs.append(d)
            per_art.setdefault(N(art), []).append(d)
            nous += 1
            informe.append(f"NOU    {sup.upper():3} {art} - {tit}  (no estava al catàleg: creat com a pendent)")
    if col:
        # els temes de cada edició (poden ser diferents: bonus, cares del vinil...), perquè la fitxa els mostri per
        # format; es guarden els que ja hi havia i se'n baixen com a molt `edicions_temes_per_nit` de nous per execució
        vells = {x.get('dg'): x.get('temes') for d in discs for L in (d.get('edicions') or {}).values() for x in L if x.get('temes')}
        falten = int(CFG.get('edicions_temes_per_nit', 150) or 150)
        for d in discs:
            if str(d.get('id')) in ed_col:
                for L in ed_col[str(d['id'])].values():
                    for e in L:
                        if vells.get(e['dg']):
                            e['temes'] = vells[e['dg']]
                        elif falten > 0:
                            falten -= 1
                            try:
                                rel = DG.release(e['dg'])
                                if rel and rel.get('temes'):
                                    e['temes'] = [[t.get('n', ''), t.get('titol', '')] for t in rel['temes']]
                            except Exception as ex:
                                log(f'  Discogs: error llegint els temes de l\'edició {e["dg"]}: {ex!r}')
                                falten = 0
                d['edicions'] = ed_col[str(d['id'])]
            else:
                d['edicions'] = {}   # mirat: no és a la col·lecció (la fitxa ho distingeix de «encara per mirar»)
    desa_fusionant(discs, abans_tot)
    with open(os.path.join(comu.DADES, 'discogs_informe.txt'), 'w', encoding='utf-8') as f:
        f.write(f'Sincronització amb Discogs {datetime.datetime.now():%d/%m/%Y %H:%M}\n\n' + '\n'.join(sorted(informe)))
    log(f'Discogs: {actualitzats} discos marcats com a CD/vinil, {nous} discos nous (pendents). Detall a dades\\discogs_informe.txt')


# ------------------------------------------------------------------ NAS: només noms, no descarrega res
EXT = {'.mp3': 'mp3', '.flac': 'flac', '.m4a': 'aac', '.wma': 'wma', '.wav': 'wav', '.ogg': 'ogg', '.ape': 'ape'}


# número de pista dins del nom de l'arxiu: «Artista - Disc - 03 - Títol», «03. Títol», «12 Títol»
PISTA = (re.compile(r'.*\s[-–—]\s*(\d{1,3})\s*(?:[-–—]|\.(?!\d))\s*(\S.*)$'),
         re.compile(r'^(\d{1,3})\s*(?:[-–—]|\.(?!\d))\s*(\S.*)$'),
         re.compile(r'^[\(\[](\d{1,3})[\)\]]\s*(?:[-–—.]\s*)?(\S.*)$'),      # «(01) [California Breed] The Way»
         re.compile(r'^(?:.*\s[-–—]\s*)?(\d{1,3})\s+(\S.*)$'),
         # «pod; Levee Walkers-12-Freedom Song»: el número entre guionets enganxats, darrere d'un nom amb espais
         # (08/12/2026); «Blink-182-…» i «Catch-22-Live» no
         re.compile(r'^[^\d\s][^-–—]*\s[^-–—]*[^\W\d_][-–—](\d{1,2}|0\d{2})[-–—]\s*(\S.*)$'))


# «01-10 Austin Hanks - Savior Self», «2-03 Títol»: disc i pista davant (abans es llegia la pista 1 per a tots; 08/12/2026)
DISC_PISTA = re.compile(r'^(\d{1,2})[-.](\d{2,3})\s+(?:[-–—.]\s*)?(\S.*)$')


def disc_pista(nom):
    """El número de disc d'un nom «01-10 Títol» (1, 2…) o None."""
    m = DISC_PISTA.match(comu.sep_guions_baixos(nom))
    return int(m.group(1)) if m and 1 <= int(m.group(1)) <= 20 else None


# marca de número de pista davant del nom: «# 01 Dogfood Sandwich», «#07 - …», «Track 03 - …», «Pista 12 …», «Nº 4. …»
# (17/12/2026, carpeta «On The Turn» de Loveslug). Només si el número té 2 o 3 xifres o porta separador, perquè «#1 Crush»
# o «#9 Dream» (títols de cançó) es quedin igual.
MARCA_PISTA = re.compile(r'^\s*(?:#|№|N[º°]\.?|No\.|Track|Pista|Tr\.)\s*(\d{1,3})\s*([-–—.:)]?)\s*(\S.*)$', re.I)


def num_titol(nom):
    nom = comu.sep_guions_baixos(nom)     # «Sponge_Recuerda Tu Muerte_01_Beef Relief» (05/12/2026)
    m = MARCA_PISTA.match(nom)
    if m and (len(m.group(1)) >= 2 or m.group(2)):
        return m.group(1).lstrip('0') or '0', m.group(3).strip()
    m = DISC_PISTA.match(nom)
    if m and 1 <= int(m.group(1)) <= 20:
        return m.group(2).lstrip('0') or '0', m.group(3).strip()
    for r in PISTA:
        m = r.match(nom)
        if m:
            return m.group(1).lstrip('0') or '0', m.group(2).strip()
    return '', nom


# si un tema és a la carpeta en dos formats, el títol de la fitxa és el de l'arxiu de més qualitat
ORDRE_FORMAT = {'.flac': 0, '.ape': 1, '.wav': 2, '.m4a': 3, '.mp3': 4, '.ogg': 5, '.wma': 6}


def temes_de_noms(arxius):
    out = []
    dps = {disc_pista(os.path.splitext(a)[0]) for _, a in arxius}
    multi = len({s for s, _ in arxius}) > 1 or any(re.search(r'- (?:CD|Disc) ?\d+ -', a) for _, a in arxius) \
        or len(dps - {None}) > 1
    for sub, a in arxius:
        nom, ext = os.path.splitext(a)
        nom = comu.sense_conflicte(nom)
        cd = re.search(r'(?:CD|Disc)\s*(\d+)', sub + ' ' + nom, re.I)
        ncd = cd.group(1) if cd else (str(disc_pista(nom)) if disc_pista(nom) else '')
        num, tit = num_titol(nom)
        clau = (sub, int(ncd) if ncd else 0, int(num) if num else 10 ** 4, a.lower())
        out.append((clau, ext.lower(), [num, tit, '', ('CD' + ncd) if (multi and ncd) else '', 0, 0]))
    # el mateix tema en dos formats («01 - Try.flac» i «01 - Try.mp3»: mateixa subcarpeta, CD i número, un arxiu de
    # cada format) és un sol tema a la fitxa, amb el títol de l'arxiu de més qualitat
    grups = {}
    for x in out:
        if x[2][0]:
            grups.setdefault(x[0][:3], []).append(x)
    fora = set()
    for g in grups.values():
        exts = [x[1] for x in g]
        if len(g) > 1 and len(set(exts)) == len(exts):
            bo = min(g, key=lambda x: ORDRE_FORMAT.get(x[1], 9))
            fora |= {id(x) for x in g if x is not bo}
    return [t for c, _, t in sorted((x for x in out if id(x) not in fora), key=lambda x: x[0])]   # per número de pista


def arxius_de(ruta):
    """Només els noms dels arxius de música (no obre ni descarrega res)."""
    arxius = []
    for root, _, files in os.walk(ruta):
        sub = os.path.relpath(root, ruta)
        arxius += [('' if sub == '.' else sub, f) for f in files if os.path.splitext(f)[1].lower() in EXT]
    return arxius


def firma_temes(temes):
    return '|'.join(f'{t[0]}.{t[1]}' for t in temes)


def relleeix_temes(d, ruta, mtime):
    """Els temes que es van treure dels noms dels arxius es tornen a llegir si has canviat els arxius.
    Si els has corregit a la Discoteca (la firma ja no coincideix), no es toquen."""
    d['nas_m'] = mtime
    nous = temes_de_noms(arxius_de(ruta))
    if not nous:
        return False
    vells = [destacat(t) for t in d.get('temes', [])]
    for t in nous:      # conserva el compositor i les marques de cada tema
        o = max(vells, key=lambda v: sim(v[1], t[1]), default=None)
        if o and sim(o[1], t[1]) <= 0.75:
            o = next((v for v in vells if v[0] and v[0] == t[0] and v[3] == t[3]), None)
        if o:
            t[2], t[4], t[5] = o[2], o[4], o[5]
            if o[6]:
                t.append(o[6])
    canvia = firma_temes(nous) != firma_temes(vells)
    d['temes'] = nous
    d['nas_t'] = firma_temes(nous)
    return canvia


def nums(t):
    return re.findall(r'\d+', NT(t))


def mateix_disc(a1, t1, a2, t2):
    """El mateix disc escrit diferent («Doyle Bramhall ll» / «Doyle Bramhall II»), però no «Use Your Illusion I» i «II»."""
    if nums(t1) != nums(t2):
        return False
    ta, tb = net_titol(t1), net_titol(t2)
    if not ta or not tb:
        # títols fets només de signes («****» dels Greenhornes): han de ser idèntics i del mateix artista
        return not ta and not tb and N(a1) == N(a2) and str(t1 or '').strip() == str(t2 or '').strip() != ''

    if N(a1) == N(a2):
        return ta == tb or (len(ta) > 6 and SequenceMatcher(None, ta, tb).ratio() > 0.92)
    return sim(a1, a2) > 0.85 and (ta == tb or SequenceMatcher(None, ta, tb).ratio() > 0.9)


def mateix_contingut(a1, d1, a2, d2):
    """El mateix disc amb un títol del tot diferent: a l'Access hi havia «Better Than Ezra» (el nom del grup) i la
    carpeta del NAS diu «Before The Robots». Mateix artista (o un nom que comença amb l'altre), mateix any, exactament els mateixos temes (5 o més)
    i només una de les dues entrades té carpeta al NAS: si totes dues en tenen, són dos discos diferents
    (encara que un tingui els temes mal copiats) i no es toquen."""
    n1, n2 = N(a1), N(a2)
    # el mateix artista, o un nom que comença amb l'altre: «Astroqueen» / «Astroqueen Vs Buffalo» (un disc compartit)
    if not n1 or not n2 or not (n1 == n2 or (min(len(n1), len(n2)) >= 4 and (n1.startswith(n2) or n2.startswith(n1)))):
        return False
    if not str(d1.get('any') or '').strip() or str(d1.get('any')).strip() != str(d2.get('any') or '').strip():
        return False
    if d1.get('carpeta') and d2.get('carpeta'):
        return False
    t1, t2 = d1.get('temes') or [], d2.get('temes') or []
    if len(t1) < 5 or len(t1) != len(t2):
        return False
    return all(len(x) > 1 and len(y) > 1 and N(x[1]) and (N(x[1]) == N(y[1]) or sim(x[1], y[1]) > 0.85)
               for x, y in zip(t1, t2))


CAMPS_MEUS = ('classificacio', 'notes', 'barcode', 'catno', 'segell', 'edicio', 'any', 'genere', 'estil', 'clasamg',
              'bitrate', 'qualitat', 'usuari', 'discogs_release', 'discogs_master', 'temes', 'interprets')


def elimina_duplicats():
    """Deixa una sola entrada per disc: la que ha trobat més fonts d'internet i té més dades.
    Res del que has escrit tu es perd: passa a l'entrada que es queda."""
    import shutil
    arrel = CFG.get('carpeta_musica', r'C:\SynologyMusic\Mi Musica')
    try:
        al_nas = {e.name for e in os.scandir(arrel) if e.is_dir()}
    except OSError:
        al_nas = set()
    with comu.BLOC:
        artistes = llegeix('artistes.json', {})
        discs = llegeix('discs.json', [])
        nom = lambda d: artistes.get(str(d.get('artista')), '')
        pare = list(range(len(discs)))
        def arrel_de(x):
            while pare[x] != x:
                pare[x] = pare[pare[x]]
                x = pare[x]
            return x
        # per anar ràpid només es comparen discos que comencen igual (títol o artista)
        blocs = {}
        for i, d in enumerate(discs):
            blocs.setdefault('t' + net_titol(d.get('titol'))[:4], []).append(i)
            blocs.setdefault('a' + N(nom(d))[:4], []).append(i)
            # i pel primer tema (net): la fitxa vella d'una carpeta reanomenada pot tenir l'artista i el títol del tot diferents
            tn = comu.temes_nets([t[1] for t in d.get('temes') or [] if len(t) > 1])[0]
            if tn and d.get('carpeta'):
                blocs.setdefault('p' + comu.TT(tn[0])[:12], []).append(i)
        for L in blocs.values():
            for x in range(len(L)):
                for y in range(x + 1, len(L)):
                    a, b = discs[L[x]], discs[L[y]]
                    if arrel_de(L[x]) != arrel_de(L[y]) and (mateix_disc(nom(a), a.get('titol'), nom(b), b.get('titol'))
                                                           or mateix_contingut(nom(a), a, nom(b), b)
                                                           or carpeta_moguda(a, b, al_nas)) and not discs_diferents(a, b, al_nas):
                        pare[arrel_de(L[x])] = arrel_de(L[y])
        grups = {}
        for i, d in enumerate(discs):
            grups.setdefault(arrel_de(i), []).append(d)
        grups = [g for g in grups.values() if len(g) > 1]
        if not grups:
            return 0

        def punts(d):
            return (len(d.get('fonts') or {}) * 10 + sum(1 for c in CLAUS if d.get(c))
                    + (5 if d.get('carpeta') in al_nas else 0) + (3 if d.get('classificacio') else 0)
                    - (8 if d.get('no_trobat') else 0))
        fora, informe, repetides = set(), [], []
        for g in grups:
            g.sort(key=punts, reverse=True)
            w = g[0]
            noms_abans = [f"«{nom(x)} - {x.get('titol', '')}»" for x in g]
            for x in g[1:]:
                passa_estrelles(x, w)
                auto_w, auto_x = set(w.get('auto') or []), set(x.get('auto') or [])
                for c in CAMPS_MEUS:
                    if not x.get(c):
                        continue
                    # el que has escrit tu guanya al que s'ha omplert automàticament
                    if not w.get(c) or (c in auto_w and c not in auto_x):
                        w[c] = x[c]
                        if c in auto_x:
                            auto_w.add(c)
                        else:
                            auto_w.discard(c)
                if auto_w or 'auto' in w:
                    w['auto'] = sorted(auto_w)
                for s in suports(x):
                    afegeix_suport(w, s)
                if x.get('data') and (not w.get('data') or x['data'] < w['data']):
                    w['data'] = x['data']
                # els noms bons són els de la carpeta que existeix al NAS (la que has corregit)
                corregit = (x.get('carpeta') in al_nas and w.get('carpeta') not in al_nas) or \
                    (not al_nas and str(x.get('id', '')).startswith('nas') and x.get('carpeta') and x.get('carpeta') != w.get('carpeta')
                     and not str(w.get('id', '')).startswith('nas'))
                if corregit:
                    w['carpeta'], w['artista'], w['titol'] = x['carpeta'], x['artista'], x['titol']
                    if not w.get('fonts'):
                        w['reintenta'] = True
                if not w.get('caratula') and x.get('caratula'):
                    src = os.path.join(comu.CARATULES, f"{x['id']}.jpg")
                    if os.path.exists(src):
                        shutil.copy2(src, os.path.join(comu.CARATULES, f"{w['id']}.jpg"))
                        w['caratula'] = True
                        w['cv'] = int(time.time())
                if w.get('estat') == 'pendent' and x.get('estat') != 'pendent' and x.get('fonts'):
                    w.pop('estat', None)
                # dues carpetes al NAS per al mateix disc: la que no es queda no s'ha de tornar a afegir cada dia
                if x.get('carpeta') in al_nas and x['carpeta'] != w.get('carpeta'):
                    repetides.append(x['carpeta'])
                fora.add(id(x))
            informe.append(f"{' + '.join(noms_abans)}  →  queda «{nom(w)} - {w.get('titol', '')}»")
        discs = [d for d in discs if id(d) not in fora]
        # artistes que s'han quedat sense cap disc (noms mal escrits)
        usats = {str(d.get('artista')) for d in discs}
        for k in [k for k in artistes if k not in usats]:
            artistes.pop(k)
        desa('artistes.json', artistes)
        desa('discs.json', discs)
        if repetides:
            ig = llegeix('ignorats.json', {'artistes': [], 'discos': []})
            L = ig.setdefault('carpetes', [])
            L += [c for c in repetides if c not in L]
            desa('ignorats.json', ig)
            informe.append('Carpetes repetides al NAS que ja no s\'afegiran: ' + '; '.join(repetides))
    with open(os.path.join(comu.DADES, 'duplicats_informe.txt'), 'a', encoding='utf-8') as fh:
        fh.write(f"\n{datetime.datetime.now():%Y-%m-%d %H:%M}\n" + '\n'.join(informe) + '\n')
    log(f'Duplicats: {len(fora)} entrades ajuntades (detall a dades\\duplicats_informe.txt)')
    return len(fora)


def mateixos_temes(vells, nous):
    """Carpeta esborrada i creada de nou amb un altre nom («Hookah Brown» -> «Hookah Brown - 2013 - ...»):
    és el mateix disc si gairebé tots els temes de la fitxa antiga hi són."""
    v = {N(t[1]) for t in vells or [] if len(t) > 1 and N(t[1])}
    n = {N(t[1]) for t in nous or [] if len(t) > 1 and N(t[1])}
    return len(v) >= 3 and len(v & n) >= 0.8 * len(v)


def temes_equivalents(t1, t2):
    """Dues llistes de temes (de la fitxa, [n, títol, ...]) són el mateix disc encara que l'artista i el títol estiguin
    escrits de qualsevol manera: com a mínim 3 temes i el 80 % dels de cada llista són a l'altra (comparats nets,
    sense números, guions baixos ni el nom del grup davant). Norma del 13/11/2026."""
    a = comu.temes_nets([t[1] for t in t1 or [] if len(t) > 1])[0]
    b = comu.temes_nets([t[1] for t in t2 or [] if len(t) > 1])[0]
    if len(a) < 3 or len(b) < 3:
        return False
    return comu.temes_coincidents(a, b) >= 0.8 * len(a) and comu.temes_coincidents(b, a) >= 0.8 * len(b)


def carpeta_moguda(d1, d2, al_nas):
    """Fitxa vella d'una carpeta que ja no és al NAS (l'has reanomenada a mà: «[1978] Rose Tattoo - Rose Tattoo» ->
    «Rose Tattoo - Rose Tattoo») i fitxa nova de la carpeta que hi ha ara, amb els mateixos temes: són el mateix disc.
    Només si una de les dues carpetes existeix i l'altra no (dues carpetes que existeixen són dos discos)."""
    c1, c2 = d1.get('carpeta'), d2.get('carpeta')
    if len(al_nas) < 100 or not c1 or not c2 or (c1 in al_nas) == (c2 in al_nas):
        return False
    return temes_equivalents(d1.get('temes'), d2.get('temes'))


def discs_diferents(d1, d2, al_nas):
    """Dues fitxes amb el mateix artista i el mateix títol que NO són el mateix disc: totes dues tenen la seva carpeta
    al NAS i els temes són uns altres. Hi ha grups amb diversos discos que es diuen igual (The Spits en té quatre que
    es diuen «The Spits»; Weezer, Peter Gabriel...): mai s'ajunten (13/11/2026)."""
    c1, c2 = d1.get('carpeta'), d2.get('carpeta')
    if not c1 or not c2 or c1 == c2 or c1 not in al_nas or c2 not in al_nas:
        return False
    if len(d1.get('temes') or []) < 3 or len(d2.get('temes') or []) < 3:
        return False
    return not temes_equivalents(d1.get('temes'), d2.get('temes'))


# notes d'edició que algunes edicions de Discogs posen als temes i que no són del títol («(2009 Remaster)»,
# «- Remastered 2011», «(Bonus Track)», «(Album Version)», que vol dir la de sempre): no es copien a la fitxa
_NOTA_EDICIO = re.compile(r'\s*[\(\[][^\(\)\[\]]*\b(?:re-?master\w*|reissue|deluxe|expanded|anniversary|bonus(?: track)?|(?:album|lp) version)\b[^\(\)\[\]]*[\)\]]'
                          r'|\s+[-–]\s+(?:(?:19|20)\d{2}\s+)?(?:digital(?:ly)?\s+)?re-?master\w*(?:\s+(?:19|20)\d{2})?(?:\s+version)?\s*$', re.I)
_CUA_PAR = re.compile(r'(?:\s*[\(\[][^\(\)\[\]]*[\)\]])+\s*$')
_GRUP_PAR = re.compile(r'[\(\[][^\(\)\[\]]*[\)\]]')
# cometes tipogràfiques i rectes, «…» i «...», claudàtors i parèntesis: per a la fitxa són el mateix
_FORMA = str.maketrans({'’': "'", '‘': "'", '´': "'", '`': "'", '“': '"', '”': '"',
                        '„': '"', '…': '...', '[': '(', ']': ')', '{': '(', '}': ')'})
_RECTES = str.maketrans({'’': "'", '‘': "'", '´': "'", '“': '"', '”': '"', '„': '"'})


def _forma(x):
    """Com està escrit un títol, per comparar: cometes rectes, «...», claudàtors com parèntesis i «&» = «and»."""
    return re.sub(r'\s*&\s*', ' and ', str(x or '').translate(_FORMA))


def _treu_res(meu, seu):
    """True si el títol de Discogs, amb les mateixes paraules, TREU alguna cosa del teu: un signe (apòstrof, coma,
    punt, guionet, interrogant...), un article («A Million Miles» -> «Million Miles», «King Of The Kings» -> «King Of
    Kings») o un accent. Discogs també té errades («Doin'» -> «Doin», «Don't» -> «Dont», «Rock-A-Roller» -> «Rock A
    Roller»): llavors es queda el teu. Si només n'hi afegeix («Auto-Intoxication», «Makin' Sunshine», «Getting
    Thru?»), no."""
    a, b = _forma(meu), _forma(seu)
    signes = lambda x: Counter(c for c in x if not c.isalnum() and not c.isspace())
    articles = lambda x: Counter(w for w in re.findall(r'[a-z0-9]+', x.lower()) if w in ('the', 'a', 'an'))
    accents = lambda x: sum(1 for c in unicodedata.normalize('NFD', x) if unicodedata.combining(c))
    return bool(signes(a) - signes(b)) or bool(articles(a) - articles(b)) or accents(a) > accents(b)


def _fusiona(meu, seu):
    """Ajunta paraula per paraula el teu títol i el de Discogs (que s'assemblen): de cada paraula que és la mateixa es
    queda la que no perd res (si Discogs hi treu un apòstrof, un signe o un accent, la teva; si n'hi afegeix, la seva);
    les paraules amb una errada són les de Discogs («Don't Where» -> «Down Where»); el que Discogs hi afegeix
    s'afegeix («Storm» -> «The Storm», «Impossible Jam» -> «Impossible / Jam»), i el que Discogs no porta (un article,
    «(Bonus Track)») es queda. Si només canvien els espais, es queden els teus."""
    a, b = meu.split(), seu.split()
    k = lambda w: re.sub(r'[^a-z0-9]', '', unicodedata.normalize('NFD', _forma(w)).encode('ascii', 'ignore').decode().lower())
    ka, kb = [k(w) for w in a], [k(w) for w in b]
    signes = lambda x: Counter(c for c in _forma(x) if not c.isalnum() and not c.isspace())
    out = []
    for op, i1, i2, j1, j2 in SequenceMatcher(None, ka, kb, autojunk=False).get_opcodes():
        A, B = a[i1:i2], b[j1:j2]
        if op == 'equal':
            for x, y in zip(A, B):
                igual_forma = x.lower() != y.lower() and _forma(x).lower().strip() == _forma(y).lower().strip()  # «&»/«and», cometes
                out.append(x if _treu_res(x, y) or igual_forma else y)
        elif op == 'delete':
            out += A                                    # Discogs no treu res del teu
        elif op == 'insert':
            out += B                                    # el que Discogs hi afegeix
        elif ''.join(ka[i1:i2]) == ''.join(kb[j1:j2]):  # les mateixes lletres amb els espais o els signes canviats
            sa, sb = ' '.join(A), ' '.join(B)
            out += A if (_treu_res(sa, sb) or signes(sa) == signes(sb)) else B
        else:
            out += B                                    # una errada d'escriptura: la paraula de Discogs
    return ' '.join(out)


def titol_tema_bo(meu, seu):
    """El títol que ha de tenir a la fitxa un tema que s'ha aparellat amb un tema del disc de Discogs (norma general
    del 21/11/2026, «Postcards From A Young Man»), o None si s'ha de quedar com està:
    - només canvien majúscules, espais, el tipus de cometes («’»/«'»), «…»/«...», claudàtors/parèntesis o
      «&»/«and»: es queda com està;
    - números diferents («Part 1»/«Part 2»): es queda com està (són temes diferents);
    - el mateix títol amb signes diferents: el de Discogs si n'hi afegeix («Auto Intoxication» -> «Auto-Intoxication»,
      «It's Not War Just...» -> «(It's Not War) Just...»), el teu si Discogs en treu («Doin'» -> «Doin») o hi treu un
      article («A Million Miles» -> «Million Miles»);
    - Discogs hi afegeix el que va entre parèntesis al final («The Descent» -> «The Descent (Pages 1 & 2)»,
      «Hazelton Avenue» -> «Hazelton Avenue (Original Demo)»): s'hi afegeix; si el parèntesi és teu i Discogs no el
      porta («(Bonus Track)»), es queda; si tots dos en porten un de diferent, no es toca;
    - una errada d'escriptura (85 % de semblança: «Hazleton» -> «Hazelton», «Wister Time» -> «Wiser Time»): el de
      Discogs, mantenint el teu parèntesi del final si Discogs no en porta.
    Les notes d'edició de Discogs («(2009 Remaster)», «(Bonus Track)», «(Album Version)») no es copien mai, i les
    cometes tipogràfiques de Discogs passen a rectes, com a la resta de la fitxa."""
    seu = re.sub(r'\s+', ' ', _NOTA_EDICIO.sub('', str(seu or ''))).strip().translate(_RECTES)
    m = re.fullmatch(r'"([^"]+)"', seu)          # tot el títol entre cometes («"I Ain't Got No"»)
    if m:
        seu = m.group(1).strip()
    meu = str(meu or '')
    if not seu or not NT(seu):
        return None
    igual = lambda x: re.sub(r'\s+', '', _forma(x).lower())
    if igual(meu) == igual(seu):
        return None
    xifres = lambda x: re.findall(r'\d+', comu.TF(x))       # del títol, no del parèntesi del final («(Pages 1 & 2)»)
    if xifres(meu) != xifres(seu):
        return None
    if NT(meu) == NT(seu):                      # les mateixes paraules: només canvien signes, articles o majúscules
        nou = _fusiona(meu, seu)
        return None if igual(nou) == igual(meu) else nou
    cua_meu, cua_seu = _CUA_PAR.search(meu), _CUA_PAR.search(seu)
    base_meu = meu[:cua_meu.start()] if cua_meu else meu
    base_seu = seu[:cua_seu.start()] if cua_seu else seu
    cm, cs = (cua_meu.group(0) if cua_meu else ''), (cua_seu.group(0) if cua_seu else '')
    # 1. el títol sense el parèntesi del final: el mateix (signes) o una errada d'escriptura
    if NT(base_meu) == NT(base_seu) or (len(NT(base_meu)) >= 4
                                         and SequenceMatcher(None, comu.TF(meu), comu.TF(seu)).ratio() >= 0.85):
        base = _fusiona(base_meu, base_seu)
    else:
        return None
    # 2. el parèntesi del final
    if not cs or not cm:
        cua = cm or cs                          # el teu es queda; si no en tens, el de Discogs
    else:
        g_meu = [NT(g) for g in _GRUP_PAR.findall(cm)]
        g_seu = [NT(g) for g in _GRUP_PAR.findall(cs)]
        if g_meu == g_seu:                      # el mateix parèntesi escrit diferent
            cua = _fusiona(cm.strip(), cs.strip())
        elif set(g_meu) <= set(g_seu):          # Discogs hi posa més informació
            cua = cs
        else:
            return None                         # parèntesis diferents: no es toca
    nou = (base.strip() + ' ' + cua.strip()).strip()
    return None if igual(nou) == igual(meu) else nou


def corregeix_temes(d, temes_dg):
    """Norma de l'Ignasi (14/11/2026, ampliada el 21/11/2026): els títols dels temes de la fitxa queden com els del
    disc de Discogs que hi encaixa: errades d'escriptura («Wister Time» -> «Wiser Time»), signes («Auto Intoxication»
    -> «Auto-Intoxication») i el que Discogs posa entre parèntesis al final («The Descent (Pages 1 & 2)»). És una
    excepció a «no sobreescriure», com els títols dels discos. Cada tema de la fitxa es compara amb un sol tema de
    Discogs, i cada tema de Discogs és d'un sol tema de la fitxa (`comu.aparella_temes()`), així que els discos dobles
    amb els mateixos temes a cada CD (disc + maquetes) també es corregeixen. Només si el disc encaixa (el 60 % dels
    temes aparellats). Les regles de cada tema són a `titol_tema_bo()`. Es desa el canvi a `temes_corregits` i a
    dades/titols_corregits.txt; les estrelles, els compositors i la resta del tema no es toquen, i els arxius del NAS
    es tornaran a anomenar (`formata_arxius`). Torna quants."""
    temes = d.get('temes') or []
    seus = [x.get('titol') for x in temes_dg or [] if NT(x.get('titol'))]
    idx = [i for i, t in enumerate(temes) if len(t) > 1 and NT(t[1])]
    if len(idx) < 3 or len(seus) < 3 or cancons_soltes('', d.get('titol', '')):
        return 0
    parelles = comu.aparella_temes([temes[i][1] for i in idx], seus)
    if len(parelles) < TEMES_ENCAIXA * len(idx):
        return 0
    firma_abans = firma_temes(temes)
    fets = []
    for k, j in sorted(parelles.items()):
        t = temes[idx[k]]
        nou = titol_tema_bo(t[1], seus[j])
        # mai un títol que ja té un altre tema del mateix CD de la fitxa (dos «Roi (Reprise)», 29/12/2026)
        if nou and nou != t[1] and any(u is not t and len(u) > 1 and N(u[1]) == N(nou)
                                       and (u[3] if len(u) > 3 else '') == (t[3] if len(t) > 3 else '') for u in temes):
            continue
        if nou and nou != t[1]:
            # amb el CD del tema, perquè als discos dobles el mateix tema pot tenir un nom bo diferent a cada CD
            fets.append([t[1], nou] + ([str(t[3])] if len(t) > 3 and re.match(r'^CD\d+$', str(t[3])) else []))
            t[1] = nou
    if not fets:
        return 0
    d['temes_corregits'] = (d.get('temes_corregits') or []) + fets
    if d.get('nas_t') == firma_abans:
        d['nas_t'] = firma_temes(temes)
    d.pop('fmt_m', None)        # els arxius es tornaran a anomenar amb el nom bo
    log(f"  Temes corregits amb Discogs a «{d.get('titol', '')}»: " + ', '.join(f'«{a}» -> «{b}»' for a, b, *_ in fets[:5])
        + (f' i {len(fets) - 5} més' if len(fets) > 5 else ''))
    try:
        with open(os.path.join(comu.DADES, 'titols_corregits.txt'), 'a', encoding='utf-8') as f:
            for a, b, *_ in fets:
                f.write(f"{AVUI}\ttema\t{d.get('titol', '')}: {a}\t{b}\t{d.get('carpeta', '')}\n")
    except OSError:
        pass
    return len(fets)


def normalitza_numeros(temes):
    """Números de pista de l'Access o de Discogs amb el CD a dins: «101», «102»… «201» o «1-01», «CD2-03» (norma del
    21/11/2026). Passen al format de la fitxa: número del tema i, si hi ha més d'un CD, el disc a la columna `t[3]`
    («CD1», «CD2»), que la fitxa mostra «Disc 1 01». Només si TOTS els temes tenen aquest format, els CD van seguits
    (1, 2...) i dins de cada CD els números no es repeteixen; si no, no es toca res. Torna True si ha canviat."""
    if len(temes or []) < 2 or any(len(t) > 3 and str(t[3]).strip() for t in temes):
        return False
    parts = []
    for t in temes:
        n = str(t[0] if t else '').strip()
        m = re.match(r'^(?:(?:CD|Disc)\s*)?(\d{1,2})\s*[-.]\s*(\d{1,3})$', n, re.I) or re.match(r'^([1-9])(\d{2})$', n)
        if not m or int(m.group(2)) < 1:
            return False
        parts.append((int(m.group(1)), int(m.group(2))))
    discs = sorted({k for k, _ in parts})
    if discs != list(range(1, len(discs) + 1)):
        return False
    for k in discs:
        js = [j for kk, j in parts if kk == k]
        if len(js) != len(set(js)):
            return False
    for t, (k, j) in zip(temes, parts):
        while len(t) < 6:
            t.append('' if len(t) < 4 else 0)
        t[0] = str(j)
        if len(discs) > 1:
            t[3] = f'CD{k}'
    temes.sort(key=lambda t: (int(str(t[3])[2:] or 0) if str(t[3]).startswith('CD') else 0, int(t[0])))
    return True


def normalitza_numeros_tots():
    """A cada execució: els discos amb els números de pista a l'estil «101», «201» passen a «Disc 1 01»."""
    with comu.BLOC:
        discs = llegeix('discs.json', [])
        fets = []
        for d in discs:
            abans = firma_temes(d.get('temes') or [])
            netejat = False
            for t in d.get('temes') or []:      # cua de còpia de conflicte del Synology dins el títol (28/12/2026)
                if len(t) > 1 and isinstance(t[1], str) and comu.sense_conflicte(t[1]) != t[1]:
                    t[1], netejat = comu.sense_conflicte(t[1]), True
            if d.get('temes') and (normalitza_numeros(d['temes']) or netejat):
                fets.append(d)
                if d.get('nas_t') == abans:
                    d['nas_t'] = firma_temes(d['temes'])    # el format nou no vol dir que hagis canviat els temes
        if fets:
            desa('discs.json', discs)
            log(f"Números de pista i títols de conflicte: {len(fets)} discos arreglats: "
                + ', '.join(d.get('titol', '') for d in fets[:8]) + ('…' if len(fets) > 8 else ''))
    return len(fets)


def punts_edicio(meus, r):
    """Com encaixa una edició de Discogs amb els temes de la fitxa: (temes aparellats un a un menys mig punt per cada
    tema de diferència en el nombre, temes aparellats). Com més alt, millor."""
    meus = [t for t in meus or [] if NT(t)]
    s = [t['titol'] for t in (r or {}).get('temes') or [] if NT(t.get('titol'))]
    ig = comu.temes_aparellats(meus, s)
    return (ig - 0.5 * abs(len(s) - len(meus)), ig)


_VIDEO = re.compile(r'\b(DVD|Blu-?ray|VHS|Video|Laserdisc|UMD)\b', re.I)


def es_video(r):
    """Una edició en vídeo (DVD, Blu-ray, VHS) sense cap CD, vinil, casset ni arxius: no és el disc de la carpeta
    (28/12/2026, Bloc Party «Silent Alarm» enllaçat a un DVD de concerts)."""
    f = [x or '' for x in (r or {}).get('formats') or []]
    return bool(f) and all(_VIDEO.search(x) for x in f)


def millor_edicio(meus, rel, max_prova=6):
    """Norma prioritària de l'Ignasi (14/11 i 21/11/2026): l'edició de Discogs d'un disc es tria pel NOMBRE de temes i
    pels seus TÍTOLS, no pel nom. Si l'edició trobada no té els mateixos temes que la fitxa (la carpeta té el disc
    doble «Deluxe» de 24 temes i Discogs ha donat el CD senzill de 12), es miren les altres edicions del mateix disc
    (versió principal de Discogs) i es queda la que té més temes aparellats un a un i un nombre de temes més pròxim.
    Primer les edicions que encaixen amb el que es busca (més temes: Deluxe, Expanded, Box...; menys: l'àlbum normal)
    i mai les no oficials ni les promocionals abans que les altres. Com a màxim `max_prova` edicions més (les respostes
    de Discogs es guarden una hora). Torna l'edició bona (la mateixa si ja encaixava)."""
    meus = [t for t in meus or [] if NT(t)]
    if not rel or len(meus) < 3:
        return rel
    punts = lambda r: punts_edicio(meus, r)
    p0 = punts(rel) if not es_video(rel) else (-999, 0)
    n_seus = len([t for t in rel.get('temes') or [] if NT(t.get('titol'))])
    if n_seus == len(meus) and p0[1] == len(meus) and not es_video(rel):
        return rel
    mid = rel.get('master_id')
    if not mid:
        return rel
    m = (rel.get('master') or DG.api(f'/masters/{mid}') or {})
    vers = DG.versions(mid)
    mes = len(meus) > n_seus

    def pista(v):
        f = f"{v.get('format') or ''} {' '.join(v.get('major_formats') or [])}"
        p = -3 if re.search(r'Unofficial|Promo|CDr|Test Pressing', f, re.I) else 0
        p -= 5 if _VIDEO.search(f) and not re.search(r'\b(CD|Vinyl|LP|Cassette|File)\b', f) else 0
        gran = re.search(r'Deluxe|Expanded|Limited|Special|Anniversary|Box|Edition|Remaster|Reissue|Bonus', f, re.I)
        p += 2 if (mes and gran) or (not mes and not gran) else 0
        return p + (1 if re.search(r'\b(CD|File)\b', f) else 0)

    cands = sorted((v for v in vers if v.get('id') != rel.get('id')), key=lambda v: (-pista(v), str(v.get('released') or '9999')))
    millor, pm = rel, p0
    for i in dict.fromkeys([m.get('main_release')] + [v.get('id') for v in cands[:max_prova]]):
        if not i or i == rel.get('id'):
            continue
        r = DG.release(i)
        if not r or not r.get('temes') or es_video(r):
            continue
        p = punts(r)
        if p[1] >= TEMES_ENCAIXA * len(meus) and p > pm:
            millor, pm = r, p
            if p[0] >= len(meus):
                break               # tots els temes i el mateix nombre: no cal mirar-ne més
    if millor is not rel:
        if rel.get('master') and not millor.get('master'):
            millor['master'] = rel['master']
        log(f"  Discogs: edició amb els temes de la carpeta ({len(meus)} temes): {millor.get('url')} "
            f"en lloc de {rel.get('url')} ({n_seus} temes)")
    return millor


TEMES_ENCAIXA = 0.6
FALT_VERSIO = 4         # 29/12/2026: «[No Song]», «(no audio)» de Discogs són silencis, no cançons que falten.
FALT_VERSIO = 13     # 29/12/2026 14:10: pistes de vídeo d'un CD amb el mateix títol que una cançó (Mando Diao, HIM), pista 0 repetida (Whiskeytown), arxiu del mateix número amb el títol semblant (Jack Bruce, Porno For Pyros), AllMusic com a segona font. Abans 8: 29/12/2026: una carpeta amb un sol disc d'una edició de diversos discos (Gun, Deluxe). Abans 7: xerrades, «Untitled 2» i temes «[Unlisted]» no compten. Abans 6: 29/12/2026: fitxes sense enllaç a MusicBrainz: el disc es busca per artista i títol
#FALT_VERSIO = 3         # 28/12/2026: els temes extra d'una edició ampliada que la carpeta no té no són «falten».
# 27/12/2026: les cançons que falten es comparen amb els arxius de la carpeta, no amb la llista de la fitxa (fitxes de l'Access)
TCOR_VERSIO = 2         # 21/11/2026: temes aparellats un a un, signes i parèntesis de Discogs, edició pels temes


def artista_variant(art_dg, nom_art, titol_dg, titol):
    """El mateix músic escrit amb una lletra de diferència a Discogs («Sam Yaffa» / «Sami Yaffa», 27/12/2026). Per si
    sol no n'hi ha prou (Ryan/Bryan Adams són dos músics), però aquí el disc ja s'ha trobat pels temes i, a més, ha de
    tenir el mateix títol: llavors és el mateix disc. Només per enllaçar una fitxa antiga; el nom no es canvia."""
    a, b = comu.N(art_dg or ''), comu.N(nom_art or '')
    if not a or not b or len(a) < 5 or len(b) < 5:
        return False
    if SequenceMatcher(None, a, b).ratio() < 0.85:
        return False
    return comu.NT(titol_dg or '') == comu.NT(titol or '') or comu.tema_igual(titol_dg or '', titol or '')


_FARCIT = re.compile(r'^\W*untitled\s*[\(\[][^\)\]]*[\)\]]\W*$|^\W*(silence|silent( track)?|no song|no audio|empty track|untitled(\s*#?\d+)?|sin titulo|sense titol|hidden\s*track|(untitled\s+)?bonus(\s*track)?|blank(\s*track)?(\s*#?\d+)?|data track|enhanced( cd)?( content)?|\[?no title\]?)\W*$'
                     r'|\bbanter\b|[\(\[]\s*(unlisted|hidden)(\s*track)?\s*[\)\]]|\bvideo\b|\bvídeo\b|\bmaking of\b|\bdocumentary\b|\binterview\b|\bentrevista\b', re.I)


def tema_de_farciment(t):
    """Temes de Discogs que no són cançons de la carpeta: el silenci, «Untitled», els vídeos i el contingut multimèdia
    d'un CD («Making Of The "Just Because" Video» de Jane's Addiction). No compten per a «Falten cançons».
    29/12/2026 (auditoria dels discos tornats a baixar per un avís fals): tampoc les xerrades entre temes («(Alabama
    Ass Whuppin Banter)»), «Untitled 2» ni els temes que Discogs marca «[Unlisted]» / «(Hidden Track)»."""
    return bool(_FARCIT.search(unicodedata.normalize('NFKD', t or '').encode('ascii', 'ignore').decode()))


def _comenca_igual(a, b):
    """«Tales» i «Tales From The Forest Of Gnomes»: un títol és el principi de l'altre (paraules senceres, 4 lletres o
    més). Només per a «Falten cançons», que és un avís, no per identificar discos."""
    def paraules(t):
        t = unicodedata.normalize('NFKD', re.sub(r'\s*[\(\[].*$', '', t or '')).encode('ascii', 'ignore').decode().lower()
        return [w for w in re.findall(r'[a-z0-9]+', t) if w not in ('the', 'a', 'an')]
    x, y = paraules(a), paraules(b)
    if not x or not y:
        return False
    curt, llarg = (x, y) if len(x) <= len(y) else (y, x)
    return len(''.join(curt)) >= 4 and llarg[:len(curt)] == curt


_EXTRA = re.compile(r'\b(bonus|demo|live|en directe|en vivo|remix|mix|acoustic|ac[uú]stic|alternate|alternative|'
                    r'instrumental|version|versi[oó]n|take|outtake|session|edit|rehearsal|early|rough|single|b-side|'
                    r'unreleased|in[eè]dit|remaster(ed)?|mono|stereo|radio)\b', re.I)


_POS_VIDEO = re.compile(r'^\s*(video|v[ií]deo|dvd|cd-?rom|enhanced|data|multimedia|pc|rom)(?![a-z])', re.I)


def pistes_de_musica(temes, pos='n', tit='titol'):
    """Treu d'una llista de temes de Discogs el que no és cap cançó del disc (29/12/2026, falsos «Falten cançons»):
    les pistes de vídeo o multimèdia d'un CD («Video  Clean Town», Mando Diao; «Video  Pretending», HIM), que porten
    el mateix títol que la cançó, i una pista 0 o sense posició amb el mateix títol que una altra («0  Nervous
    Breakdown», Whiskeytown). Sense obrir res: només la posició i el títol."""
    temes = [t for t in temes or [] if not _POS_VIDEO.match(str(t.get(pos) or ''))]
    out = []
    for i, t in enumerate(temes):
        p = str(t.get(pos) or '').strip()
        if p in ('', '0', '00') and any(k != i and comu.NT(u.get(tit)) == comu.NT(t.get(tit)) and str(u.get(pos) or '').strip() not in ('', '0', '00')
                                        for k, u in enumerate(temes)):
            continue
        out.append(t)
    # 29/12/2026 (Lindsey Buckingham «Gift Of Screws», LP amb el CD dins: A1-B5 i CD-1 a CD-10; Vintage Trouble
    # «EP I»): la mateixa llista dues vegades seguides (els mateixos títols en el mateix ordre) és el disc un sol cop
    n2 = len(out) // 2
    if n2 >= 2 and len(out) == 2 * n2:
        k1, k2 = [comu.NT(t.get(tit)) for t in out[:n2]], [comu.NT(t.get(tit)) for t in out[n2:]]
        if k1 == k2 and all(k1) and len(set(k1)) == n2:
            out = out[:n2]
    return out


def edicio_no_encaixa(temes_c, rel):
    """L'edició de Discogs enllaçada no és el disc de la carpeta (29/12/2026: Wilco «Schmilco» enllaçat a un casset
    de rap, 0 de 12 temes; una carpeta de maquetes enllaçada al disc oficial, 1 de 16): menys de la meitat dels
    temes de la carpeta (3 o més) s'aparellen amb els de l'edició. Llavors no es pot dir que «falten cançons»."""
    meus = [t for t in temes_c or [] if NT(t) and not tema_de_farciment(t)]
    seus = [t.get('titol') for t in pistes_de_musica((rel or {}).get('temes')) if NT(t.get('titol'))]
    if len(meus) < 3 or not seus:
        return False
    meus = comu.neteja_titols_temes(meus) or meus       # «Nothin's Alright-Final» (Demolition 23): sense el soroll
    return len(comu.aparella_temes(meus, seus)) < 0.5 * len(meus)


def _titol_semblant(a, b):
    """«Hokkh Blues» / «Hckhh Blues», «A Little Sadness» / «Sadness»: el mateix tema escrit diferent. Només per a
    «Falten cançons» i només entre un arxiu i el tema de Discogs del MATEIX número de pista."""
    x, y = comu.NT(a), comu.NT(b)
    if not x or not y:
        return False
    curt, llarg = (x, y) if len(x) <= len(y) else (y, x)
    return (len(curt) >= 5 and curt in llarg) or SequenceMatcher(None, x, y).ratio() >= 0.7


def temes_originals(rel):
    """Els temes de l'edició original d'un disc: la llista de la versió principal de Discogs (`master`), que és la del
    disc tal com es va publicar, sense els temes extra de les reedicions (Deluxe, japonesa, ampliada...). Torna una
    llista de títols, o None si el disc no té versió principal (28/12/2026)."""
    if not rel or not rel.get('master_id'):
        return None
    try:
        m = rel.get('master') or DG.api(f"/masters/{rel['master_id']}") or {}
    except Exception:
        return None
    t = [x.get('title', '') for x in pistes_de_musica(fonts._pistes(m.get('tracklist') or []), 'position', 'title') if NT(x.get('title'))]
    return t or None


def _parentesi_dins(a, b):
    """«In A Moment (Remix)» i «In A Moment (Toydrum Remix)»: el mateix títol fora del parèntesi i totes les paraules
    d'un parèntesi són a l'altre. Només per a «Falten cançons»."""
    def parts(t):
        m = re.match(r'^(.*?)\s*[\(\[](.*)[\)\]]\s*$', t or '')
        return (m.group(1), set(re.findall(r'\w+', m.group(2).lower()))) if m else (t, set())
    (ta, pa), (tb, pb) = parts(a), parts(b)
    if not NT(ta) or comu.NT(ta) != comu.NT(tb) or not (pa or pb):
        return False
    curt, llarg = (pa, pb) if len(pa) <= len(pb) else (pb, pa)
    return bool(curt) and curt <= llarg


def marca_falten(d, temes_dg, base=None):
    """Norma de l'Ignasi (14/11/2026): si a la carpeta del NAS li falten cançons respecte a la llista del disc a Discogs
    («Mothership Connection» només tenia la pista 7), la fitxa ho avisa (camp `falten`: els títols que no hi són).
    Només si la carpeta té menys temes que el disc de Discogs; si té els mateixos o més, no s'avisa. Torna la llista.
    27/12/2026: es compara amb els arxius de la carpeta (no amb la llista de la fitxa de l'Access), un a un
    (`aparella_temes`: «Epistrophy» de la carpeta no val per als dos «Epistrophy» de Discogs), sense comptar el
    silenci, «Untitled» ni els vídeos, i un arxiu sense títol («10 - -.mp3») val pel tema de Discogs del seu número."""
    d['falt_rev'], d['falt_v'], d['falt_c'] = AVUI, FALT_VERSIO, d.get('carpeta')
    seus_t = [t for t in pistes_de_musica(temes_dg) if NT(t.get('titol')) and not tema_de_farciment(t.get('titol'))]
    seus = [t.get('titol') for t in seus_t]
    # 27/12/2026 (Monk «At Carnegie Hall»): mana el que hi ha a la carpeta (els noms dels arxius, sense obrir-los),
    # no la llista de la fitxa: les fitxes de l'Access porten la llista sencera encara que a la carpeta en faltin
    temes_f = [list(t) for t in d.get('temes') or [] if len(t) > 1]
    if d.get('carpeta'):
        de_carpeta = temes_carpeta(d, complets=True)
        if de_carpeta:
            temes_f = de_carpeta
    if not d.get('carpeta'):
        temes_f = []
    amb_titol = [t[1] for t in temes_f if NT(t[1])]
    sense_titol = {str(t[0]).lstrip('0') for t in temes_f if not NT(t[1]) and str(t[0]).strip()}
    meus = comu.neteja_titols_temes(amb_titol, '', d.get('titol', '')) if amb_titol else []
    nums = [re.sub(r'^\D*', '', str(t[0])).lstrip('0') for t in temes_f if NT(t[1])]
    un_disc = len({str(t[3]) if len(t) > 3 else '' for t in temes_f}) <= 1
    # 29/12/2026 (Gun «Taking On The World (Deluxe Edition)»: la carpeta és el disc 2, de bonus, d'una reedició de
    # 3 discos; ordre de l'Ignasi: «que quedi com marquen la majoria de les fonts»): si la carpeta porta UN disc
    # sencer d'una edició de diversos discos, es compara només amb aquell disc. Dels altres discos, només són
    # «cançons que falten» els temes del disc original (versió principal) que la carpeta no té; la resta són extres
    # de l'edició (informació). Sense versió principal no se sap què és l'original i no s'aplica.
    altres_orig, altres_extra = [], []
    d.pop('disc_ed', None)
    per_disc = {}
    for t in seus_t:
        m_ = re.match(r'^\s*(?:cd|disc|lp)?\s*(\d+)\s*-\s*\d+', str(t.get('n') or ''), re.I)
        per_disc.setdefault(int(m_.group(1)) if m_ else 0, []).append(t)
    if base and meus and len(meus) >= 3 and len(per_disc) >= 2 and 0 not in per_disc:
        bons = [k for k, ts in per_disc.items()
                if len(comu.aparella_temes(meus, [t.get('titol') for t in ts])) >= max(3, 0.8 * len(meus))
                and len(meus) >= 0.8 * len(ts) and len(meus) <= len(ts) + 1]
        if len(bons) > 1 and len({frozenset(comu.NT(t.get('titol')) for t in per_disc[k]) for k in bons}) == 1:
            bons = bons[:1]         # discos amb els mateixos temes (CD i DVD, estèreo i mono): qualsevol val
        if len(bons) == 1:
            k = bons[0]
            # cada tema del disc original compta un sol cop (el disc 3 en directe repeteix els títols del disc 1), i
            # no compta el que ja és al disc de la carpeta (dos discos amb els mateixos temes: CD i DVD)
            propis = {comu.NT(m) for m in meus} | {comu.NT(t.get('titol')) for t in per_disc[k]}
            cal = {}
            for b in base:
                if comu.NT(b) not in propis:
                    cal[comu.NT(b)] = cal.get(comu.NT(b), 0) + 1
            for kk in sorted(per_disc):
                for t in per_disc[kk] if kk != k else []:
                    u = t.get('titol')
                    if comu.NT(u) in propis:
                        continue
                    if cal.get(comu.NT(u)):
                        cal[comu.NT(u)] -= 1
                        altres_orig.append(u)
                    else:
                        altres_extra.append(u)
            seus_t = per_disc[k]
            seus = [t.get('titol') for t in seus_t]
            d['disc_ed'] = {'n': k, 'de': len(per_disc)}
    falten = []
    parells = {}
    if meus and len(temes_f) < len(seus):
        # primer els parèntesis equivalents («In A Moment (Remix)» = «(Toydrum Remix)»), abans que l'aparellament
        # general doni aquest arxiu a un altre tema amb el mateix títol («(Alternative Version)», Stereophonics)
        parells, presos0 = {}, set()
        for i, m in enumerate(meus):
            j = next((j for j, u in enumerate(seus) if j not in presos0 and comu.NT(m) == comu.NT(u)), None)
            if j is None and re.search(r'[\(\[]', m):
                j = next((j for j, u in enumerate(seus) if j not in presos0 and _parentesi_dins(m, u)), None)
            if j is not None:
                parells[i] = j
                presos0.add(j)
        resta_m = [i for i in range(len(meus)) if i not in parells]
        resta_s = [j for j in range(len(seus)) if j not in presos0]
        for a_, b_ in comu.aparella_temes([meus[i] for i in resta_m], [seus[j] for j in resta_s]).items():
            parells[resta_m[a_]] = resta_s[b_]
        lliures = [i for i in range(len(meus)) if i not in parells]
        presos = set(parells.values())
        for j, u in enumerate(seus):
            if j in presos:
                continue
            i = next((i for i in lliures if _comenca_igual(meus[i], u)), None)
            if i is not None:
                lliures.remove(i)
                continue
            # dos temes en un sol arxiu («01 - Intro - Come Back Home» = «Intro» i «Come Back Home», Pete Yorn)
            if any(p_ and any(comu.tema_igual(x, u) for x in p_) for p_ in (comu.parts_guio(m) for m in meus)):
                continue
            # «Hoodoo / Voodoo Medicine Man» de Discogs és l'arxiu «Voodoo Medicine Man» (Aerosmith «Pump»)
            if ' / ' in u and any(comu.tema_igual(x.strip(), m) for x in u.split(' / ') for m in meus):
                continue
            # trossos d'una mateixa pista a Discogs («9a»/«9b» o «9.1»/«9.2»: «Hoodoo» i «Voodoo Medicine Man», Aerosmith «Pump»): si la
            # carpeta en té un, l'arxiu és la pista sencera
            pos = str(seus_t[j].get('n') or '')
            mb_ = re.match(r'^(.*\d)(?:\.?[a-z]|\.\d+)$', pos, re.I)
            if mb_ and any(k != j and k in presos and re.match(re.escape(mb_.group(1)) + r'(?:\.?[a-z]|\.\d+)$', str(seus_t[k].get('n') or ''), re.I)
                           for k in range(len(seus_t))):
                continue
            # «In A Moment (Remix)» de la carpeta = «In A Moment (Toydrum Remix)» de Discogs (Stereophonics): el mateix
            # títol i les paraules del parèntesi d'un són dins del de l'altre
            i = next((i for i in lliures if _parentesi_dins(meus[i], u)), None)
            if i is not None:
                lliures.remove(i)
                continue
            # un arxiu sense títol («10 - -.mp3») val pel tema del seu número (la posició a Discogs o l'ordre)
            n = re.sub(r'^\D*', '', str(seus_t[j].get('n') or '')).lstrip('0')
            ordre = str(j + 1)
            # l'ordre de la pista sencera: els trossos d'una pista («A3.a», «A3.b») compten com una
            bases = []
            for t_ in seus_t[:j + 1]:
                p_ = str(t_.get('n') or '')
                m2 = re.match(r'^(.*\d)(?:\.?[a-z]|\.\d+)$', p_, re.I)
                b_ = m2.group(1) if m2 else p_ + '\0' + str(len(bases))
                if not bases or bases[-1] != b_:
                    bases.append(b_)
            ordre_p = str(len(bases))
            # 29/12/2026: un tros d'una pista («A3.a Sam's Sack», Jack Bruce) que surt dins del títol d'un arxiu
            # («03 - … Medley Sam's Sack Rill's Thrills») és a la carpeta
            if mb_ and len(comu.NT(u)) >= 5 and any(comu.NT(u) in comu.NT(m) for m in meus):
                continue
            # 29/12/2026: l'arxiu lliure del MATEIX número de pista amb el títol semblant és aquest tema («05 - Hokkh
            # Blues» = B1 «Hckhh Blues», Jack Bruce; «01 - A Little Sadness» = «Sadness», Porno For Pyros)
            if un_disc and len(nums) == len(meus):
                i = next((i for i in lliures if nums[i] and nums[i] in (ordre_p, n if str(seus_t[j].get('n') or '').strip().isdigit() else ordre_p)
                          and _titol_semblant(meus[i], u)), None)
                if i is not None:
                    lliures.remove(i)
                    continue
            k = n if n in sense_titol else ordre if ordre in sense_titol else None
            if k:
                sense_titol.discard(k)
                continue
            falten.append(u)
    # 28/12/2026 (norma de l'Ignasi: «hi ha que poder diferenciar entre el disc original i edicions especials que
    # tinguin temes extres»): un tema que l'edició triada té i l'original no (Deluxe, japonesa, ampliada) només és una
    # cançó que falta si la carpeta ja porta algun tema extra d'aquesta edició; si no, la carpeta és el disc original
    # i aquests temes van a part, com a informació (`extres_ed`). Sense versió principal, compten com a extra els temes
    # amb nota d'edició («(Bonus Track)», «(Demo)», «(Live At KCRW)»...).
    extres = []
    if falten:
        if base:
            pb = comu.aparella_temes(seus, base)
            es_extra = lambda j: j not in pb
        else:
            es_extra = lambda j: bool(re.search(r'[\(\[]', seus[j]) and _EXTRA.search(seus[j]))
        idx = {}
        for j, u in enumerate(seus):
            idx.setdefault(u, []).append(j)
        extra_j = {j for j in range(len(seus)) if es_extra(j)}
        if extra_j and len(extra_j) < len(seus):
            p_meus = comu.aparella_temes(meus, seus) if meus else {}
            te_extra = any(j in extra_j for j in p_meus.values())
            if not te_extra:
                usats = set()
                nous = []
                for u in falten:
                    j = next(j for j in idx[u] if j not in usats)
                    usats.add(j)
                    (extres if j in extra_j else nous).append(u)
                falten = nous
    # 29/12/2026 (Ignasi: Discogs té moltes edicions i «ens compara amb falsos negatius; si no es pot comparar amb
    # AllMusic, seria adient comparar amb la Wikipedia»): «Falten cançons» es contrasta amb una segona font, les
    # edicions oficials del disc a MusicBrainz (el disc que la fitxa ja té enllaçat). Si la carpeta porta sencera
    # alguna edició oficial, no hi falta res (els temes de més de Discogs són d'una altra edició); si no, només
    # falten els temes que també són a la primera edició de MusicBrainz. Sense segona font (el disc no és a
    # MusicBrainz o no respon), l'avís queda a part, sense confirmar (`falten_dub`), i no surt a «Falten cançons».
    falten, extres = falten + altres_orig, extres + altres_extra
    dubtosos = []
    if falten:
        m_rg = re.search(r'release-group/([0-9a-f-]{36})', str((d.get('fonts') or {}).get('MusicBrainz') or ''))
        eds = None
        if m_rg:
            try:
                eds = fonts.mb_edicions_temes(m_rg.group(1))
            except Exception:
                eds = None
        else:
            # la fitxa no té enllaç a MusicBrainz (moltes de l'Access: Monk «At Carnegie Hall»): es busca el disc per
            # artista i títol, i només val si alguna edició té almenys la meitat dels temes de la carpeta
            try:
                art = llegeix('artistes.json', {}).get(str(d.get('artista')), '') if d.get('artista') else d.get('_art', '')
                rg = d.get('mb_rg_falt') or (fonts.mb_grup_per_nom(art, d.get('titol') or '') if art and d.get('titol') else '')
                eds = fonts.mb_edicions_temes(rg) if rg else None
                eds = [e for e in eds or [] if comu.temes_coincidents(meus, e) >= max(2, len(meus) // 2)] or None
                if eds:
                    d['mb_rg_falt'] = rg
            except Exception:
                eds = None
                d.pop('falt_v', None)           # MusicBrainz no ha respost: es tornarà a mirar
        # 29/12/2026 (Ignasi: «les fonts d'AllMusic per mi són molt fiables»): si MusicBrainz no té el disc o no
        # respon, la llista de temes de la pàgina d'AllMusic que l'Ignasi ha enviat des del seu Chrome (camp `am`)
        # fa de segona font. El programa no consulta mai AllMusic.
        font2 = 'MusicBrainz'
        am_t = [t for t in ((d.get('am') or {}).get('t') or []) if isinstance(t, str)]
        # 29/12/2026: si hi ha la pàgina d'AllMusic, mana sempre (abans només quan MusicBrainz no responia, i l'avís
        # de Michael Monroe «Peace Of Mind» canviava d'un dia per l'altre segons si MusicBrainz responia)
        if len(am_t) >= 2 and comu.temes_coincidents(meus, am_t) >= max(2, len(meus) // 2):
            eds, font2 = [am_t], 'AllMusic'
            d['falt_v'] = FALT_VERSIO
        if eds:
            eds = [[t for t in e if NT(t) and not tema_de_farciment(t)] for e in eds]
            eds = [e for e in eds if e]
            llarga = max(len(e) for e in eds) if eds else 0
            # una edició curta (un promo de 2 temes) no val com a «disc sencer»: almenys el 80 % de la més llarga
            sencera = any(len(e) >= 0.8 * llarga and len(comu.aparella_temes(e, meus)) == len(e) for e in eds)
            if sencera:
                extres, falten = extres + falten, []
            elif eds:
                primera = eds[0]
                conf = [u for u in falten if any(comu.tema_igual(u, t) for t in primera)]
                extres, falten = extres + [u for u in falten if u not in conf], conf
            d['falt_f2'] = font2
        else:
            dubtosos, falten = falten, []
            d.pop('falt_f2', None)
            if m_rg and eds is None:
                d.pop('falt_v', None)       # MusicBrainz no ha respost: es tornarà a mirar
            # 29/12/2026 (Monk «At Carnegie Hall», avís cert que passava a «no confirmat» perquè MusicBrainz no
            # troba el disc): sense segona font, els forats de la numeració dels arxius confirmen l'avís. Si els
            # arxius de la carpeta porten el número de pista del disc (4 de cada 5 aparellats coincideixen amb
            # l'ordre de Discogs) i el número d'un tema que falta no hi és, entre els que sí que hi són, aquell
            # tema falta de debò. No depèn de cap edició: és el que diu la mateixa carpeta.
            if dubtosos and not altres_orig and un_disc and parells and len(nums) == len(meus) and all(x.isdigit() for x in nums) \
                    and not d.get('disc_ed'):
                tinc = {int(x) for x in nums} | {int(k) for k in (str(t[0]).lstrip('0') for t in temes_f if not NT(t[1])) if k.isdigit()}
                be = sum(1 for i, j in parells.items() if int(nums[i]) == j + 1)
                if tinc and be >= 0.8 * len(parells) and be >= 3:
                    usats, conf = set(), []
                    for u in dubtosos:
                        j = next((j for j, x in enumerate(seus) if j not in usats and j not in parells.values() and x == u), None)
                        if j is None:
                            continue
                        usats.add(j)
                        if j + 1 not in tinc and j + 1 < max(tinc):
                            conf.append(u)
                    if conf:
                        falten = conf
                        dubtosos = [u for u in dubtosos if u not in conf]
                        d['falt_f2'] = 'la numeració dels arxius'
            # 29/12/2026 (Monk «At Carnegie Hall»: falten els 4 últims temes, sense forats; MusicBrainz no troba el
            # disc): si la llista de temes de la fitxa és de l'Access o escrita a mà (no llegida dels arxius) i porta
            # més temes que arxius hi ha a la carpeta, la fitxa fa de segona font: un tema que Discogs i la fitxa
            # diuen que és del disc i que no és a la carpeta falta de debò.
            llista = [t[1] for t in d.get('temes') or [] if len(t) > 1 and NT(t[1]) and not tema_de_farciment(t[1])]
            if dubtosos and not altres_orig and not d.get('disc_ed') and 'temes' not in (d.get('auto') or []) \
                    and len(llista) > len(temes_f) and len(comu.aparella_temes(meus, llista)) >= max(3, 0.8 * len(meus)):
                lliures = list(llista)
                conf = []
                for u in dubtosos:
                    k = next((k for k, x in enumerate(lliures) if comu.tema_igual(u, x)), None)
                    if k is not None:
                        lliures.pop(k)
                        conf.append(u)
                if conf:
                    falten = falten + conf
                    dubtosos = [u for u in dubtosos if u not in conf]
                    d['falt_f2'] = d.get('falt_f2') or 'la llista de la fitxa'
    if dubtosos:
        d['falten_dub'] = dubtosos[:30]
    else:
        d.pop('falten_dub', None)
    if extres:
        d['extres_ed'] = extres[:30]
    else:
        d.pop('extres_ed', None)
    if falten:
        if d.get('falten') != falten[:30]:
            log(f"  A la carpeta li falten {len(falten)} temes respecte a Discogs: {', '.join(falten[:5])}"
                + ('…' if len(falten) > 5 else ''))
        d['falten'] = falten[:30]
    else:
        d.pop('falten', None)
    return falten


def apple_encaixa(d, alb, pais=None):
    """Per a un disc que no és a Discogs ni a MusicBrainz: el d'Apple Music (mateix artista i títol) només val si en
    coincideixen els temes, com a la cerca per temes de Discogs (3 o més, el 60 % dels de la fitxa i el 60 % dels
    d'Apple Music, aparellats un a un). Si la fitxa no té temes: el mateix any i el mateix nombre de temes (un de
    diferència com a molt). Norma de l'Ignasi: identificar pel nombre de cançons i els seus títols (14/11/2026)."""
    meus = [t[1] for t in d.get('temes') or [] if len(t) > 1 and comu.NT(t[1])]
    if len(meus) >= 3 and alb.get('collectionId'):
        import so
        seus = so.temes_album(alb['collectionId'], pais or 'es')
        if seus:
            iguals = len(comu.aparella_temes(meus, seus))
            # disc incomplet (08/12/2026): tots els temes de la carpeta (4 o més) són al disc
            return (iguals >= 3 and iguals >= 0.6 * len(meus) and iguals >= 0.6 * len(seus)) or \
                (len(meus) >= 4 and iguals == len(meus))
    any_d, any_a = str(d.get('any') or '')[:4], str(alb.get('releaseDate') or '')[:4]
    n = len(d.get('temes') or [])
    return bool(any_d and any_a and any_d == any_a and n and alb.get('trackCount')
                and abs(int(alb['trackCount']) - n) <= 1)


def posa_caratula(d, b):
    """Desa la caràtula del disc (JPEG) i en marca la versió (`cv`, perquè la pàgina no mostri la d'abans)."""
    with open(os.path.join(comu.CARATULES, f"{d['id']}.jpg"), 'wb') as f:
        f.write(b)
    d['caratula'] = True
    d['cv'] = int(time.time())
    d['cv_q'] = d['cv']             # ja s'ha mirat si és quadrada


def tria_caratula(urls, master_id=None):
    """La portada d'entre les imatges de les fonts, en ordre, i si cap no serveix, les de la versió principal de
    Discogs. Només una imatge quadrada (o gairebé) és una portada de CD o vinil: la caràtula d'un casset sol ser més
    alta que ampla i escanejada de costat, i a la fitxa surt girada (27/12/2026, Matthew Good Band «Underdogs»,
    edició en casset). Torna (portada quadrada, reserva no quadrada, motius de les que han fallat, quantes s'han
    provat)."""
    motius, reserva, provades = [], None, 0
    vistes = set()

    def prova(url):
        nonlocal reserva, provades
        if not url or url in vistes:
            return None
        vistes.add(url)
        provades += 1
        b = fonts.descarrega(url)
        if not (b and b[:3] == b'\xff\xd8\xff'):
            motius.append(fonts.motiu_descarrega(url, b))
            return None
        if comu.caratula_quadrada(b):
            return b
        reserva = reserva or b
        return None

    for url in urls:
        b = prova(url)
        if b:
            return b, None, motius, provades
    if provades and master_id:
        try:
            for url in DG.caratules_master(master_id):
                b = prova(url)
                if b:
                    return b, None, motius, provades
        except Exception as e:
            motius.append(repr(e))
    return None, reserva, motius, provades


def revisa_caratules_girades(n=100, id_disc=None):
    """Caràtules posades pel programa que no són quadrades (casset escanejat de costat, contraportada): es busca una
    portada quadrada a les imatges de l'edició i de la versió principal de Discogs i, si no, a Apple Music. Si no se'n
    troba cap, es queda la que hi ha. Cada caràtula es mira un sol cop (`cv_q` = `cv`); les no quadrades es tornen a
    provar al cap de 90 dies (`cv_qr`). Les caràtules que no són del programa no es toquen mai (27/12/2026)."""
    with comu.BLOC:
        discs = llegeix('discs.json', [])
        artistes = llegeix('artistes.json', {})
    limit = (datetime.date.today() - datetime.timedelta(days=90)).isoformat()
    cua, mirades = [], {}
    for d in discs:
        if id_disc and d.get('id') != id_disc:
            continue
        if not d.get('caratula') or 'caratula' not in (d.get('auto') or []):
            continue
        if int(d.get('cv') or 0) > 10 ** 11:
            continue        # caràtula posada a mà des de la pàgina (cv en mil·lisegons): és teva, no es toca
        # ja mirada: quadrada (sense cv_qr) o no quadrada provada fa menys de 90 dies. «Completa aquest disc» la mira sempre.
        if not id_disc and d.get('cv_q') == d.get('cv') and (not d.get('cv_qr') or d['cv_qr'] >= limit):
            continue
        try:
            with open(os.path.join(comu.CARATULES, f"{d['id']}.jpg"), 'rb') as f:
                cap = f.read(65536)
        except OSError:
            continue
        if comu.caratula_quadrada(cap):
            mirades[d['id']] = None
        else:
            cua.append(d)
    cua = cua[:n]
    fets, apple = {}, {}
    for d in cua:
        nom_art = artistes.get(str(d.get('artista')), '')
        b = None
        try:
            if d.get('discogs_release'):
                rel = DG.release(d['discogs_release']) or {}
                b = tria_caratula(rel.get('caratules') or [rel.get('caratula')], rel.get('master_id'))[0]
            if not b and nom_art and d.get('titol') and not cancons_soltes(nom_art, d.get('titol', '')):
                x = {'id': str(d['id']) + '.ap', 'fonts': d.get('fonts'), 'any': d.get('any'), 'temes': d.get('temes')}
                if caratula_apple(x, nom_art, d.get('titol', ''), comprova=False):
                    cami = os.path.join(comu.CARATULES, f"{x['id']}.jpg")
                    with open(cami, 'rb') as f:
                        b = f.read()
                    os.remove(cami)
                    if (x.get('fonts') or {}).get('Apple Music'):
                        apple[d['id']] = x['fonts']['Apple Music']
        except Exception as e:
            log(f'  Caràtules girades: error {e!r}')
            break
        fets[d['id']] = b
    if not fets and not mirades:
        return 0
    with comu.BLOC:
        discs = llegeix('discs.json', [])
        posades = 0
        for d in discs:
            if d['id'] in mirades:
                d['cv_q'] = d.get('cv')
                d.pop('cv_qr', None)
            elif d['id'] in fets:
                if fets[d['id']] and 'caratula' in (d.get('auto') or []) and int(d.get('cv') or 0) < 10 ** 11:
                    posa_caratula(d, fets[d['id']])
                    d.pop('cv_qr', None)
                    if d['id'] in apple:
                        d['fonts'] = dict(d.get('fonts') or {})
                        d['fonts'].setdefault('Apple Music', apple[d['id']])
                    posades += 1
                    log(f"  Caràtula girada o no quadrada canviada: {artistes.get(str(d.get('artista')), '')} - {d.get('titol')}")
                else:
                    d['cv_q'] = d.get('cv')
                    d['cv_qr'] = AVUI
        desa('discs.json', discs)
    if fets:
        log(f'Caràtules no quadrades: {len(fets)} mirades, {posades} canviades per una portada quadrada')
    return posades


def caratula_apple(d, nom_art, titol, comprova=False, trobat_ap=None):
    """La portada del disc a Apple Music (iTunes Search API, el mateix artista i un títol molt semblant), quan cap
    altra font no en té. Desa la data de l'intent (`cv_ap`) per no repetir-lo cada dia. Torna True si l'ha posada.
    Amb `comprova` (disc que no és a Discogs ni a MusicBrainz) el disc d'Apple Music ha de tenir els mateixos temes
    (`apple_encaixa()`); llavors el disc queda identificat per Apple Music: s'apunta com a font, surt de Pendents i
    se n'omplen l'any i el gènere si la fitxa no en té (07/12/2026, Wiser Time «All Fired Up»). `d['ap_ident']`
    diu que s'ha identificat així."""
    import so
    d['cv_ap'] = AVUI
    # trobat_ap: el disc ja trobat pels temes (`so.busca_per_temes`, temes comprovats): no es torna a buscar pel nom,
    # que podria donar un senzill amb el mateix títol (08/12/2026)
    alb, pais = trobat_ap or so.busca_album(comu.nom_net(nom_art, artista=True, the_davant=True)[0] if comprova else nom_art, titol)
    if not alb or (comprova and not trobat_ap and not apple_encaixa(d, alb, pais)):
        return False
    enllac = alb.get('collectionViewUrl', '').split('?')[0]
    fonts_ap = dict(d.get('fonts') or {})
    if comprova:
        fonts_ap['Apple Music'] = enllac
        d['fonts'] = fonts_ap
        d['ap_ident'] = AVUI
        d.pop('cv_font', None)
        auto = set(d.get('auto') or [])
        if not d.get('any') and str(alb.get('releaseDate') or '')[:4].isdigit():
            d['any'] = str(alb['releaseDate'])[:4]; auto.add('any')
        if not d.get('genere') and alb.get('primaryGenreName'):
            d['genere'] = alb['primaryGenreName']; auto.add('genere')
        d['auto'] = sorted(auto)
    url = alb.get('artworkUrl100') or ''
    if d.get('caratula') or not url:
        return False
    b = fonts.descarrega(re.sub(r'/\d+x\d+(bb)?\.(jpg|png)$', r'/600x600bb.jpg', url))
    if not (b and b[:3] == b'\xff\xd8\xff'):
        return False
    with open(os.path.join(comu.CARATULES, f"{d['id']}.jpg"), 'wb') as f:
        f.write(b)
    d['caratula'] = True
    d['cv'] = int(time.time())
    if not comprova:
        fonts_ap.setdefault('Apple Music', enllac)
        d['fonts'] = fonts_ap
    return True


def revisa_caratules(n=100):
    """Cada nit, una tanda de discos ja trobats (amb fonts) que encara no tenen caràtula: es busca a Apple Music.
    Cada disc es torna a provar al cap de 90 dies (`cv_ap`). Torna quantes n'ha posat."""
    with comu.BLOC:
        discs = llegeix('discs.json', [])
        artistes = llegeix('artistes.json', {})
    limit = (datetime.date.today() - datetime.timedelta(days=90)).isoformat()
    cua = [d for d in discs if not d.get('caratula') and d.get('titol') and d.get('artista')
           and (d.get('cv_ap') or '') < limit
           and not cancons_soltes(artistes.get(str(d.get('artista')), ''), d.get('titol', ''))][:n]
    if not cua:
        return 0
    fets = {}
    for d in cua:
        x = {'id': d['id'], 'fonts': d.get('fonts'), 'any': d.get('any'), 'temes': d.get('temes')}
        try:
            ok = caratula_apple(x, artistes.get(str(d.get('artista')), ''), d.get('titol', ''), comprova=not d.get('fonts'))
        except Exception as e:
            log(f'  Caràtules: error {e!r}')
            break
        fets[d['id']] = (x, ok)
    with comu.BLOC:
        discs = llegeix('discs.json', [])
        posades = 0
        for d in discs:
            if d['id'] in fets:
                x, ok = fets[d['id']]
                d['cv_ap'] = x['cv_ap']
                if ok and not d.get('caratula'):
                    d['caratula'], d['cv'] = True, x['cv']
                    if x.get('cv_font'):
                        d['cv_font'] = x['cv_font']         # disc que no és a cap altra font: Apple Music no hi compta
                    else:
                        d['fonts'] = x['fonts']
                    d['auto'] = sorted(set(d.get('auto', [])) | {'caratula'})
                    posades += 1
        desa('discs.json', discs)
    log(f'Caràtules: {len(fets)} discos sense caràtula mirats a Apple Music, {posades} posades')
    return len(fets)


def revisa_falten(n=150):
    """Cada nit, una tanda de discos amb carpeta i disc de Discogs que encara no s'han comparat: si els falten cançons,
    la fitxa ho avisa (`marca_falten()`). Fa servir la memòria de consultes de Discogs."""
    with comu.BLOC:
        discs = llegeix('discs.json', [])
    artistes = llegeix('artistes.json', {})
    # també els que encara no s'han revisat per si tenen temes mal escrits (camp tcor_rev, 14/11/2026)
    # (21/11/2026: TCOR_VERSIO; quan canvia la manera de corregir els temes o de triar l'edició, es tornen a mirar tots)
    # (27/12/2026: FALT_VERSIO; les fitxes amb la llista de temes de l'Access, no la de la carpeta, es tornen a mirar)
    # (28/12/2026: FALT_VERSIO 3; també les que ja avisen, per treure'n els temes extra d'edicions ampliades)
    cua = [d for d in discs if d.get('discogs_release') and (
        d.get('carpeta') and (not d.get('falt_rev') or d.get('falt_v') != FALT_VERSIO and (d.get('falten') or d.get('falten_dub') or 'temes' not in (d.get('auto') or []))
                              # la fitxa ara apunta a una altra carpeta (disc descarregat de nou, The Bones, 29/12/2026)
                              or d.get('falten') and d.get('falt_c') != d.get('carpeta'))
        or d.get('tcor_v') != TCOR_VERSIO
        or d.get('fmt_pend') and not d.get('ordre_dg') and str(d.get('ordre_rev') or '') < fa_dies(30))]
    # primer les carpetes amb arxius sense format (els cal l'ordre de Discogs) i els que ja avisen (29/12/2026)
    cua.sort(key=lambda d: (not (d.get('fmt_pend') and not d.get('ordre_dg') and str(d.get('ordre_rev') or '') < fa_dies(30)), not (d.get('falten') or d.get('falten_dub'))))
    cua = cua[:n]
    if not cua:
        return 0
    resultat = {}
    errors_f = 0
    no_encaixa = set()
    for d in cua:
        try:
            rel = DG.release(d['discogs_release'])
            # l'edició amb els mateixos temes que la fitxa (nombre i títols), no la primera que es va trobar
            if rel and not cancons_soltes('', d.get('titol', '')):
                rel = millor_edicio([t[1] for t in d.get('temes') or [] if len(t) > 1], rel)
            # 28/12/2026 (Bloc Party «Silent Alarm»): la fitxa era d'un DVD amb fitxa principal pròpia, sense cap CD
            # entre les seves edicions: el disc es torna a buscar pels temes de la carpeta (mai un vídeo)
            if rel and es_video(rel):
                temes_c = temes_carpeta(d) if d.get('carpeta') else []
                nom = (artistes or {}).get(str(d.get('artista')), '')
                r2 = DG.cerca_per_temes(temes_c, d.get('any', ''), d.get('titol', ''), nom) if len(temes_c) >= 3 else None
                if r2 and r2.get('id') and not es_video(r2):
                    r2 = DG.release(r2['id']) or r2
                    log(f"  Discogs: {d.get('titol')} estava enllaçat a un vídeo; edició pels temes: {r2.get('url')}")
                    rel = r2
                else:
                    rel = None          # sense edició bona, no s'avisa de res
            # 29/12/2026 (Wilco «Schmilco», enllaçat des del novembre a un casset de rap): si l'edició enllaçada no
            # és el disc de la carpeta, no s'avisa de res; es torna a buscar pels temes de la carpeta i, si es troba
            # el disc del mateix grup, la fitxa passa a aquesta edició
            elif rel and d.get('carpeta'):
                temes_c = temes_carpeta(d)
                if edicio_no_encaixa(temes_c, rel):
                    nom = (artistes or {}).get(str(d.get('artista')), '')
                    r2 = DG.cerca_per_temes(temes_c, d.get('any', ''), d.get('titol', ''), nom)
                    r2 = (DG.release(r2['id']) or r2) if r2 and r2.get('id') else None
                    if r2 and not es_video(r2) and not edicio_no_encaixa(temes_c, r2) \
                            and (not nom or not r2.get('artista') or comu.mateix_artista(nom, r2.get('artista'))
                                 or comu.mateix_artista(nom, comu.artista_principal(r2.get('artista')))
                                 or comu.mateix_artista(nom, comu.sense_banda(r2.get('artista')))):
                        log(f"  Discogs: l'edició enllaçada de «{d.get('titol')}» no era la de la carpeta; edició pels temes: {r2.get('url')}")
                        rel = r2
                    else:
                        log(f"  Discogs: l'edició enllaçada de «{d.get('titol')}» no és la de la carpeta ({d.get('carpeta')}); no s'avisa de cançons que falten")
                        no_encaixa.add(d['id'])
                        rel = None
        except Exception as e:
            log(f'  Temes que falten: error {e!r}')
            errors_f += 1
            if errors_f >= 8:
                break
            continue
        if rel:
            x = {'temes': [list(t) for t in d.get('temes') or []], 'titol': d.get('titol'), 'carpeta': d.get('carpeta'),
                 'nas_t': d.get('nas_t'), 'nas_t0': d.get('nas_t'), 'fonts': d.get('fonts'),
                 'artista': d.get('artista'), 'mb_rg_falt': d.get('mb_rg_falt'), 'am': d.get('am')}
            corregits = corregeix_temes(x, rel.get('temes'))
            falten = marca_falten(x, rel.get('temes'), temes_originals(rel)) if d.get('carpeta') else []
            nova = rel if rel.get('id') != d['discogs_release'] else None
            if d.get('fmt_pend'):
                x['fmt_pend'] = 1
                desa_ordre_dg(x, rel.get('temes'))
            resultat[d['id']] = (falten, x.get('falt_rev'), x if corregits else None, nova, x.get('extres_ed'),
                                 x.get('falten_dub'), x.get('falt_f2'), x.get('falt_v'), x.get('ordre_dg'), x.get('mb_rg_falt'), x.get('disc_ed'))
    with comu.BLOC:
        discs = llegeix('discs.json', [])
        n_falten = 0
        for d in discs:
            if d.get('id') in no_encaixa:
                # l'edició enllaçada no és la de la carpeta: cap avís de cançons que falten (camp `ed_no`)
                for k in ('falten', 'falten_dub', 'falt_f2', 'extres_ed', 'disc_ed', 'falten_altra'):
                    d.pop(k, None)
                d['falt_rev'], d['falt_v'], d['falt_c'], d['ed_no'] = AVUI, FALT_VERSIO, d.get('carpeta'), AVUI
                d['tcor_rev'], d['tcor_v'] = AVUI, TCOR_VERSIO
                continue
            if d.get('id') in resultat:
                d.pop('ed_no', None)
                falten, data, x, nova, extres, dubtosos, f2, fv, ordre, rg_f, disc_ed = resultat[d['id']]
                if rg_f:
                    d['mb_rg_falt'] = rg_f
                if d.get('fmt_pend'):
                    d['ordre_rev'] = AVUI
                    if ordre:
                        d['ordre_dg'] = ordre
                        d.pop('fmt_m', None)
                d['tcor_rev'], d['tcor_v'] = AVUI, TCOR_VERSIO
                if nova:
                    # l'edició bona: enllaç, segell i edició posats pel programa (els teus camps, el número de
                    # catàleg i el codi de barres no es toquen)
                    d['discogs_release'] = nova['id']
                    d['fonts'] = dict(d.get('fonts') or {}, Discogs=nova.get('url') or '')
                    auto = set(d.get('auto') or [])
                    for k, v in (('segell', nova.get('segell')), ('edicio', ' '.join(x_ for x_ in [nova.get('pais'), nova.get('any')] if x_))):
                        if k in auto and v:
                            d[k] = v
                    d.pop('ver_rev', None)      # l'edició de la carpeta es tornarà a mirar amb l'edició bona
                    d['revisar'] = True
                if x and len(x['temes']) == len(d.get('temes') or []):
                    # només el títol dels temes corregits; la resta (estrelles que hagis posat mentrestant) es queda
                    for t, u in zip(d['temes'], x['temes']):
                        if len(t) > 1 and len(u) > 1 and t[1] != u[1] \
                                and any(list(c[:2]) == [t[1], u[1]] for c in x['temes_corregits']):
                            t[1] = u[1]
                    d['temes_corregits'] = (d.get('temes_corregits') or []) + x['temes_corregits']
                    if d.get('nas_t') == x['nas_t0']:
                        d['nas_t'] = x.get('nas_t')
                    d.pop('fmt_m', None)
                if not data:
                    continue
                c_abans = d.get('falt_c')
                d['falt_rev'] = data
                d['falt_v'] = FALT_VERSIO
                d['falt_c'] = d.get('carpeta')
                if fv:
                    d['falt_mb'] = data
                if not fv:
                    d.pop('falt_v', None)       # MusicBrainz no ha respost: es tornarà a mirar
                    # 29/12/2026 (QOTSA «Over The Years…»: 7 extres d'edició passaven a «no confirmat» el dia que
                    # MusicBrainz no responia): el que va dir MusicBrainz l'última vegada es queda fins que torni a
                    # respondre, si la carpeta és la mateixa i el càlcul d'ara no confirma res per una altra via
                    if not d.get('falten') and not falten and dubtosos and c_abans == d.get('carpeta') \
                            and (d.get('extres_ed') or d.get('falt_mb')):
                        continue
                    if d.get('falten'):
                        # 29/12/2026: un avís ja confirmat no passa a «no confirmat» perquè MusicBrainz no respon
                        # aquesta nit (el botó «Falten cançons» es buidava): es queda, però només els temes que el
                        # càlcul d'ara també troba a faltar (confirmats o no): un tema que ara sí que s'aparella amb
                        # un arxiu de la carpeta («Sadness» = «A Little Sadness», Porno For Pyros) surt de l'avís
                        ara = {comu.NT(u) for u in (falten or []) + (dubtosos or [])}
                        queden = [u for u in d['falten'] if comu.NT(u) in ara]
                        if queden:
                            d['falten'] = queden
                            n_falten += 1
                            continue
                        d.pop('falten', None)
                for k, v in (('falten_dub', dubtosos), ('falt_f2', f2), ('disc_ed', disc_ed)):
                    if v:
                        d[k] = v
                    else:
                        d.pop(k, None)
                if falten:
                    d['falten'] = falten[:30]
                    n_falten += 1
                else:
                    d.pop('falten', None)
                if extres:
                    d['extres_ed'] = extres
                else:
                    d.pop('extres_ed', None)
        desa('discs.json', discs)
    log(f'Temes que falten: {len(resultat)} discos comparats amb Discogs, {n_falten} amb cançons que falten a la carpeta')
    return len(resultat)


# ------------------------------------------------------------------ quina edició tens (14/11/2026)
# Norma de l'Ignasi: la Discoteca ha de detectar si el disc que té és una reedició i quina, a banda de l'any del disc
# original (el camp `any`, que no es toca). Es fa sense obrir els arxius: amb les notes del nom de la carpeta
# («(Reissue 2009 Rock Candy)», «[Remastered]», «Deluxe»), el nombre i els noms dels temes de la carpeta, i les
# edicions de Discogs del mateix disc (es tria la que té més temes iguals). Resultat al camp `versio`.
_REED = re.compile(r'\b(re-?issue|re-?issued|reedici\w*|reedit\w*|remaster\w*|re-?master\w*|deluxe|expanded|anniversary|'
                   r'edition|edición|edicio|special|collector|legacy|bonus)\b', re.I)
_REED_DG = re.compile(r'\b(RE|RM|Reissue|Remastered|Deluxe Edition|Expanded|Repress)\b', re.I)


def notes_carpeta(carpeta, titol=''):
    """Les notes entre parèntesis o claudàtors del nom de la carpeta i del títol que parlen de l'edició:
    torna (text, any, paraules): «Circus Of Power (Reissue 2009 Rock Candy)» -> ('Reissue 2009 Rock Candy', '2009', 'rock candy')."""
    trossos = re.findall(r'[\(\[]([^\(\)\[\]]+)[\)\]]', f'{carpeta or ""} {titol or ""}')
    trossos = [t.strip() for t in trossos if _REED.search(t) or re.search(r'\b(19|20)\d{2}\b', t)]
    text = ' · '.join(dict.fromkeys(trossos))
    anys = re.findall(r'\b((?:19|20)\d{2})\b', text)
    paraules = re.sub(r'\b(19|20)\d{2}\b', ' ', _REED.sub(' ', text))
    paraules = re.sub(r'\b(cd|mp3|flac|320|256|192|kbps|version|versión|remasterizado|the|de|del|la|el|y|and|by)\b', ' ', paraules, flags=re.I)
    return text, (anys[0] if anys else ''), _paraules(paraules)


def _paraules(s):
    """Text en minúscules, sense accents ni signes, per comparar noms de segell."""
    return ' '.join(re.findall(r'[a-z0-9]+', unicodedata.normalize('NFD', str(s or '')).encode('ascii', 'ignore').decode().lower()))


_ANY_CREDIT = re.compile(r'(?:℗|©|\(p\)|\(c\)|\bp\s*&\s*c\b|\bcopyright\b|\bphonographic\b)\s*(?:(?:&|and|/)\s*(?:℗|©|\(p\)|\(c\))\s*)?(?:[^\d\n.;:]{0,40}?\b)?((?:19|20)\d{2})\b',
                        re.I)

# 29/12/2026 (13th Floor Elevators, Collectables: «© All rights reserved 1993»): entre el signe i l'any hi pot haver
# el nom del segell o «All rights reserved», a la mateixa línia i sense cap altra xifra pel mig.
def any_edicio(r, original=''):
    """L'any de l'edició de Discogs triada i d'on surt (28/12/2026: moltes reedicions, com les de Collectables, no
    tenen data a Discogs i la fitxa deia «Reedició» sense any). Per ordre: la data de Discogs; l'any més recent dels
    crèdits ℗/© de les notes de l'edició (només si és posterior a l'original: el ℗ de l'any de l'original és el de la gravació); l'edició de MusicBrainz amb el
    mateix codi de barres o núm. de catàleg. Si cap font no ho diu, ('', ''): mai s'endevina."""
    a = str(r.get('any') or '')[:4]
    if re.match(r'(19|20)\d{2}$', a):
        return a, 'discogs'
    anys = [x for x in _ANY_CREDIT.findall(r.get('notes') or '') if not original or x > original]
    if anys:
        return max(anys), 'credits'
    try:
        a = fonts.mb_any_edicio(r.get('barcode'), r.get('catno'), r.get('segell'), r.get('titol'))
    except Exception as e:
        log(f'  Edició: MusicBrainz no ha respost per l\'any ({e!r})')
        return '', 'mb_pendent'     # no és que cap font ho digui: es torna a mirar (abans quedava 180 dies sense any)
    if a and (not original or a >= original):
        return a, 'musicbrainz'
    return '', ''


def detecta_versio(d, rel_actual=None):
    """Quina edició del disc és la de la carpeta. Torna el diccionari per al camp `versio` o None si no se'n sap res.
    `re`: True si és una reedició; `any`, `segell`, `pais`, `format`: de l'edició triada; `extra`: temes de més que
    l'original; `nota`: el que diu el nom de la carpeta; `dg`: l'edició de Discogs; `font`: d'on surt."""
    meus = [t[1] for t in d.get('temes') or [] if len(t) > 1 and t[1]]
    nota, any_nota, paraules = notes_carpeta(d.get('carpeta'), d.get('titol'))
    original = str(d.get('any') or '')[:4]
    rel = rel_actual or (DG.release(d['discogs_release']) if d.get('discogs_release') else None)
    mid = (rel or {}).get('master_id')
    millor = None
    if mid and len(meus) >= 3:
        m = DG.api(f'/masters/{mid}') or {}
        original = str(m.get('year') or original or '')[:4]
        vers = DG.versions(mid)
        n_rel = len((rel or {}).get('temes') or []) or len(meus)
        # primer, les edicions que encaixen amb el que diu la carpeta (any, segell, reedició); després, les més antigues
        def pista(v):
            p = 0
            if any_nota and str(v.get('released') or '')[:4] == any_nota:
                p += 4
            seg = _paraules(v.get('label'))
            if paraules and len(paraules) >= 3 and (paraules in seg or (seg and seg in paraules)):
                p += 3
            if nota and _REED_DG.search(str(v.get('format') or '')):
                p += 1
            if re.search(r'\b(CD|File)\b', f"{v.get('format') or ''} {' '.join(v.get('major_formats') or [])}"):
                p += 1
            if len(meus) > n_rel and re.search(r'Deluxe|Expanded|Box|Edition|Bonus', str(v.get('format') or ''), re.I):
                p += 2          # la carpeta té més temes que l'edició principal: primer les edicions ampliades
            return p
        cands = sorted(vers, key=lambda v: (-pista(v), str(v.get('released') or '9999')))
        ids = [m.get('main_release')] + [v.get('id') for v in cands[:4]]
        vist = set()
        for i in ids:
            if not i or i in vist:
                continue
            vist.add(i)
            r = rel if rel and rel.get('id') == i else DG.release(i)
            if not r or not r.get('temes'):
                continue
            seus = [t['titol'] for t in r['temes']]
            igual = comu.temes_aparellats(meus, seus)       # un a un (21/11/2026)
            v = next((x for x in vers if x.get('id') == i), {})
            punts = igual - 0.5 * abs(len(seus) - len(meus)) + 0.3 * pista(v)
            if igual >= 0.6 * len(meus) and (not millor or punts > millor[0]):
                millor = (punts, r, len(seus), i == m.get('main_release'))
        if millor:
            _, r, n_seus, principal = millor
            any_r, any_font = any_edicio(r, original)
            desc = [x for x in r.get('desc') or [] if x not in ('Album', 'LP', 'Stereo')]
            re_ = bool((any_r and original and any_r > original) or _REED_DG.search(' '.join(desc)))
            orig = DG.release(m['main_release']) if m.get('main_release') and not principal else r
            n_orig = len((orig or {}).get('temes') or []) or n_seus
            return {'re': re_, 'any': any_r, 'segell': r.get('segell', ''), 'pais': r.get('pais', ''),
                    'format': ', '.join(dict.fromkeys((r.get('formats') or []) + desc)), 'dg': r.get('id'),
                    'extra': max(0, len(meus) - n_orig), 'nota': nota, 'font': 'discogs', 'orig': original,
                    'any_font': any_font}
    # sense Discogs (o cap edició no encaixa): només el que diu el nom de la carpeta
    if nota and (_REED.search(nota) or (any_nota and original and any_nota != original)):
        return {'re': True, 'any': any_nota if any_nota != original else '', 'nota': nota, 'font': 'carpeta'}
    return None


VER_ANY = 2      # puja-ho si canvia la manera de trobar l'any de l'edició: les reedicions sense any es tornen a mirar


def revisa_versions(n=100, id_=None):
    """Cada nit, una tanda de discos amb carpeta: quina edició és la de la carpeta (`detecta_versio()`). Es torna a
    mirar si la carpeta canvia (`nas_m`) o al cap de 180 dies. Unes 6-8 consultes a Discogs per disc."""
    with comu.BLOC:
        discs = llegeix('discs.json', [])
    vell = (datetime.date.today() - datetime.timedelta(days=180)).isoformat()
    artistes = llegeix('artistes.json', {})
    cua = [d for d in discs if d.get('carpeta') and d.get('temes') and not cancons_soltes(artistes.get(str(d.get('artista')), ''), d.get('titol', ''))
           and (not d.get('ver_rev') or d.get('ver_m') != d.get('nas_m') or d['ver_rev'] < vell
                # reedicions sense any (abans no es buscava als crèdits ni a MusicBrainz): un cop més (28/12/2026)
                or ((d.get('versio') or {}).get('re') and not d['versio'].get('any') and d.get('ver_any') != VER_ANY
                    and d.get('ver_pend') != AVUI))]      # MusicBrainz no ha respost avui: demà (el manteniment per voltes repetia els mateixos 100)
    cua.sort(key=lambda d: d.get('ver_pend') or '')     # els que esperen MusicBrainz, al final: no tapen la resta
    cua = cua[:n]
    if id_ is not None:     # «Completa aquest disc»: també quina edició és, encara que ja s'hagués mirat (28/12/2026)
        cua = [d for d in discs if str(d.get('id')) == str(id_) and d.get('carpeta') and d.get('temes')]
    if not cua:
        return 0
    resultat = {}
    for d in cua:
        try:
            resultat[d['id']] = detecta_versio(d)
        except Exception as e:
            log(f'  Edició: error {e!r} ({d.get("carpeta")})')
            if 'HTTP 4' not in repr(e) or 'HTTP 429' in repr(e):
                break           # sense internet o massa consultes seguides: es tornarà a mirar, no es dona per mirat
            resultat[d['id']] = None
    with comu.BLOC:
        discs = llegeix('discs.json', [])
        n_re = 0
        for d in discs:
            if d.get('id') in resultat:
                v = resultat[d['id']]
                d['ver_rev'], d['ver_m'], d['ver_any'] = AVUI, d.get('nas_m'), VER_ANY
                if v and v.get('any_font') == 'mb_pendent':
                    v['any_font'] = ''
                    d.pop('ver_any', None)          # MusicBrainz no ha respost: l'any de la reedició es torna a mirar
                    d['ver_pend'] = AVUI
                else:
                    d.pop('ver_pend', None)
                if v:
                    d['versio'] = v
                    n_re += bool(v.get('re'))
                else:
                    d.pop('versio', None)
        desa('discs.json', discs)
    log(f'Edicions: {len(resultat)} discos mirats, {n_re} són reedicions')
    return len(resultat)


# ------------------------------------------------------------------ any de l'original (norma 27/12/2026)
# Ordre de l'Ignasi (27/12/2026): l'any de cada disc que estigui malament es corregeix sol, i la carpeta del NAS
# porta l'any bo. L'any de la fitxa és el de l'edició original (norma 14/11/2026): el de la versió principal
# (master) de Discogs i la primera edició del disc a MusicBrainz. És una excepció a «no sobreescriure».

ANY_VERSIO = 2          # quan canvia la manera de decidir l'any, es puja i tots els discos es tornen a mirar
_MB_RG = re.compile(r'release-group/([0-9a-f-]{36})')


def anys_fonts(d):
    """L'any de l'original segons cada font que ja té enllaçada la fitxa: {'Discogs': '1991', 'MusicBrainz': '1991'}.
    Discogs: l'any de la versió principal (master) de l'edició de la fitxa; si l'edició no té master, és l'única i
    val el seu any. MusicBrainz: la data de la primera edició del disc (release group). Només anys versemblants."""
    vots = {}
    if d.get('discogs_release'):
        r = DG.release(d['discogs_release']) or {}
        a = ''
        if r.get('master_id'):
            a = str((DG.api(f"/masters/{r['master_id']}") or {}).get('year') or '')[:4]
        elif r:
            a = str(r.get('any') or '')[:4]
        if comu.any_valid(a):
            vots['Discogs'] = a
    m = _MB_RG.search(str((d.get('fonts') or {}).get('MusicBrainz') or ''))
    if m:
        # si MusicBrainz no respon (pausa després d'un 503, saturat, error de xarxa), es decideix amb Discogs, com els
        # discos que només són a Discogs, i el disc es torna a mirar quan MusicBrainz respongui (28/12/2026: MusicBrainz
        # va estar tot un dia sense respondre i no es corregia cap any)
        try:
            g = fonts._mb(f'/release-group/{m.group(1)}', inc='url-rels') or {}
        except Exception as e:
            if not vots:
                raise
            log(f"  Any de l'original: MusicBrainz no respon ({e!r}); es decideix amb Discogs i es tornarà a mirar")
            vots['_sense_mb'] = True
            return vots
        a = str(g.get('first-release-date') or '')[:4]
        if comu.any_valid(a):
            vots['MusicBrainz'] = a
        # 29/12/2026 (Ignasi: «seria adient comparar amb la Wikipedia»): l'any de publicació a Wikidata, la base de
        # dades de la Wikipedia, del disc que enllaça MusicBrainz (el disc exacte, no es busca pel nom)
        try:
            a = fonts.wikidata_any(fonts._qid_wikidata(g.get('relations')))
            if comu.any_valid(a):
                vots['Wikipedia'] = a
        except Exception:
            pass
    return vots


def decideix_any(actual, vots):
    """('ok', any) si l'any de la fitxa és el d'alguna font; ('canvia', any) si totes les fonts diuen el mateix any i
    no és el de la fitxa; ('dubte', None) si les fonts no coincideixen i cap no diu el de la fitxa (no es toca);
    (None, None) si cap font en diu res."""
    anys = set(vots.values())
    actual = str(actual or '').strip()[:4]
    if not anys:
        return None, None
    if actual in anys:
        return 'ok', actual
    # 29/12/2026 (Ignasi: «m'ha fet canviar un munt de discos el seu any»): l'any només es canvia sol si com a mínim
    # dues fonts el diuen i totes coincideixen; amb una sola font (Discogs sol), només s'avisa
    if len(anys) == 1 and (len(vots) >= 2 or not actual):       # un any buit s'omple amb una sola font
        return 'canvia', anys.pop()
    return 'dubte', None


def clau_fonts_any(d):
    """Les fonts enllaçades: si canvien (el disc es troba o es corregeix), l'any es torna a mirar."""
    return f"{d.get('discogs_release') or ''}|{(d.get('fonts') or {}).get('MusicBrainz') or ''}"


def copia_anys_abans(discs):
    """El primer cop, una còpia de l'any de cada disc abans de corregir-lo (per poder-ho desfer)."""
    fetes = llegeix('migracions.json', {})
    if fetes.get('anys_original'):
        return
    copia = os.path.join(comu.COPIES, 'anys-discs-abans.json')
    if not os.path.exists(copia):
        with open(copia, 'w', encoding='utf-8') as f:
            json.dump({str(d.get('id')): d.get('any') or '' for d in discs}, f, ensure_ascii=False)
    fetes['anys_original'] = AVUI
    desa('migracions.json', fetes)


def aplica_any(d, estat, nou, vots):
    """Desa el resultat de `decideix_any()` a la fitxa. Torna True si l'any ha canviat."""
    d['any_v'], d['any_rev'], d['any_src'] = ANY_VERSIO, AVUI, clau_fonts_any(d)
    d['any_fonts'] = vots
    # 29/12/2026: «Deixa <any>» a l'avís de la fitxa (camp any_meu): l'Ignasi ha dit que aquest és l'any bo
    if estat in ('canvia', 'torna', 'dubte') and str(d.get('any_meu') or '') and str(d.get('any_meu')) == str(d.get('any') or '')[:4]:
        d.pop('any_dub', None)
        return False
    d.pop('any_dub', None)
    if estat == 'torna':
        # l'any que el programa havia posat amb una sola font, o amb fonts que no coincideixen, torna al d'abans
        vell = str(d.get('any') or '')
        d['any'] = nou
        d['auto'] = [x for x in d.get('auto') or [] if x != 'any']
        d.pop('any_abans', None)
        d.pop('any_ok', None)
        e2, n2 = decideix_any(nou, vots)
        if e2 == 'ok':
            d['any_ok'] = n2
        else:
            d['any_dub'] = vots
        fonts_txt = ', '.join(f'{k} {v}' for k, v in vots.items())
        log(f"  Any de «{d.get('titol', '')}»: {vell} -> {nou} (torna l'any d'abans: no hi ha dues fonts que coincideixin; {fonts_txt})")
        try:
            with open(os.path.join(comu.DADES, 'anys_corregits.txt'), 'a', encoding='utf-8') as f:
                f.write(f"{AVUI}\t{d.get('id')}\t{d.get('titol', '')}\t{vell}\t{nou}\ttornat ({fonts_txt})\n")
        except OSError:
            pass
        return True
    if estat == 'ok':
        d['any_ok'] = nou
        return False
    if estat == 'dubte':
        d['any_dub'] = vots
        d.pop('any_ok', None)
        return False
    if estat != 'canvia':
        d.pop('any_ok', None)
        return False
    vell = str(d.get('any') or '')
    d.setdefault('any_abans', vell)
    d['any'] = nou
    d['any_ok'] = nou
    d['auto'] = sorted(set(d.get('auto') or []) | {'any'})
    fonts_txt = ', '.join(f'{k} {v}' for k, v in vots.items())
    log(f"  Any de «{d.get('titol', '')}»: {vell or '(buit)'} -> {nou} ({fonts_txt}); la carpeta es reanomenarà amb el NAS connectat")
    try:
        with open(os.path.join(comu.DADES, 'anys_corregits.txt'), 'a', encoding='utf-8') as f:
            f.write(f"{AVUI}\t{d.get('id')}\t{d.get('titol', '')}\t{vell}\t{nou}\t{fonts_txt}\n")
    except OSError:
        pass
    return True


def revisa_anys(n=200, id_=None):
    """Cada nit, una tanda de discos trobats a Discogs o MusicBrainz: si l'any de la fitxa no és el de l'original,
    es corregeix (`decideix_any()`), i el guardià del format posa l'any bo a la carpeta del NAS. Primer els discos
    on l'any ja sembla diferent (edició de Discogs o nom de la carpeta). Cada disc es mira un cop (`any_v`), i torna
    a mirar-se si canvien les fonts enllaçades: si després el canvies a mà, es queda el teu."""
    with comu.BLOC:
        discs = llegeix('discs.json', [])
    artistes = llegeix('artistes.json', {})
    copia_anys_abans(discs)

    def sembla_diferent(d):
        a = str(d.get('any') or '')[:4]
        o = str((d.get('versio') or {}).get('orig') or '')[:4]
        m = CARPETA.match(d.get('carpeta') or '')
        return not a or (o and o != a) or (m and m.group(2) != a)

    if id_:
        cua = [d for d in discs if str(d.get('id')) == str(id_)]
    else:
        cua = [d for d in discs if (d.get('any_v') != ANY_VERSIO or d.get('any_src') != clau_fonts_any(d))]
        cua.sort(key=lambda d: (d.get('any_abans') is None, not sembla_diferent(d)))     # primer els ja canviats
    cua = [d for d in cua if (d.get('discogs_release') or (d.get('fonts') or {}).get('MusicBrainz'))
           and not cancons_soltes(artistes.get(str(d.get('artista')), ''), d.get('titol', ''))][:n]
    if not cua:
        return 0
    resultat = {}
    for d in cua:
        try:
            vots = anys_fonts(d)
        except fonts.MBEnPausa:
            continue            # només hi ha MusicBrainz i està en pausa: es mirarà un altre dia
        except Exception as e:
            log(f'  Any de l\'original: error {e!r} («{d.get("titol", "")}»); la resta es mirarà un altre dia')
            break
        sense_mb = bool(vots.pop('_sense_mb', None))
        estat, nou = decideix_any(d.get('any'), vots)
        # un any que el programa ja havia canviat (`any_abans`) es torna a jutjar des de l'any que hi havia: si ara no
        # hi ha dues fonts que coincideixin en el canvi, torna l'any d'abans (29/12/2026)
        if d.get('any_abans') is not None and 'any' in (d.get('auto') or []) and str(d.get('any') or '') == str(d.get('any_ok') or '') \
                and str(d.get('any_abans') or '') != str(d.get('any') or '') and comu.any_valid(str(d.get('any_abans') or '')[:4]):
            e2, n2 = decideix_any(d['any_abans'], vots)
            if not (e2 == 'canvia' and n2 == str(d.get('any'))[:4]):
                if sense_mb:
                    continue        # MusicBrainz no respon: no es pot jutjar; es mirarà quan respongui (no es torna res)
                estat, nou = 'torna', str(d['any_abans'])
        resultat[d['id']] = (d.get('any'), clau_fonts_any(d), vots, sense_mb, estat, nou)
    canviats = dubtes = 0
    with comu.BLOC:
        discs = llegeix('discs.json', [])
        for d in discs:
            if d.get('id') in resultat:
                abans, src, vots, sense_mb, estat, nou = resultat[d['id']]
                if d.get('any') != abans or clau_fonts_any(d) != src:
                    continue            # l'has canviat mentrestant: mana el teu
                canviats += aplica_any(d, estat, nou, vots)
                if sense_mb:
                    d['any_src'] = src + '|sense MusicBrainz'    # es tornarà a mirar quan MusicBrainz respongui
                dubtes += estat == 'dubte'
        desa('discs.json', discs)
    log(f"Any de l'original: {len(resultat)} discos mirats, {canviats} corregits"
        + (f", {dubtes} on les fonts no coincideixen (no es toquen)" if dubtes else ''))
    return len(resultat)


def cua_guionet(titols, nom_art):
    """Reparació (07/12/2026): grups amb un guionet al nom («Lo-Pro»). Abans el programa partia «Lo-Pro - Battle Song»
    pel guionet i deixava el tema «Pro - Battle Song». Si la majoria dels temes (60 %) comencen amb el tros del nom
    del grup que va després del guionet seguit de « - », se'n treu. Torna els títols (iguals si no hi ha res a fer)."""
    m = re.search(r'\w[-–—](\w[^-–—]*)$', str(nom_art or '').strip())
    if not m or not titols:
        return list(titols)
    rx = re.compile(r'^' + re.escape(m.group(1).strip()) + r'\s+[-–—]\s+(\S.*)$', re.I)
    plens = [t for t in titols if str(t).strip()]
    if len(plens) < 2 or sum(1 for t in plens if rx.match(str(t).strip())) < max(2, 0.6 * len(plens)):
        return list(titols)
    return [rx.match(str(t).strip()).group(1) if rx.match(str(t).strip()) else t for t in titols]


def neteja_temes_fitxa(d, nom_art, ruta=None):
    """Temes de la fitxa trets dels noms dels arxius amb el nom del grup davant («Dozer - Rising»): passen al títol net
    (`comu.neteja_titols_temes()`) i la carpeta es torna a formatar perquè els arxius es diguin igual. Només si els temes
    els va posar el programa i no els has canviat (la firma `nas_t` coincideix, o són els mateixos noms que els arxius
    de la carpeta). Les carpetes «Varios» de cançons soltes no es toquen. Torna True si ha canviat res."""
    temes = d.get('temes') or []
    # un senzill d'un sol tema també («Honeybrains MP3-320», 27/12/2026): amb un tema només es treu format i bitrate
    if 'temes' not in (d.get('auto') or []) or not temes or cancons_soltes(nom_art, d.get('titol', '')):
        return False
    titols = [t[1] if len(t) > 1 else '' for t in temes]
    nets = comu.neteja_titols_temes(titols, nom_art, d.get('titol', ''))
    if nets == titols:
        nets = cua_guionet(titols, nom_art)
    if nets == titols:
        return False
    meus = d.get('nas_t') != firma_temes(temes)
    if meus and ruta:
        try:
            meus = [N(t[1]) for t in temes_de_noms(arxius_de(ruta))] != [N(t) for t in titols]
        except OSError:
            return False
    if meus:
        return False        # l'Ignasi els ha corregit a mà: no es toquen
    abans = firma_temes(temes)
    for t, x in zip(temes, nets):
        if len(t) > 1:
            t[1] = x
    if d.get('nas_t') == abans or meus is False:
        d['nas_t'] = firma_temes(temes)
    d.pop('fmt_m', None)        # la carpeta es torna a formatar: els arxius també perden el nom del grup davant
    log(f"  Temes sense el nom del grup davant: «{nom_art} - {d.get('titol', '')}» («{titols[0]}» -> «{nets[0]}»)")
    return True


def passa_estrelles(x, w):
    """Les estrelles (★) dels temes de la fitxa que se'n va passen als mateixos temes de la que es queda."""
    tw = [destacat(t) for t in w.get('temes') or []]
    canvi = False
    for t in x.get('temes') or []:
        t = destacat(t)
        if not t[6]:
            continue
        o = next((u for u in tw if comu.tema_igual(u[1], t[1])), None)
        if o is not None and not o[6]:
            o[6] = t[6]
            canvi = True
    if canvi:
        w['temes'] = tw


MARCA_TITOL = re.compile(r'[\s\-–—(\[]*\b(?:CD|Disc|Disco|Disk)\s*(\d{1,2})\s*[)\]]?\s*$', re.I)


def disc_del_titol(t):
    """«Mellon Collie and the Infinite Sadness - CD2» -> («Mellon Collie and the Infinite Sadness», 2); sense marca, (t, 0)."""
    m = MARCA_TITOL.search(str(t or ''))
    return (str(t)[:m.start()].strip(), int(m.group(1))) if m else (str(t or '').strip(), 0)


def ajunta_discs_partits(discs, orfes, artistes, arrel):
    """Disc doble que tenia una fitxa per CD («... - CD1» i «... - CD2»): si has ajuntat els arxius en una sola
    carpeta, la fitxa del CD que s'ha quedat sense carpeta s'ajunta amb la que l'ha adoptat. Els temes de cada CD
    queden marcats amb el seu disc i res del que has escrit es perd (omple només els camps buits).
    Torna les fitxes que s'han ajuntat (per treure-les de la llista)."""
    fora = []
    for x in list(orfes):
        base, k = disc_del_titol(x.get('titol'))
        if not k:
            continue
        art = N(artistes.get(str(x.get('artista')), ''))
        temes_x = [destacat(t) for t in x.get('temes') or []]
        for w in discs:
            if w is x or id(w) in map(id, fora) or not w.get('carpeta') or w in orfes \
                    or N(artistes.get(str(w.get('artista')), '')) != art:
                continue
            base_w, k_w = disc_del_titol(w.get('titol'))
            if net_titol(base_w) != net_titol(base) or k_w:
                continue
            ruta = os.path.join(arrel, w['carpeta'])
            if not os.path.isdir(ruta) or not mateixos_temes(temes_x, temes_de_noms(arxius_de(ruta))):
                continue
            # la fitxa que es queda: els seus temes són d'un altre CD (el que tenia abans, o l'1)
            temes_w = [destacat(t) for t in w.get('temes') or []]
            # la columna del disc pot portar una marca antiga de l'Access («*», una cara): si no diu cap CD, mana el títol
            es_cd = lambda L: any(re.match(r'^CD\s*\d+$', str(t[3]).strip(), re.I) for t in L)
            if temes_x and not es_cd(temes_x):
                for t in temes_x:
                    t[3] = f'CD{k}'
            if temes_w and not es_cd(temes_w):
                kw = 1 if k != 1 else 2
                for t in temes_w:
                    t[3] = f'CD{kw}'
            vistos = {(str(t[3]), str(t[0]).strip(), N(t[1])) for t in temes_w}
            temes_w += [t for t in temes_x if (str(t[3]), str(t[0]).strip(), N(t[1])) not in vistos]
            num = lambda t: int(re.sub(r'\D', '', str(t[0])) or 10 ** 4)
            temes_w.sort(key=lambda t: (int(re.sub(r'\D', '', str(t[3])) or 0), num(t)))
            firma_abans = firma_temes(w.get('temes') or [])
            w['temes'] = temes_w
            if w.get('nas_t') == firma_abans:
                w['nas_t'] = firma_temes(temes_w)
            for c in CAMPS_MEUS:
                if c != 'temes' and x.get(c) and not w.get(c):
                    w[c] = x[c]
            for i in x.get('interprets') or []:
                if i not in (w.get('interprets') or []):
                    w.setdefault('interprets', []).append(i)
            for sp in suports(x):
                afegeix_suport(w, sp)
            w.pop('fmt_m', None)        # els arxius es tornaran a anomenar amb «Disc 1» / «Disc 2»
            fora.append(x)
            orfes.remove(x)
            nom = artistes.get(str(x.get('artista')), '')
            log(f"NAS: «{nom} - {x.get('titol', '')}» s'ajunta amb «{nom} - {w.get('titol', '')}» (els CD són a la mateixa carpeta)")
            try:
                with open(os.path.join(comu.DADES, 'duplicats_informe.txt'), 'a', encoding='utf-8') as fh:
                    fh.write(f"\n{datetime.datetime.now():%Y-%m-%d %H:%M}\n«{nom} - {x.get('titol', '')}» + «{nom} - {w.get('titol', '')}»"
                             f"  →  queda «{nom} - {w.get('titol', '')}» (disc doble en una sola carpeta)\n")
            except OSError:
                pass
            break
    return fora


# nom d'arxiu amb el format «Artista - Disc - 01 - Cançó» (o «… - Disc 2 - 01 - …»): el disc de cada arxiu
_ARXIU_DISC = re.compile(r'^(.+?)\s+[-–—]\s+(.+?)\s+[-–—]\s+(?:(?:Disc|CD)\s*\d{1,2}\s+[-–—]\s+)?\d{1,3}\s+[-–—]\s+\S.*$', re.I)


def discs_dins_carpeta(arxius):
    """Una carpeta amb diversos discos barrejats (27/12/2026, Ignasi: «els de Royal Blood estan malament»: la carpeta
    «Royal Blood» portava 52 arxius de 6 discos, «Royal Blood - Typhoons - 01 - Trouble's Coming FLAC 24bit.flac»,
    «Royal Blood - How Did We Get So Dark - 01 - …»). Només pels noms dels arxius, sense obrir-los: tots han de tenir
    el format «Artista - Disc - 01 - Cançó», el mateix artista, i almenys 2 discos de 3 arxius o més. Els discos dobles
    («Disc 2», «CD2») i les notes d'edició del nom («(Deluxe)») no compten com a disc diferent. Torna
    {títol del disc: [arxius]} (un sol disc, o si no ho té tot clar: {})."""
    grups, arts = {}, set()
    for sub, a in arxius:
        if sub:
            return {}           # ja està en subcarpetes: no es toca
        m = _ARXIU_DISC.match(os.path.splitext(a)[0])
        if not m:
            return {}
        disc = re.sub(r'\s*[-–—]?\s*(?:Disc|CD)\s*\d{1,2}$', '', m.group(2).strip(), flags=re.I)
        arts.add(N(m.group(1)))
        k = NT(disc)
        if not k:
            return {}
        grups.setdefault(k, [disc, []])[1].append(a)
    if len(arts) != 1 or sum(1 for _, fs in grups.values() if len(fs) >= 3) < 2:
        return {}
    # parts d'un mateix disc («Southern Rock Opera - Act 1» i «… - Act 2», «Pride & Glory» i «Pride & Glory - Bonus
    # CD»): si dos discos comencen igual abans d'un guió, no són discos diferents i no es toca res
    bases = [NT(re.split(r'\s[-–—]\s', nom)[0]) for nom, _ in grups.values()]
    if len(set(bases)) != len(bases):
        return {}
    return {nom: fs for nom, fs in grups.values()}


def parteix_carpetes_discs(arrel):
    """Les carpetes noves del NAS amb diversos discos dins (`discs_dins_carpeta()`) es parteixen: una carpeta
    «Artista - Disc» per a cada disc (l'any el posarà després `posa_any_carpeta()`, quan el disc estigui trobat), i
    cada disc tindrà la seva fitxa a la lectura del NAS. Si ja existeix una carpeta amb aquest nom, aquell disc es
    queda on és i va a l'informe. La carpeta, buida, va a «.Paperera duplicats <data>». Una fitxa que apuntava a la
    carpeta passa a la del seu disc i en torna a llegir els temes. Només amb el NAS connectat; mai s'obre cap arxiu.
    Torna quantes carpetes ha partit."""
    if not comu.nas_connectat():
        return 0
    fetes = 0
    with comu.BLOC:
        discs = llegeix('discs.json', [])
        artistes = llegeix('artistes.json', {})
        ig = set(llegeix('ignorats.json', {}).get('carpetes', []))
        canvi = False
        for e in os.scandir(arrel):
            if not e.is_dir() or e.name.startswith('.') or CARPETA.match(e.name):
                continue
            try:
                arxius = arxius_de(e.path)
            except OSError:
                continue
            grups = discs_dins_carpeta(arxius)
            if not grups:
                continue
            art = _ARXIU_DISC.match(os.path.splitext(next(iter(grups.values()))[0])[0]).group(1).strip()
            if cancons_soltes(art, e.name):
                continue
            log(f"  NAS: la carpeta «{e.name}» porta {len(grups)} discos: {', '.join(grups)}")
            moguts = {}
            for disc, fs in grups.items():
                desti = nom_carpeta(f'{comu.art_carpeta(art)} - {disc}')
                ruta = os.path.join(arrel, desti)
                if os.path.exists(ruta) and desti.lower() != e.name.lower():
                    log(f"  NAS: no parteixo «{disc}» de «{e.name}»: ja hi ha una carpeta «{desti}»")
                    continue
                try:
                    os.makedirs(ruta, exist_ok=True)
                    for f in fs:
                        os.rename(os.path.join(e.path, f), os.path.join(ruta, f))
                except OSError as er:
                    log(f"  NAS: ara no puc partir «{e.name}» ({er}); s'hi tornarà a provar")
                    break
                moguts[disc] = desti
            if not moguts:
                continue
            fetes += 1
            try:
                with open(os.path.join(comu.DADES, f'duplicats_moguts_{AVUI}.txt'), 'a', encoding='utf-8') as r:
                    for disc, desti in moguts.items():
                        r.write(f'{datetime.datetime.now():%H:%M:%S}\tcarpeta amb diversos discos\t{e.name}\t-> {desti}\n')
            except OSError:
                pass
            # la carpeta, si ja no hi queda música, a la paperera (les imatges i les llistes que hi quedin van amb ella)
            if not arxius_de(e.path):
                paperera = carpeta_paperera(arrel)
                try:
                    os.makedirs(paperera, exist_ok=True)
                    d_pap = desti_paperera(paperera, e.name, e.path)
                    if os.path.exists(d_pap):
                        d_pap = f'{d_pap} ({int(time.time())})'
                    os.rename(e.path, d_pap)
                except OSError as er:
                    log(f"  NAS: ara no puc moure la carpeta buida «{e.name}» a la paperera ({er})")
            # la fitxa de la carpeta: a la carpeta del seu disc, i en torna a llegir els temes
            for d in discs:
                if d.get('carpeta') != e.name:
                    continue
                nou = next((c for disc, c in moguts.items() if NT(disc) == NT(d.get('titol'))), None)
                if nou:
                    d['carpeta'] = nou
                    for k in ('fmt_m', 'dup_m', 'dfm_m', 'nas_m'):
                        d.pop(k, None)
                    marca_rellegeix(d)
                    canvi = True
                    log(f"  NAS: la fitxa «{artistes.get(str(d.get('artista')), '')} - {d.get('titol')}» passa a «{nou}»")
            log(f"  NAS: «{e.name}» partida en {len(moguts)} carpetes: {', '.join(moguts.values())}")
        if canvi:
            desa('discs.json', discs)
    return fetes


def llegeix_nas():
    arrel = CFG.get('carpeta_musica', r'C:\SynologyMusic\Mi Musica')
    if not os.path.isdir(arrel):
        log(f'No trobo la carpeta de música: {arrel}')
        return
    estat('Llegint la carpeta de música…')
    # 27/12/2026: una carpeta amb diversos discos barrejats («Royal Blood», 6 discos) es parteix abans de llegir-la
    try:
        parteix_carpetes_discs(arrel)
    except Exception as e:
        log(f'  NAS: error partint carpetes amb diversos discos {e!r}')
    artistes = llegeix('artistes.json', {})
    discs = llegeix('discs.json', [])
    abans_tot = instantania(discs)
    per_carpeta = {d.get('carpeta'): d for d in discs if d.get('carpeta')}
    descartades = set(llegeix('ignorats.json', {}).get('carpetes', []))
    carpetes = {e.name for e in os.scandir(arrel) if e.is_dir()}
    # discos que apunten a una carpeta que ja no existeix (perquè l'has reanomenada)
    fiable = len(carpetes) >= 0.5 * len(per_carpeta)
    orfes = [d for d in discs if d.get('carpeta') and d['carpeta'] not in carpetes] if fiable else []
    per_art = {}
    for d in discs:
        per_art.setdefault(N(artistes.get(str(d['artista']), '')), []).append(d)
    nous = 0
    for e in os.scandir(arrel):
        if not e.is_dir() or e.name in per_carpeta or e.name.startswith('.') or e.name in descartades:
            continue
        arxius = arxius_de(e.path)          # només llista noms
        if not arxius:
            continue
        art, any_, tit = parteix_carpeta(e.name)
        sup = sorted({EXT[os.path.splitext(f)[1].lower()] for _, f in arxius})
        # carpeta reanomenada? el disc antic passa a apuntar a la nova i agafa els noms corregits
        vell = next((x for x in orfes if mateix_disc(artistes.get(str(x['artista']), ''), x.get('titol'), art, tit)), None) \
            or next((x for x in orfes if N(artistes.get(str(x['artista']), '')) == N(art)
                     and mateixos_temes(x.get('temes'), temes_de_noms(arxius))), None) \
            or next((x for x in orfes if temes_equivalents(x.get('temes'), temes_de_noms(arxius))), None)
        if vell:
            orfes.remove(vell)
            antic = f"{artistes.get(str(vell['artista']), '')} - {vell.get('titol', '')}"
            vell['carpeta'] = e.name
            vell['artista'] = id_artista(art, artistes)
            vell['titol'] = tit
            if any_ and not vell.get('any'):
                vell['any'] = any_
            if not vell.get('fonts'):
                vell['reintenta'] = True
            log(f'NAS: carpeta reanomenada, «{antic}» ara és «{art} - {tit}»')
            continue
        cands = per_art.get(N(art), [])
        d = next((x for x in cands if N(x.get('titol')) == N(tit)), None) or \
            next((x for x in cands if sim(x.get('titol'), tit) > 0.85 and not x.get('carpeta')), None)
        if d:
            d['carpeta'] = e.name
            for s in sup:
                if afegeix_suport(d, s):
                    d['auto'] = sorted(set(d.get('auto', [])) | {'suport'})
            if not d.get('temes'):
                d['temes'] = temes_de_noms(arxius)
                d['auto'] = sorted(set(d.get('auto', [])) | {'temes'})
                d['nas_t'], d['nas_m'] = firma_temes(d['temes']), e.stat().st_mtime
            continue
        dates = [datetime.date.fromtimestamp(e.stat().st_mtime).isoformat()]
        d = {'id': 'nas' + str(int(time.time() * 1000)) + str(nous), 'artista': id_artista(art, artistes), 'titol': tit,
             'suport': ', '.join(sup), 'data': dates[0], 'estat': 'pendent', 'carpeta': e.name,
             'temes': temes_de_noms(arxius), 'interprets': [], 'auto': ['titol', 'suport', 'temes', 'data'] + (['any'] if any_ else [])}
        d['nas_t'], d['nas_m'] = firma_temes(d['temes']), e.stat().st_mtime
        if any_:
            d['any'] = any_
        discs.append(d)
        per_art.setdefault(N(art), []).append(d)
        nous += 1
    # disc doble amb una fitxa per CD i els arxius ajuntats en una sola carpeta: una sola fitxa
    if orfes:
        try:
            fora = {id(x) for x in ajunta_discs_partits(discs, orfes, artistes, arrel)}
            if fora:
                discs[:] = [x for x in discs if id(x) not in fora]
        except Exception as e:
            log(f'NAS: error ajuntant discos dobles {e!r}')
    # discos amb els temes trets dels noms dels arxius: si has canviat els arxius, es tornen a llegir
    mtimes = {e.name: e.stat().st_mtime for e in os.scandir(arrel) if e.is_dir()}
    relleguts = []
    for d in discs:
        c = d.get('carpeta')
        # també els que es van llegir sense número de pista i ara se'n sap llegir («Sponge_Recuerda Tu Muerte_01_Beef
        # Relief», «(01) [California Breed] The Way»): una manera nova de llegir els noms val per a les fitxes velles
        baixos = any(len(t) > 1 and not str(t[0]).strip() and num_titol(str(t[1]))[0] for t in d.get('temes', []))
        if c in mtimes and 'temes' in d.get('auto', []) and (d.get('rellegeix') or (
                d.get('nas_t') == firma_temes(d.get('temes', [])) and (d.get('nas_m') != mtimes[c] or baixos))):
            if d.pop('rellegeix', None):
                for k in ('falten', 'falt_rev'):
                    d.pop(k, None)      # els temes que falten es tornen a calcular amb la llista nova
                d['reintenta'] = True
            try:
                if relleeix_temes(d, os.path.join(arrel, c), mtimes[c]):
                    relleguts.append(f"{artistes.get(str(d['artista']), '')} - {d.get('titol', '')}")
            except OSError as e:
                log(f'NAS: no puc llegir {c} ({e})')
    # el suport digital (MP3, FLAC…) és el dels arxius que hi ha ara a la carpeta, si el va posar el programa
    # (27/12/2026, Royal Blood 2014 deia «MP3 · FLAC» després d'ajuntar la fitxa de la carpeta barrejada i treure el FLAC)
    try:
        canviats = suport_de_carpetes(discs, arrel, mtimes, artistes)
        if canviats:
            log(f"NAS: suport tornat a mirar als arxius: {'; '.join(canviats[:20])}"
                + (f' i {len(canviats) - 20} més' if len(canviats) > 20 else ''))
    except Exception as e:
        log(f'NAS: error mirant el suport dels arxius {e!r}')
    desa_fusionant(discs, abans_tot)
    log(f'NAS: {nous} discos nous')
    if relleguts:
        log(f"NAS: temes tornats a llegir dels arxius: {'; '.join(relleguts)}")


def suport_de_carpetes(discs, arrel, mtimes, artistes):
    """El suport digital de la fitxa (mp3, flac, aac…) passa a ser el dels arxius de la seva carpeta, si el suport el
    va posar el programa (`auto`). El CD i el vinil no es toquen. Cada carpeta només es mira quan canvia (`sup_m`).
    Torna la llista dels discos canviats."""
    digitals = set(EXT.values())
    out = []
    for d in discs:
        c = d.get('carpeta')
        if c not in mtimes or 'suport' not in (d.get('auto') or []) or d.get('sup_m') == mtimes[c]:
            continue
        try:
            arxius = arxius_de(os.path.join(arrel, c))
        except OSError:
            continue
        ara = sorted({EXT[os.path.splitext(f)[1].lower()] for _, f in arxius if os.path.splitext(f)[1].lower() in EXT})
        d['sup_m'] = mtimes[c]
        if not ara:
            continue
        abans = suports(d)
        nou = [x for x in abans if x not in digitals or x in ara] + [x for x in ara if x not in abans]
        if nou != abans:
            d['suport'] = ', '.join(nou)
            out.append(f"{artistes.get(str(d.get('artista')), '')} - {d.get('titol', '')} "
                       f"({', '.join(abans)} -> {', '.join(nou)})")
    return out


def _temes_antics(arxius):
    """Com llegia els temes la versió anterior (per reconèixer els que encara són els noms dels arxius)."""
    out = []
    for sub, a in sorted(arxius):
        m = re.search(r'(?:^|- )(\d{1,3})\s*[-.]\s*(.+)$', os.path.splitext(a)[0])
        out.append(m.group(2).strip() if m else os.path.splitext(a)[0])
    return out


def arregla_noms_nas():
    """Un sol cop: (1) artistes creats amb l'any enganxat perquè la carpeta duia un guió llarg
    («Jan Stenfors – 1996 - Vinegar Blood»); (2) temes llegits dels noms dels arxius que van quedar sense número
    o desordenats; (3) les recomanacions dels discos nous es tornen a buscar (ara també amb els discos de Last.fm)."""
    fetes = llegeix('migracions.json', {})
    if fetes.get('noms_nas'):
        return
    arrel = CFG.get('carpeta_musica', r'C:\SynologyMusic\Mi Musica')
    if not os.path.isdir(arrel):
        return          # sense la carpeta de música, ja es farà un altre dia
    with comu.BLOC:
        artistes = llegeix('artistes.json', {})
        discs = llegeix('discs.json', [])
        log_ = []
        for k, nom in list(artistes.items()):
            m = re.match(r'^(.+?)\s*[–—]\s*(\d{4})$', nom)
            if not m:
                continue
            bo = m.group(1).strip()
            dest = next((k2 for k2, v in artistes.items() if k2 != k and N(v) == N(bo)), None)
            for d in discs:
                if str(d.get('artista')) == k:
                    if dest:
                        d['artista'] = dest
                    if not d.get('any'):
                        d['any'] = m.group(2)
                    d['reintenta'] = True
            if dest:
                del artistes[k]
            else:
                artistes[k] = bo
            log_.append(f'«{nom}» → «{bo}»')
        relleguts = 0
        for d in discs:
            c = d.get('carpeta')
            if not c or 'temes' not in d.get('auto', []) or d.get('nas_t'):
                continue
            ruta = os.path.join(arrel, c)
            if not os.path.isdir(ruta):
                continue
            try:
                arxius = arxius_de(ruta)
                temes = d.get('temes', [])
                de_noms = [t[1] for t in temes] == _temes_antics(arxius) or any(not str(t[0]).strip() for t in temes)
                if arxius and de_noms:
                    relleeix_temes(d, ruta, os.stat(ruta).st_mtime)
                    relleguts += 1
            except OSError:
                pass
        for d in discs:
            if d.get('data', '') >= '2026-10-20':
                d['reintenta'] = True
        desa('artistes.json', artistes)
        desa('discs.json', discs)
    if log_:
        log(f"NAS: artistes corregits: {'; '.join(log_)}")
    log(f'NAS: {relleguts} discos amb els temes tornats a llegir dels noms dels arxius')
    fetes['noms_nas'] = AVUI
    desa('migracions.json', fetes)


def temes_carpeta(d, complets=False):
    """Els títols dels temes de la carpeta del NAS (dels noms dels arxius, sense obrir-los), per comparar amb
    Discogs quan la fitxa no en té. Amb `complets`, tots els temes [número, títol, …], també els que no tenen títol."""
    c = d.get('carpeta')
    ruta = os.path.join(CFG.get('carpeta_musica', r'C:\SynologyMusic\Mi Musica'), c or '')
    if not c or not os.path.isdir(ruta):
        return []
    try:
        temes = temes_de_noms(arxius_de(ruta))
        if complets:
            return [list(t[:2]) if re.sub(r'[\W_]', '', t[1] or '') else [t[0], ''] for t in temes]
        return [t[1] for t in temes if t[1]]
    except OSError:
        return []


def destacat(t):
    """Els temes destacats (l'estrella «*» de l'Access, com els «picks» d'AllMusic) van a t[6] = 1, perquè t[3] és
    la cara o el CD del tema. Torna el tema allargat a 7 columnes."""
    t = list(t) + [''] * (6 - len(t)) + [0] * (7 - max(len(t), 6))
    if str(t[3]).strip() == '*':
        t[3], t[6] = '', 1
    return t


def migra_destacats():
    """Un sol cop: l'estrella dels temes destacats passa de la columna de la cara/CD (t[3]) a la seva (t[6])."""
    fetes = llegeix('migracions.json', {})
    if fetes.get('destacats'):
        return
    with comu.BLOC:
        discs = llegeix('discs.json', [])
        n = 0
        for d in discs:
            if any(len(t) > 3 and str(t[3]).strip() == '*' for t in d.get('temes') or []):
                d['temes'] = [destacat(t) if len(t) > 3 and str(t[3]).strip() == '*' else t for t in d['temes']]
                n += 1
        if n:
            desa('discs.json', discs)
    fetes['destacats'] = AVUI
    desa('migracions.json', fetes)
    log(f'Temes destacats: {n} discos amb l\'estrella a la seva columna')


MAX_DESTACATS = 3          # com els «picks» d'AllMusic: dos o tres temes per disc
PROP_DESTACAT = 0.4        # un tema és destacat si té com a mínim el 40 % de les escoltes del tema més escoltat del disc


def clau_tema(t):
    """«Tonight, Tonight (Remastered 2012)» -> «tonighttonight»: per comparar títols de temes."""
    return N(re.sub(r'\s*[\(\[][^\)\]]*[\)\]]|\s+-\s+.*(remaster|version|mix|live|edit).*$', '', str(t or ''), flags=re.I))


def destaca_temes(maxim=300, id_=None):
    """Els discos que no tenen cap tema destacat (★) en reben, com feia AllMusic: els temes del disc que més
    s'escolten a Last.fm (com a molt 3). Mai es toquen els discos on ja n'hi ha (les teves estrelles de l'Access o
    les que hagis posat tu). Cada disc es prova un cop (camp «dst»); es torna a provar al cap de 180 dies si no
    se n'ha trobat cap."""
    if not LFM:
        return 0
    fa180 = (datetime.date.today() - datetime.timedelta(days=180)).isoformat()
    artistes = llegeix('artistes.json', {})
    discs = llegeix('discs.json', [])
    cua = [d for d in discs if (str(d.get('id')) == str(id_) if id_ else True)
           and len(d.get('temes') or []) >= 2 and artistes.get(str(d.get('artista')))
           and not cancons_soltes(artistes.get(str(d.get('artista'))), d.get('titol'))
           and not any(len(t) > 6 and t[6] for t in d['temes']) and not any(len(t) > 3 and str(t[3]).strip() == '*' for t in d['temes'])
           and (id_ or not d.get('dst') or (d.get('dst_n') == 0 and d['dst'] < fa180))]
    if not id_:
        cua = cua[:maxim]
    if not cua:
        return 0
    estat('Buscant els temes destacats a Last.fm…')
    top, marcats, desador = {}, 0, Desador()
    try:
        for d in cua:
            nom = nom_cerca(artistes.get(str(d['artista']), ''))
            if nom not in top:
                try:
                    top[nom] = {}
                    for tit, n in fonts.lastfm_top_temes(nom, LFM):
                        k = clau_tema(tit)
                        if k and n > top[nom].get(k, 0):
                            top[nom][k] = n
                except Exception as e:
                    log(f'  Last.fm: error buscant els temes de {nom} ({e!r})')
                    break
            abans = json.loads(json.dumps(d))
            temes = [destacat(t) for t in d['temes']]
            esc = [(top[nom].get(clau_tema(t[1]), 0), i) for i, t in enumerate(temes)]
            esc = sorted((x for x in esc if x[0]), reverse=True)
            tria = [i for n, i in esc[:MAX_DESTACATS] if n >= PROP_DESTACAT * esc[0][0]] if esc else []
            for i in tria:
                temes[i][6] = 1
            if tria:
                d['temes'] = temes
                d['auto'] = sorted(set(d.get('auto', [])) | {'destacats'})
                marcats += 1
            d['dst'], d['dst_n'] = AVUI, len(tria)
            desador.afegeix(abans, d)
    finally:
        desador.desa()
    log(f'Temes destacats: {len(cua)} discos mirats a Last.fm, {marcats} amb temes destacats nous')
    return marcats


def unifica_variables():
    """«sin» i «sin bitrate» (bitrate variable) passen a «VBR»; després s'hi afegeix la mitjana: «VBR ~208»."""
    with comu.BLOC:
        discs = llegeix('discs.json', [])
        n = 0
        for d in discs:
            if str(d.get('bitrate') or '').strip().lower() in ('sin', 'sin bitrate', 'variable', 'vbr'):
                if d['bitrate'] != 'VBR':
                    d['bitrate'] = 'VBR'
                    d.pop('br', None)
                    n += 1
        if n:
            desa('discs.json', discs)
            log(f'Bitrate: {n} discos «sin» passen a «VBR» (la mitjana s\'hi afegirà a poc a poc)')


def completa_un_disc(id_, t0):
    """«Completa aquest disc» (29/12/2026, fase 2 del repàs d'agilitat; Ignasi: «està trigant moltíssim»): només
    aquell disc. Abans es feien primer una vintena de passos que repassen tot el catàleg (traduccions, estils,
    números de pista, migracions: cada un llegeix i desa discs.json sencer, i la tasca diària ja els fa) i, després
    del disc, el guardià de les 3.300 carpetes del NAS (30 s a 2 minuts). Ara: neteja del nom, el disc, l'any i
    l'edició, avís a la pàgina (`disc_llest`), i el guardià del NAS només si al disc li ha canviat l'artista, el
    títol, l'any o els temes, o la seva carpeta encara no té el format; després, estrelles i so d'aquell disc."""
    def el_disc():
        return next((json.loads(json.dumps(d)) for d in llegeix('discs.json', []) if str(d.get('id')) == str(id_)), None)

    def passos(*llista):
        for nom, pas in llista:
            try:
                pas()
            except Exception as e:
                log(f'{nom}: error {e!r}')

    # el guardià del NAS només cal si canvia un nom: el compositor i la ★ d'un tema no toquen cap carpeta ni arxiu
    # (29/12/2026: «Dig», 28 s de guardià només per haver afegit compositors)
    clau = lambda d: ([d.get(k) for k in ('artista', 'titol', 'any', 'carpeta', 'temes_corregits', 'ident_temes')]
                      + [[t[0], t[1], t[3] if len(t) > 3 else ''] for t in d.get('temes') or []]) if d else None

    def cal_edicio():
        # l'edició de la carpeta ja mirada fa menys de 30 dies i sense res pendent no es torna a mirar (6-8 consultes)
        d = el_disc() or {}
        v = d.get('versio') or {}
        return (not d.get('ver_rev') or d['ver_rev'] < fa_dies(30) or d.get('ver_m') != d.get('nas_m') or d.get('ver_pend')
                or (v.get('re') and not v.get('any')))
    fets = 0
    fonts.MB_FORCA = True       # un disc demanat a mà: s'insisteix més amb MusicBrainz (29/12/2026)
    fonts.MB_AVIS = lambda i, n: estat(f'MusicBrainz no respon; intent {i} de {n}…')
    try:
        abans = el_disc()
        passos(('Pendents', lambda: repara_pendents(id_)), ('Pendents', lambda: repara_artista_any(id_)),
               ('Caràtules no quadrades', lambda: revisa_caratules_girades(1, id_)))
        fets = tanda('disc', 1, id_)
        passos(("Any de l'original", lambda: revisa_anys(1, id_)))
        if cal_edicio():
            passos(('Edicions', lambda: revisa_versions(1, id_)))
        disc_llest(id_, abans or {})
        despres = el_disc()
        c = (despres or {}).get('carpeta')
        if despres and c and (clau(abans) != clau(despres) or not CARPETA.match(c) or despres.get('reanomena_nas')
                              or despres.get('carpeta_nova') or despres.get('arxius_pendents')):
            passos(('Estils', unifica_estils), ('NAS', reanomena_pendents), ('NAS', formata_tots))
        elif clau(abans) != clau(despres) or (abans or {}).get('estil') != (despres or {}).get('estil'):
            passos(('Estils', unifica_estils))
        passos(('Temes destacats', lambda: destaca_temes(1, id_)))

        def so_disc():
            import so
            if (llegeix('so.json', {}).get(str(id_)) or {}).get('v'):
                return                  # el so d'aquest disc ja és analitzat: no es torna a baixar
            so.analitza(id_=id_, estat=estat)
        passos(('So', so_disc))
        estat(f'Fet (disc): {fets} discos amb dades noves en {int(time.time() - t0)} s · {datetime.datetime.now():%d/%m %H:%M}')
    except Exception as e:
        log(f'ERROR general: {e!r}')
        estat(f'Error: {e}')
    finally:
        fonts._am_nav.tanca()


# Revisions de manteniment de la tasca diària: (nom, funció, clau del config.ini, discos per volta, necessita MusicBrainz)
def _passos_manteniment():
    return (('Temes que falten', revisa_falten, 'falten_per_nit', 150, True),
            ('Caràtules', revisa_caratules, 'caratules_per_nit', 100, False),
            ('Caràtules no quadrades', revisa_caratules_girades, 'caratules_per_nit', 100, False),
            ('Títols', revisa_titols, 'titols_per_nit', 100, False),
            ('Edicions', revisa_versions, 'edicions_per_nit', 100, False),
            ("Any de l'original", revisa_anys, 'anys_per_nit', 200, True),
            ('Estils per coincidència de fonts', revisa_estils, 'estils_per_nit', 200, True))


def manteniment(minuts):
    """Les revisions de manteniment per temps, no per quotes (29/12/2026, Ignasi: àgil i sense esperar dies).
    Abans cada revisió feia una quota fixa per nit (150 discos de «falten», 100 d'edicions, 200 d'anys…) encara que
    acabés en mitja hora: posar-se al dia volia setmanes. Ara la primera volta es fa sempre sencera, com abans, i
    després es continua fent voltes mentre quedi feina i temps (`manteniment_minuts` al config.ini, 90 per defecte;
    el botó «Posa't al dia», `aldia_minuts`, 480). Una revisió surt de la roda quan ja no té res a fer (torna menys
    discos que la quota) o falla; les que depenen de MusicBrainz se salten la volta si MusicBrainz és en pausa."""
    fi = time.time() + max(0, minuts) * 60
    viu = {p[0]: True for p in _passos_manteniment()}
    total = {p[0]: 0 for p in _passos_manteniment()}
    volta = 0
    while any(viu.values()) and volta < 40:
        volta += 1
        feina = False
        for nom, pas, clau, quota, vol_mb in _passos_manteniment():
            if not viu[nom]:
                continue
            if volta > 1:
                if time.time() >= fi:
                    viu[nom] = False
                    continue
                if vol_mb and comu.mb_caigut() > 0:
                    continue                    # MusicBrainz no respon ara: no s'hi insisteix, potser a la volta següent
            q = int(CFG.get(clau, quota) or quota)
            t = time.time()
            try:
                r = pas(q)
            except Exception as e:
                log(f'{nom}: error {e!r}')
                viu[nom] = False
                continue
            r = r if isinstance(r, int) and not isinstance(r, bool) else 0
            total[nom] += r
            if r < q or time.time() - t < 2:    # cua acabada (o no ha fet res): fora de la roda
                viu[nom] = False
            else:
                feina = True
        if not feina:
            break
    if volta > 1:
        log('Manteniment: ' + str(volta) + ' voltes (' + ', '.join(f'{k}: {v}' for k, v in total.items() if v) + ')')
    return sum(total.values())


def apunta_salut(mode, t0, fets=None, error=''):
    """Desa a `dades/salut.json` quan ha acabat cada feina i què ha fet (panell «Estat de la Discoteca», 29/12/2026)."""
    try:
        j = llegeix('salut.json', {})
        j[mode] = {'inici': datetime.datetime.fromtimestamp(t0).isoformat(timespec='seconds'),
                   'fi': datetime.datetime.now().isoformat(timespec='seconds'),
                   'min': round((time.time() - t0) / 60, 1), 'fets': fets, 'error': error, 'resum': resum() if not error else ''}
        desa('salut.json', j)
    except Exception as e:
        log(f'Estat de la Discoteca: error {e!r}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mode', default='nit')
    # mínim 300 discos per tanda fins que s'hagi repassat tota la col·lecció (es pot pujar a config.ini)
    ap.add_argument('--n', type=int, default=max(300, int(CFG.get('discos_per_tanda', 100) or 100)))
    ap.add_argument('--id')
    a = ap.parse_args()
    t0 = time.time()
    # una sola feina alhora (29/12/2026): la tasca diària espera que acabi la que corre (com a molt 3 hores); un
    # botó o el vigilant no s'esperen (ja ho farà la feina en marxa); «Completa aquest disc» fa només aquell disc
    if not comu.agafa_feina(a.mode, espera=3 * 3600 if a.mode in ('nit', 'tot') else 0):
        altra = comu.feina_en_marxa() or 'una altra feina'
        if a.mode == 'disc' and a.id:
            log(f'Completa aquest disc ({a.id}): «{altra}» és en marxa; només es completa el disc')
            estat(f'Completant el disc (la feina «{altra}» continua en marxa)…')
            try:
                comu.aplica_canvis_mobil()
                fonts.MB_FORCA = True       # l'has demanat tu: s'insisteix a MusicBrainz encara que hi hagi pausa
                fonts.MB_AVIS = lambda i, n: estat(f'MusicBrainz no respon; intent {i} de {n}…')
                abans_d = next((json.loads(json.dumps(d)) for d in llegeix('discs.json', []) if str(d.get('id')) == str(a.id)), {})
                tanda('disc', 1, a.id)
                disc_llest(a.id, abans_d)
            except Exception as e:
                log(f'Completa aquest disc: error {e!r}')
            estat('')
        else:
            log(f'«{a.mode}» no s\'ha fet: la feina «{altra}» encara és en marxa i ja ho farà')
        return
    # «Posa't al dia» (29/12/2026): el mateix que la tasca diària, però sense límit de discos i amb més temps
    # per a les revisions, fins que no quedi res pendent (botó d'Eines)
    aldia = a.mode == 'aldia'
    mode_dit = a.mode
    if aldia:
        a.mode, a.n = 'nit', max(a.n, 5000)
    try:
        comu.aplica_canvis_mobil()
    except Exception as e:
        log(f'Error incorporant canvis del mòbil: {e!r}')
    if a.mode == 'reanomena':
        # l'Ignasi acaba de canviar un títol a mà: només es reanomenen la carpeta i els arxius
        try:
            reanomena_pendents()
            formata_tots()
        except Exception as e:
            log(f'NAS: error reanomenant carpetes {e!r}')
        return
    if a.mode == 'estils':
        # només triar l'estil de cada disc per coincidència de fonts, una tanda de --n discos
        try:
            revisa_estils(a.n)
            unifica_estils()
        except Exception as e:
            log(f'Estils per coincidència de fonts: error {e!r}')
        return
    if a.mode == 'anys':
        # només corregir l'any de l'original, una tanda de --n discos, i posar-lo a les carpetes del NAS
        try:
            revisa_anys(a.n)
            formata_tots()
        except Exception as e:
            log(f"Any de l'original: error {e!r}")
        return
    if a.mode == 'edicions':
        # només mirar quina edició és cada disc (reedicions), una tanda de --n discos
        try:
            revisa_versions(a.n)
        except Exception as e:
            log(f'Edicions: error {e!r}')
        return
    if a.mode == 'disc' and a.id:
        return completa_un_disc(a.id, t0)
    try:
        migra_destacats()
    except Exception as e:
        log(f'Temes destacats: error {e!r}')
    try:
        tradueix_catala()
    except Exception as e:
        log(f'Català: error {e!r}')
    try:
        normalitza_notes()
    except Exception as e:
        log(f'Notes: error {e!r}')
    try:
        unifica_estils()
    except Exception as e:
        log(f'Estils: error {e!r}')
    try:
        unifica_variables()
    except Exception as e:
        log(f'Bitrate: error {e!r}')
    try:
        normalitza_numeros_tots()
    except Exception as e:
        log(f'Números de pista: error {e!r}')
    try:
        copia_estils_abans(llegeix('discs.json', []))     # abans que cap estil canviï per les fonts (un sol cop)
    except Exception as e:
        log(f'Estils: error fent la còpia {e!r}')
    try:
        # cada pas va per separat: si un falla (per exemple, sense internet), els altres es fan igualment
        # mode «nous» (29/12/2026): el llança sol la Discoteca quan apareixen carpetes noves a Mi Musica (llegir el NAS,
        # ajuntar fitxes, completar els discos nous i el guardià), sense esperar la tasca de les 14:30
        for modes, pas, nom in ((('nit', 'nas', 'nous'), llegeix_nas, 'NAS'), (('nit', 'discogs'), sincronitza_discogs, 'Discogs'),
                                (('nit', 'nas', 'duplicats', 'nous'), elimina_duplicats, 'Duplicats')):
            if a.mode in modes:
                try:
                    pas()
                except Exception as e:
                    log(f'{nom}: error {e!r}')
        try:
            reanomena_pendents()
        except Exception as e:
            log(f'NAS: error reanomenant carpetes {e!r}')
        # «Completa aquest disc» (28/12/2026, Ignasi: «per què triga tant a començar?»): el guardià del NAS repassa
        # les 3.500 carpetes (1-2 minuts) i es feia dues vegades, abans i després del disc. Ara, en aquest mode, només
        # es fa després del disc, que és quan pot haver canviat l'any, l'artista o el títol: el disc comença de seguida
        # i el guardià continua passant a cada execució
        if a.mode != 'disc':
            try:
                formata_tots()
            except Exception as e:
                log(f'NAS: error posant el format als arxius {e!r}')
        if a.mode == 'nit':
            # 29/12/2026 (revisió d'agilitat): els discos nous primer; abans esperaven les revisions de manteniment
            # (unes 2.000 consultes, 45-60 minuts). La tanda general de més avall fa la resta de la cua.
            try:
                fets_nous = tanda('nous', a.n)
            except Exception as e:
                fets_nous = 0
                log(f'Discos nous: error {e!r}')
            manteniment(int(CFG.get('aldia_minuts', 480) or 480) if aldia else int(CFG.get('manteniment_minuts', 90) or 90))
        try:
            arregla_noms_nas()
        except Exception as e:
            log(f'NAS: error arreglant noms {e!r}')
        try:
            marca_dobles()
        except Exception as e:
            log(f'Discos dobles: error {e!r}')
        try:
            deixa_allmusic()
        except Exception as e:
            log(f'AllMusic: error {e!r}')
        try:
            reintenta_fallats()
        except Exception as e:
            log(f'Fonts que no responien: error {e!r}')
        try:
            repara_guionet()
        except Exception as e:
            log(f'Grups amb guionet al nom: error {e!r}')
        try:
            rellegeix_ajuntades()
        except Exception as e:
            log(f'Carpetes ajuntades: error {e!r}')
        try:
            artistes_minuscules()
        except Exception as e:
            log(f'Artistes en minúscules: error {e!r}')
        try:
            titols_grup_featuring()
        except Exception as e:
            log(f'Títols amb el nom del grup: error {e!r}')
        fets = 0
        if a.mode == 'disc' and a.id:
            try:
                repara_pendents(a.id)       # «Completa aquest disc» també neteja el nom (05/12/2026)
                repara_artista_any(a.id)
            except Exception as e:
                log(f'Pendents: error netejant noms {e!r}')
            try:
                revisa_caratules_girades(1, a.id)   # i canvia la caràtula si és girada o no quadrada (27/12/2026)
            except Exception as e:
                log(f'Caràtules no quadrades: error {e!r}')
        if a.mode in ('nit', 'tot', 'pendents'):
            try:
                repara_pendents()
            except Exception as e:
                log(f'Pendents: error netejant noms {e!r}')
            try:
                neteja_artistes_notes()
            except Exception as e:
                log(f'Artistes amb notes al nom: error {e!r}')
            try:
                repara_artista_any()
            except Exception as e:
                log(f"Artistes que són un any: error {e!r}")
        # el botó «Busca discos nous al NAS» (mode «nas») també completa els discos nous que acaba de llegir (29/12/2026,
        # Ignasi: «si li he demanat jo que mirés el NAS amb el botó»): abans només els llegia i quedaven pendents fins
        # a la tasca de les 14:30. Només els nous (uns minuts), no tota la cua de pendents (mitja hora)
        if a.mode in ('nit', 'tot', 'pendents', 'disc', 'nous', 'nas'):
            fets = tanda({'nit': 'tot', 'nas': 'nous'}.get(a.mode, a.mode), a.n, a.id)
            if a.mode == 'nit':
                fets += fets_nous
            if a.mode == 'disc' and a.id:
                try:
                    revisa_anys(1, a.id)    # «Completa aquest disc» també corregeix l'any de l'original (27/12/2026)
                except Exception as e:
                    log(f"Any de l'original: error {e!r}")
                try:
                    revisa_versions(1, a.id)    # i quina edició és la de la carpeta, amb l'any (28/12/2026)
                except Exception as e:
                    log(f'Edicions: error {e!r}')
                disc_llest(a.id)
            try:
                unifica_estils()        # els estils dels discos nous, amb el mateix nom que els que ja hi ha
            except Exception as e:
                log(f'Estils: error {e!r}')
            # els discos nous ja tenen l'any: la carpeta passa a «Artista - Any - Títol» i els arxius, al format.
            # 29/12/2026: si el vigilant o el botó no han completat cap disc, el guardià ja ha passat fa un moment
            # i no es repeteix (es feia dues vegades seguides, 25 s cada una)
            try:
                if not (a.mode in ('nous', 'nas') and not fets):
                    formata_tots()
            except Exception as e:
                log(f'NAS: error posant el format als arxius {e!r}')
        if a.mode in ('nit', 'tot', 'perfil'):
            try:
                fets += perfil_lastfm(6000 if a.mode == 'perfil' else 600)
            except Exception as e:
                log(f'Perfil musical: error {e!r}')
        if a.mode in ('nit', 'tot', 'disc', 'destacats'):
            try:
                destaca_temes(a.n, a.id if a.mode == 'disc' else None)
            except Exception as e:
                log(f'Temes destacats: error {e!r}')
        # el so dels discos (mostres de 30 s d'Apple Music): 300 discos per tanda, com a màxim 90 minuts
        if a.mode in ('nit', 'tot', 'so', 'disc'):
            try:
                import so
                if a.mode == 'disc':
                    so.analitza(id_=a.id, estat=estat)
                else:
                    so.analitza(a.n, estat=estat)
            except Exception as e:
                log(f'So: error {e!r}')
        # relació de cada disc amb el seu àlbum del Plex (per a l'enllaç «Obre al Plex» del mòbil)
        if a.mode in ('nit', 'tot', 'plex'):
            try:
                import plex
                plex.mapeja_tots()
            except Exception as e:
                log(f'Plex: error {e!r}')
        estat(f'Fet ({mode_dit}): {fets} discos amb dades noves en {int((time.time() - t0) / 60)} min · {resum()} · {datetime.datetime.now():%d/%m %H:%M}')
        apunta_salut(mode_dit, t0, fets)
    except Exception as e:
        log(f'ERROR general: {e!r}')
        estat(f'Error: {e}')
        apunta_salut(mode_dit, t0, error=repr(e))
    finally:
        fonts._am_nav.tanca()


if __name__ == '__main__':
    main()
