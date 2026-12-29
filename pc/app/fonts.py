# -*- coding: utf-8 -*-
"""Consultes a AllMusic, Discogs, MusicBrainz, Last.fm i Apple Music."""
import json, os, re, time, difflib, random, urllib.request, urllib.parse, urllib.error, gzip, subprocess, sys

try:
    from bs4 import BeautifulSoup
except ImportError:   # primer cop: s'instal·la sol
    subprocess.check_call([sys.executable, '-m', 'pip', 'install', '--user', '--quiet', 'beautifulsoup4'])
    from bs4 import BeautifulSoup

import comu
from comu import N, NT, log

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/130.0 Safari/537.36')
_ultim = {}
API_RITME = ('api.discogs.com', 'musicbrainz.org', 'ws.audioscrobbler.com', 'coverartarchive.org', 'www.wikidata.org')
PAUSA = {'www.allmusic.com': 2.0, 'api.discogs.com': 1.05, 'www.discogs.com': 3.0,
         'ws.audioscrobbler.com': 0.25, 'music.apple.com': 2.0,
         'musicbrainz.org': 1.1, 'coverartarchive.org': 0.5, 'www.wikidata.org': 0.5}


try:
    from curl_cffi import requests as creq      # es connecta com un Chrome de veritat
except ImportError:
    try:
        subprocess.check_call([sys.executable, '-m', 'pip', 'install', '--user', '--quiet', 'curl_cffi'])
        from curl_cffi import requests as creq
    except Exception:
        creq = None
_sessio = creq.Session(impersonate='chrome') if creq else None


class ErrorHTTP(Exception):
    def __init__(self, code):
        super().__init__(f'HTTP {code}')
        self.code = code


_refusat = {}       # Last.fm: si refusa la clau (HTTP 403), no s'hi torna en tota l'execució (07/12/2026)
_LFM_REFUSAT = os.path.join(comu.CONFIG_DIR, 'lastfm_refusat.txt')


def _lastfm_refusat(marca=False):
    """Last.fm és de pagament des de l'1/12/2026 i refusa la clau (403). Cada execució (també cada «Completa aquest
    disc») ho tornava a provar i deixava l'error al registre. Ara el refús es recorda 7 dies entre execucions
    (arxiu fora de Dropbox); passats 7 dies es prova un cop, per si la clau torna a valer. Les dades ja desades
    de Last.fm es queden."""
    try:
        if marca:
            with open(_LFM_REFUSAT, 'w', encoding='utf-8') as f:
                f.write(str(time.time()))
            return True
        return time.time() - os.path.getmtime(_LFM_REFUSAT) < 7 * 86400
    except OSError:
        return False


def get(url, headers=None, json_=False, binari=False, intents=3):
    host = urllib.parse.urlparse(url).netloc
    if host == 'ws.audioscrobbler.com' and host not in _refusat and _lastfm_refusat():
        _refusat[host] = 403
    if host in _refusat:
        raise ErrorHTTP(_refusat[host])
    espera = PAUSA.get(host, 1.0) - (time.time() - _ultim.get(host, 0))
    if espera > 0:
        # les API (Discogs, MusicBrainz, Last.fm) només demanen un ritme màxim; l'espera a l'atzar és per a les webs
        time.sleep(espera + (0 if host in API_RITME else random.random() * 0.5))
    h = {'Accept-Language': 'es-ES,es;q=0.9,en;q=0.8'}
    h.update(headers or {})
    for i in range(intents):
        try:
            if host == 'musicbrainz.org':
                comu.mb_torn()          # el ritme es comparteix amb la pàgina i amb les altres tasques (07/12/2026)
            elif host == 'api.discogs.com':
                comu.torn_compartit('discogs', PAUSA[host])     # també entre processos (29/12/2026)
            _ultim[host] = time.time()
            if _sessio:
                r = _sessio.get(url, headers=h, timeout=30)
                code, b = r.status_code, r.content
            else:
                h2 = dict(h, **{'User-Agent': UA, 'Accept-Encoding': 'gzip'})
                try:
                    with urllib.request.urlopen(urllib.request.Request(url, headers=h2), timeout=30) as rr:
                        b = rr.read()
                        if rr.headers.get('Content-Encoding') == 'gzip':
                            b = gzip.decompress(b)
                        code = rr.status
                except urllib.error.HTTPError as e:
                    code, b = e.code, (e.read() or b'')
            if code == 404:
                return None
            if code in (429, 503) and i < intents - 1:
                # MusicBrainz diu 503 quan va carregat: s'hi torna un sol cop al cap de 3 s (abans s'esperava 30 s i
                # 60 s per disc, un minut i mig perdut cada vegada); Discogs (429) sí que demana esperar
                if host == 'musicbrainz.org':
                    if i >= 1:
                        raise ErrorHTTP(code)
                    time.sleep(3)
                    continue
                time.sleep(30 * (i + 1))
                continue
            if code == 403 and host == 'ws.audioscrobbler.com':
                # Last.fm diu 403 quan la clau no és vàlida o està suspesa: es diu una vegada el motiu (el missatge
                # de Last.fm, mai la clau) i no es fan més consultes inútils fins a la propera execució
                try:
                    j = json.loads(b.decode('utf-8', 'replace'))
                    motiu = f"error {j.get('error')}: {j.get('message')}"
                except Exception:
                    motiu = 'sense motiu'
                _refusat[host] = code
                _lastfm_refusat(marca=True)
                log(f'  Last.fm refusa les consultes (HTTP 403, {motiu}); no es torna a provar fins d\'aquí a 7 dies')
            if code >= 400:
                raise ErrorHTTP(code)
            if binari:
                return b
            t = b.decode('utf-8', 'replace')
            return json.loads(t) if json_ else t
        except ErrorHTTP:
            raise
        except Exception:
            if i < intents - 1:
                time.sleep(5 * (i + 1))
                continue
            raise


class AMBloquejat(ErrorHTTP):
    """AllMusic ha refusat diverses peticions seguides: no s'hi insisteix durant aquesta tanda."""
    def __init__(self):
        super().__init__(403)


class NavegadorAM:
    """AllMusic només deixa entrar navegadors reals: fem servir el Chrome del PC, amb un perfil a part i fora de la pantalla."""
    MAX_REFUSOS = 3

    def __init__(self):
        self.pw = self.br = self.pg = None
        self.refusos = 0
        self.bloquejat = False

    def obre(self):
        if self.pg:
            return
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            subprocess.check_call([sys.executable, '-m', 'pip', 'install', '--user', '--quiet', 'playwright'])
            from playwright.sync_api import sync_playwright
        self.pw = sync_playwright().start()
        for headless in (False,):
            try:
                args = [] if headless else ['--window-position=-32000,-32000', '--window-size=800,600']
                self.br = self.pw.chromium.launch(channel='chrome', headless=headless, args=args)
                self.pg = self.br.new_page(locale='es-ES')
                self.pg.goto(AM + '/', wait_until='domcontentloaded', timeout=60000)
                if 'allmusic' in (self.pg.title() or '').lower():
                    log(f"  AllMusic: s'utilitza Chrome ({'invisible' if headless else 'fora de pantalla'})")
                    return
            except Exception as e:
                log(f'  AllMusic amb Chrome: {e!r}')
            try:
                self.br.close()
            except Exception:
                pass
            self.pg = None

    def text(self, url):
        if self.bloquejat:
            raise AMBloquejat()
        for intent in range(2):
            self.obre()
            if not self.pg:
                raise ErrorHTTP(403)
            host = 'www.allmusic.com'
            espera = PAUSA[host] - (time.time() - _ultim.get(host, 0))
            if espera > 0:
                time.sleep(espera + random.random() * 0.5)
            _ultim[host] = time.time()
            try:
                r = self.pg.evaluate('async u => { const r = await fetch(u); return [r.status, await r.text()]; }', url)
            except Exception as e:
                # la finestra de Chrome s'ha tancat o penjat: s'obre de nou un sol cop
                if intent == 0 and re.search(r'closed|crash', repr(e), re.I):
                    self.tanca_finestra()
                    continue
                raise
            if r[0] == 404:
                return None
            if r[0] in (403, 429):
                # AllMusic no vol respostes automàtiques: després de uns quants refusos seguits ho deixem estar
                self.refusos += 1
                if self.refusos >= self.MAX_REFUSOS:
                    self.bloquejat = True
                    log(f'  AllMusic: {self.refusos} refusos seguits; no es torna a provar fins a la propera tanda')
                    raise AMBloquejat()
            if r[0] >= 400:
                raise ErrorHTTP(r[0])
            self.refusos = 0
            return r[1]

    def tanca_finestra(self):
        try:
            if self.br: self.br.close()
        except Exception:
            pass
        self.br = self.pg = None

    def tanca(self):
        try:
            if self.br: self.br.close()
            if self.pw: self.pw.stop()
        except Exception:
            pass


_am_nav = NavegadorAM()


def sopa(url):
    if url.startswith(AM):
        t = _am_nav.text(url)      # AllMusic sempre amb Chrome: sense navegador real retorna pàgines buides
    else:
        t = get(url)
    return BeautifulSoup(t, 'html.parser') if t else None


def txt(e):
    return re.sub(r'\s+', ' ', e.get_text(' ')).strip() if e else ''


# ---------------- AllMusic ----------------
AM = 'https://www.allmusic.com'


def allmusic(artista, titol):
    s = sopa(AM + '/search/albums/' + urllib.parse.quote(f'{artista} {titol}'))
    if not s:
        return None
    cands = []
    for e in s.select('.album'):
        a = e.select_one('.title a') or e.select_one('a[href*="/album/"]')
        if a:
            cands.append({'url': a['href'], 'titol': txt(e.select_one('.title')), 'artista': txt(e.select_one('.artist'))})
    best = next((c for c in cands if N(artista) in N(c['artista']) and NT(c['titol']) == NT(titol)), None) or \
        next((c for c in cands if N(artista) in N(c['artista']) and (NT(titol) in NT(c['titol']) or NT(c['titol']) in NT(titol))), None)
    if not best:
        return None
    url = re.sub(r'^https?://[^/]+', '', best['url'])
    mw = re.search(r'mw\d+', url)
    if not mw:
        return None
    mw = mw.group(0)
    d = sopa(AM + url)
    if not d:
        return None
    out = {'url': AM + url}
    dt = d.select_one('.release-date span') or d.select_one('.release-date')
    out['data'] = re.sub(r'^Release Date\s*', '', txt(dt))
    m = re.search(r'\d{4}', out['data'])
    out['any'] = m.group(0) if m else ''
    out['genere'] = ', '.join(txt(a) for a in d.select('.genre a'))
    out['estils'] = [txt(a) for a in d.select('.styles a')]
    rc = d.select_one('[class*="ratingAllmusic"]')
    m = re.search(r'ratingAllmusic(\d+)', ' '.join(rc.get('class', []))) if rc else None
    out['amg'] = (str(int(m.group(1)) / 2).replace('.0', '') if m and int(m.group(1)) else None)
    img = d.select_one('img[src*="/front/"]')
    out['caratula'] = img['src'] if img else None
    out['temes'] = [{'n': txt(t.select_one('.trackNum')), 'titol': txt(t.select_one('.title a') or t.select_one('.title')),
                     'compositors': [txt(a) for a in t.select('.composer a')], 'durada': txt(t.select_one('.duration'))} for t in d.select('.track')]
    c = sopa(AM + url + '/creditsAjax')
    out['credits'] = [(txt(r.select_one('.artist')), txt(r.select_one('.artistCredits'))) for r in (c.select('tbody tr') if c else [])]
    sm = sopa(AM + '/similar-listview/' + mw)
    out['similars'] = []
    for r in (sm.select('tbody tr') if sm else [])[:25]:
        a = r.select_one('.cover a')
        out['similars'].append({'any': txt(r.select_one('.year')), 'artista': txt(r.select_one('.similarArtist')), 'titol': a.get('title', '') if a else ''})
    out['artistes_similars'] = []
    au = d.select_one('#albumArtists a') or d.select_one('.artist a')
    if au:
        ad = sopa(re.sub(r'^https?://[^/]+', AM, au['href']) + '/related')
        box = ad.select_one('.tabContent.relatedArtists') if ad else None
        if box:
            for h in box.find_all(['h2', 'h3', 'h4']):
                if re.search('similar', h.get_text(), re.I):
                    for sib in h.find_next_siblings():
                        if sib.name in ('h2', 'h3', 'h4'):
                            break
                        out['artistes_similars'] += [txt(a) for a in sib.select('a')]
                    break
        out['artistes_similars'] = list(dict.fromkeys(x for x in out['artistes_similars'] if x))[:25]
    return out


# ---------------- Discogs ----------------
DAPI = 'https://api.discogs.com'
SEMBLANCA_TITOL = 0.7    # títol mal escrit: com a mínim un 70 % semblant al de Discogs
TEMES_IGUALS = 0.6       # ... i com a mínim el 60 % dels temes iguals
SEMBLANCA_SENSE_TEMES = 0.9   # entrada sense temes (l'Access): títol com a mínim un 90 % semblant, el mateix any i un sol candidat


def _pistes(tracklist):
    """Els temes d'una edició de Discogs. Alguns discos agrupen els temes en apartats («index»: «Storm», «Static»...
    a Godspeed You! Black Emperor) i els temes de veritat són a dins (sub_tracks)."""
    out = []
    for t in tracklist or []:
        if t.get('type_') == 'track':
            out.append(t)
        elif t.get('type_') == 'index':
            out += [x for x in t.get('sub_tracks') or [] if x.get('type_', 'track') == 'track']
    return out


_MEM = {'db': None, 'fallada': False}


def _dies_memoria(url):
    """Quant temps es poden fer servir les respostes de Discogs desades (29/12/2026, revisió d'agilitat): les edicions
    i les versions principals gairebé no canvien (30 dies); una cerca pot tenir edicions noves (7 dies); la col·lecció
    de l'Ignasi i el que és seu no es desa mai (ha de ser la d'ara). Els errors i els «no hi és» no es desen."""
    u = urllib.parse.urlparse(url)
    p = u.path
    if u.netloc.endswith('musicbrainz.org'):
        # 29/12/2026 (MusicBrainz diu 503 al 80 % de les consultes): el que respon es guarda, perquè un disc que
        # necessita 3 consultes no hagi de tornar a començar de zero cada vegada que en falla una.
        if re.match(r'^/ws/2/(release-group|release|artist)/[0-9a-f-]{36}', p):
            return 30
        return 7 if 'query=' in u.query else 0
    if p.startswith('/users/') or '/collection' in p or '/wants' in p:
        return 0
    if p.startswith('/database/search'):
        return 7
    if re.match(r'^/(releases|masters|artists)/\d+', p):
        return 30
    return 0


def memoria_discogs(url, resposta=None):
    """Llegeix (sense `resposta`) o desa una resposta de Discogs a ~/.discoteca/discogs_memoria.sqlite (fora de
    Dropbox). Qualsevol problema amb l'arxiu fa que es pregunti a Discogs com abans: mai atura res."""
    dies = _dies_memoria(url)
    if not dies or _MEM['fallada'] or os.environ.get('DISCOTECA_SENSE_MEMORIA'):
        return None
    try:
        if _MEM['db'] is None:
            import sqlite3
            os.makedirs(comu.CONFIG_DIR, exist_ok=True)
            db = sqlite3.connect(os.path.join(comu.CONFIG_DIR, 'discogs_memoria.sqlite'), timeout=10)
            db.execute('CREATE TABLE IF NOT EXISTS r (url TEXT PRIMARY KEY, t REAL, j TEXT)')
            db.commit()
            _MEM['db'] = db
        db = _MEM['db']
        if resposta is None:
            f = db.execute('SELECT t, j FROM r WHERE url = ?', (url,)).fetchone()
            if f and time.time() - f[0] < dies * 86400:
                return json.loads(f[1])
            return None
        db.execute('INSERT OR REPLACE INTO r VALUES (?, ?, ?)', (url, time.time(), json.dumps(resposta)))
        db.commit()
    except Exception:
        _MEM['fallada'] = True
    return None


_COMPOSA = re.compile(r'Written|Composed|Songwriter|Music By|Lyrics|Words By', re.I)


def credits_per_pista(extraartists, posicions):
    """Els compositors de cada pista segons els crèdits generals d'una edició de Discogs: cada crèdit de composició
    («Written-By», «Music By», «Lyrics By»...) val per a les pistes que diu («1 to 5, 7», «A1 to A3») o, si no en diu
    cap, per a totes. Torna {posició: [noms]} (29/12/2026)."""
    out = {}
    net = lambda x: re.sub(r'\s+', '', str(x or '')).lower()
    pos = [net(p_) for p_ in posicions]
    for e in extraartists or []:
        if not _COMPOSA.search(e.get('role', '') or ''):
            continue
        nom = re.sub(r'\s*\(\d+\)$', '', e.get('name', '') or '')
        if not nom:
            continue
        quines = set()
        tr = (e.get('tracks') or '').strip()
        if not tr:
            # un crèdit sense pistes val per a tot el disc només si l'edició és d'un sol disc: en una Deluxe de 3 CD
            # amb versions i directes no és cert (Gun «Taking On The World», «Don't Believe A Word» és de Thin Lizzy)
            if any(re.match(r'^(?:cd|disc|lp|dvd)?\s*\d+\s*[-.]\s*\d+', str(p_ or ''), re.I) for p_ in posicions):
                continue
            quines = set(range(len(pos)))
        else:
            for tros in re.split(r'\s*[,;]\s*', tr):
                m = re.match(r'^(.+?)\s+to\s+(.+)$', tros, re.I)
                if m and net(m.group(1)) in pos and net(m.group(2)) in pos:
                    quines |= set(range(pos.index(net(m.group(1))), pos.index(net(m.group(2))) + 1))
                elif net(tros) in pos:
                    quines.add(pos.index(net(tros)))
        for i in quines:
            l = out.setdefault(posicions[i], [])
            if nom not in l:
                l.append(nom)
    return out


class Discogs:
    def __init__(self, token):
        self.h = {'Authorization': f'Discogs token={token}'} if token else {}
        self._cache = {}
        self.sense_recomanacions = False

    def api(self, path, **q):
        """Una consulta a l'API de Discogs. La mateixa consulta (la mateixa cerca, edició o versió principal) es demana
        moltes vegades mentre es busca un disc de diverses maneres: la resposta es guarda una hora i no es torna a
        demanar (cada consulta estalviada és més d'un segon)."""
        url = DAPI + path + ('?' + urllib.parse.urlencode(q) if q else '')
        ara = time.time()
        c = self._cache.get(url)
        if c and ara - c[0] < 3600:
            return c[1]
        r = memoria_discogs(url)        # 29/12/2026: memòria desada al PC, entre execucions
        if r is not None:
            self._cache[url] = (ara, r)
            return r
        r = get(url, headers=self.h, json_=True)
        if r is not None:
            if len(self._cache) > 3000:
                self._cache.clear()
            self._cache[url] = (ara, r)
            memoria_discogs(url, r)
        return r

    def per_codi(self, barcode=None, catno=None):
        q = {'type': 'release'}
        if barcode:
            q['barcode'] = re.sub(r'\D', '', barcode)
        elif catno:
            q['catno'] = catno
        else:
            return None
        r = self.api('/database/search', **q) or {}
        res = r.get('results') or []
        return self.release(res[0]['id']) if res else None

    def cerca(self, artista, titol, any_='', temes=None):
        """Busca l'edició d'un disc per artista i títol.
        Discogs numera els artistes que es diuen igual («Borracho (4)») i moltes edicions no tenen versió
        principal (master), com les maquetes en cinta. Per això també es busca l'edició (release) amb els
        camps d'artista i títol, es miren més resultats i, si n'hi ha més d'un que encaixa, es tria el de
        l'any del disc i el que té més temes iguals."""
        art_ok = lambda nom: bool(N(nom)) and (N(artista) in N(nom) or N(nom) in N(artista))
        any_ = str(any_ or '')[:4]
        meus = {NT(t) for t in (temes or []) if NT(t)}
        temes_l = [t for t in (temes or []) if NT(t)]
        candidats, vist = [], set()
        # «Hips & Makers» a la carpeta i «Hips And Makers» a Discogs (o al revés): es busquen totes dues formes
        titols = [titol]
        net = comu.titol_net(titol)[0]
        if net and NT(net) != NT(titol):     # «Dag With Shawn (2010)»: també sense l'any ni les notes d'edició
            titols.append(net)
        if '&' in titol:
            titols.append(re.sub(r'\s*&\s*', ' And ', titol))
        elif re.search(r'\band\b', titol, re.I):
            titols.append(re.sub(r'\s+and\s+', ' & ', titol, flags=re.I))
        consultes = [q for t in titols for q in (
            {'type': 'master', 'artist': artista, 'release_title': t},
            {'type': 'release', 'artist': artista, 'release_title': t})]
        consultes += [{'type': tp, 'q': f'{artista} {t}'} for t in titols for tp in ('master', 'release')]
        for q in consultes:
            r = self.api('/database/search', per_page=50, **q) or {}
            for x in (r.get('results') or []):
                # el títol de la cerca és «Artista - Títol»
                art_x, _, tit_x = (x.get('title') or '').partition(' - ')
                if not art_ok(art_x) or NT(tit_x) != NT(titol) or (q['type'], x.get('id')) in vist:
                    continue
                vist.add((q['type'], x.get('id')))
                candidats.append((q['type'], x))
            # n'hi ha prou si ja tenim un candidat de l'any del disc (o el disc no té any)
            if candidats and (not any_ or any(str(x.get('year') or '') == any_ for _, x in candidats)):
                break
        if not candidats:
            return None
        # primer els de l'any del disc; dins de cada grup, l'ordre de Discogs
        candidats.sort(key=lambda c: str(c[1].get('year') or '') != any_ if any_ else 0)
        millor, punts_millor = None, None
        for tipus, x in candidats[:5 if meus else 1]:
            if tipus == 'master':
                m = self.api(f"/masters/{x['id']}")
                rel = self.release(m['main_release']) if m else None
                if rel:
                    rel['master'] = m
            else:
                rel = self.release(x['id'])
            if not rel:
                continue
            iguals = comu.temes_coincidents(temes_l, [t['titol'] for t in rel['temes']])
            punts = (iguals, str(x.get('year') or rel.get('any') or '') == any_)
            if millor is None or punts > punts_millor:
                millor, punts_millor = rel, punts
            if meus and iguals >= max(1, len(meus) // 2):
                break
        return millor

    def cerca_aprox(self, artista, titol, temes, any_=''):
        """Per quan el títol és mal escrit (a la carpeta o a l'entrada antiga): busca els discos de l'artista amb un
        títol molt semblant i només en dona un si també hi coincideixen la majoria de temes (3 o més).
        Si l'entrada no té temes (moltes de l'Access), s'accepta un títol molt semblant (90 %) del mateix any, i
        només si és l'únic disc de l'artista que s'hi assembla tant."""
        meus = [NT(t) for t in (temes or []) if NT(t)]
        any_ = str(any_ or '')[:4]
        sense_temes = len(meus) < 3
        if not NT(titol) or (sense_temes and not any_):
            return None
        art_ok = lambda nom: bool(N(nom)) and (N(artista) in N(nom) or N(nom) in N(artista))
        semblant = lambda a, b: difflib.SequenceMatcher(None, a, b).ratio()
        provats = set()
        for q in ({'type': 'master', 'artist': artista}, {'type': 'release', 'artist': artista}):
            r = self.api('/database/search', per_page=100, **q) or {}
            cands = []
            for x in (r.get('results') or []):
                art_x, _, tit_x = (x.get('title') or '').partition(' - ')
                s = semblant(NT(tit_x), NT(titol))
                a, b = NT(tit_x), NT(titol)
                # una errada d'escriptura, no un altre disc amb paraules de més («X» / «X Live», «Hits» / «Hits Vol. 2»)
                errada = abs(len(a) - len(b)) <= max(2, len(b) // 5)
                if art_ok(art_x) and s >= SEMBLANCA_TITOL and errada and a != b and a not in provats:
                    cands.append((s, x))
            cands.sort(key=lambda c: -c[0])
            if sense_temes:
                bons = [(s, x) for s, x in cands if s >= SEMBLANCA_SENSE_TEMES]
                if len({NT(x['title'].partition(' - ')[2]) for _, x in bons}) != 1:
                    continue        # cap o més d'un disc s'hi assembla: no es pot saber quin és
                cands = bons
            for s, x in cands[:3]:
                provats.add(NT(x['title'].partition(' - ')[2]))
                if q['type'] == 'master':
                    m = self.api(f"/masters/{x['id']}")
                    rel = self.release(m['main_release']) if m else None
                else:
                    rel = self.release(x['id'])
                if not rel:
                    continue
                if sense_temes:
                    anys = {str(x.get('year') or '')[:4], str(rel.get('any') or '')[:4]}
                    if any_ in anys:
                        rel['aprox'] = round(s, 2)
                        return rel
                    continue
                seus = [t['titol'] for t in rel['temes'] if NT(t['titol'])]
                iguals = comu.temes_coincidents([t for t in (temes or []) if NT(t)], seus)
                # un disc incomplet (norma de l'Ignasi, 27/12/2026): si TOTS els temes de la carpeta (4 o més) hi són,
                # és el disc encara que en faltin («At Carnegie Hall» amb 5 dels 9 temes i el títol mal escrit)
                compil = any('compil' in str(x).lower() for x in (rel.get('desc') or []) + (rel.get('formats') or []))
                incomplet = len(meus) >= 4 and iguals == len(meus) and len(seus) >= iguals and not compil
                if incomplet or (iguals >= 3 and iguals >= TEMES_IGUALS * len(meus) and iguals >= TEMES_IGUALS * len(seus)):
                    rel['aprox'] = round(s, 2)
                    return rel
        return None

    def cerca_relacionat(self, artista, titol, any_=''):
        """Per quan el disc és d'un artista relacionat: l'entrada diu «Grant Lee Buffalo» però el disc és del seu
        cantant en solitari («Grant-Lee Phillips»), o al revés. Es busca el títol exacte sense artista i només
        s'accepta si, segons Discogs, un artista és membre de l'altre."""
        if len(NT(titol)) < 4:
            return None
        art_ok = lambda nom: bool(N(nom)) and (N(artista) in N(nom) or N(nom) in N(artista))
        any_ = str(any_ or '')[:4]
        cands = []
        for q in ({'type': 'master', 'release_title': titol}, {'type': 'release', 'release_title': titol}):
            r = self.api('/database/search', per_page=50, **q) or {}
            for x in (r.get('results') or []):
                art_x, _, tit_x = (x.get('title') or '').partition(' - ')
                if NT(tit_x) == NT(titol) and not art_ok(art_x) and N(art_x) not in {N(c[2]) for c in cands}:
                    cands.append((q['type'], x, art_x))
        # primer els de l'any del disc
        cands.sort(key=lambda c: str(c[1].get('year') or '') != any_ if any_ else 0)
        for tipus, x, _ in cands[:4]:
            if tipus == 'master':
                m = self.api(f"/masters/{x['id']}")
                rel = self.release(m['main_release']) if m else None
                if rel:
                    rel['master'] = m
            else:
                rel = self.release(x['id'])
            if not rel or not rel.get('artista_id'):
                continue
            a = self.api(f"/artists/{rel['artista_id']}") or {}
            noms = [re.sub(r'\s*\(\d+\)$', '', g.get('name', '')) for g in (a.get('groups') or []) + (a.get('members') or [])]
            if any(N(n) and N(n) == N(artista) for n in noms):
                rel['relacionat'] = True
                return rel
        return None

    def artista_per_titol(self, titol, temes, any_=''):
        """Per a una carpeta sense l'artista («1989 - God's Balls») quan els MP3 són «a demanda» i no se'n pot
        llegir l'etiqueta: busca el títol exacte a Discogs sense artista i només en dona l'artista si el disc té la
        majoria de temes iguals que els noms dels arxius (3 o més, el 60 % dels de la carpeta i el 60 % dels de
        Discogs), és de l'any de la carpeta (si en porta) i un sol artista hi encaixa. Torna el nom o ''."""
        meus = [NT(t) for t in (temes or []) if NT(t)]
        any_ = str(any_ or '')[:4]
        if not meus or len(NT(titol)) < 3 or (len(meus) < 3 and not any_):
            return ''
        semblant = lambda a, b: difflib.SequenceMatcher(None, a, b).ratio()
        cands, vist = [], set()
        for q in ({'type': 'master', 'release_title': titol}, {'type': 'release', 'release_title': titol}):
            r = self.api('/database/search', per_page=50, **q) or {}
            for x in (r.get('results') or []):
                art_x, _, tit_x = (x.get('title') or '').partition(' - ')
                art_x = re.sub(r'\s*\(\d+\)$', '', art_x.rstrip('*')).strip()
                if NT(tit_x) != NT(titol) or not N(art_x) or N(art_x) in vist:
                    continue
                vist.add(N(art_x))
                cands.append((q['type'], x, art_x))
        # primer els de l'any de la carpeta
        cands.sort(key=lambda c: str(c[1].get('year') or '') != any_ if any_ else 0)
        bons = []
        for tipus, x, art_x in cands[:6]:
            if tipus == 'master':
                m = self.api(f"/masters/{x['id']}")
                rel = self.release(m['main_release']) if m else None
            else:
                rel = self.release(x['id'])
            if not rel:
                continue
            if any_ and any_ not in {str(x.get('year') or '')[:4], str(rel.get('any') or '')[:4]}:
                continue
            seus = [t['titol'] for t in rel['temes'] if NT(t['titol'])]
            iguals = comu.temes_coincidents([t for t in (temes or []) if NT(t)], seus)
            # amb pocs arxius (un disc incomplet: «Mothership Connection [1975]» amb un sol tema), cal l'any de la
            # carpeta i que tots els temes de la carpeta siguin al disc
            poques = len(meus) < 3 and iguals == len(meus)
            if poques or (iguals >= 3 and iguals >= TEMES_IGUALS * len(meus) and iguals >= TEMES_IGUALS * len(seus)):
                bons.append(re.sub(r'\s*\(\d+\)$', '', rel.get('artista') or art_x).strip())
        return bons[0] if len({N(b) for b in bons}) == 1 else ''

    def cerca_per_temes(self, temes, any_='', titol='', artista=''):
        """Per a una carpeta que no porta ni l'artista ni el títol bons («Nova carpeta», «CD1», «1989 - Disc»): busca a
        Discogs els discos que tenen els temes més característics de la carpeta (els noms dels arxius, sense obrir-los)
        i en dona l'edició només si hi coincideix la majoria de temes (3 o més, el 60 % dels de la carpeta i el 60 %
        dels de Discogs) i cap altre disc no hi encaixa igual de bé. L'any, si n'hi ha, només serveix per triar."""
        meus = [NT(t) for t in (temes or []) if NT(t)]
        arts_ok = [x for x in (artista if isinstance(artista, (list, tuple)) else [artista]) if N(x)]
        # un senzill de 2 temes només amb l'artista sabut (08/12/2026, Levee Walkers «Freedom Song»)
        if len(meus) < 3 and not (len(meus) == 2 and arts_ok):
            return None
        any_ = str(any_ or '')[:4]
        semblant = lambda a, b: difflib.SequenceMatcher(None, a, b).ratio()
        generics = re.compile(r'^(intro|outro|interlude|untitled|hiddentrack|bonustrack|track\d*|pista\d*|\d+)$')
        # els temes més característics: els títols més llargs que no són genèrics («Intro», «Untitled»)
        # es busca el nom del tema sense el que va entre parèntesis («Last Bandit (Live Electric)» -> «Last Bandit»),
        # també si el parèntesi queda tallat pel nom de l'arxiu («Steel Will (w_ Michael Monroe & K»), i sense repetir
        # el mateix tema en versions diferents («Venus in Furs (French Remix)», «... (Cantinero Mix)», 14/11/2026)
        def busca(t):
            s = re.sub(r'\s*[\(\[][^\(\)\[\]]*[\)\]]', ' ', str(t))
            s = re.sub(r'\s*[\(\[][^\(\)\[\]]*$', ' ', s).replace('_', ' ')
            return re.sub(r'\s+', ' ', s).strip() or t
        # un disc de versions amb el grup original darrere de cada tema («Hole In The Sky - Black Sabbath»,
        # Cardboard Vampyres 27/12/2026): es busca el nom del tema, sense el grup
        ts_busca = list(temes or [])
        parts = [comu.parts_guio(t) for t in ts_busca if NT(t)]
        if parts and sum(1 for p in parts if p) >= max(2, 0.6 * len(parts)) and len({N(p[1]) for p in parts if p}) > 1:
            ts_busca = [(comu.parts_guio(t) or (t,))[0] for t in ts_busca]
        noms = [busca(t) for t in ts_busca if NT(t) and not generics.match(NT(t))]
        noms = list({NT(t): t for t in sorted(noms, key=lambda t: len(NT(t)))}.values())
        noms = sorted(noms, key=lambda t: -len(NT(t)))[:4]
        punts, mostra, edicions = {}, {}, {}
        # amb el títol de la carpeta («Touch»), la cerca de cada tema es limita als discos que es diuen així: un tema
        # amb un nom corrent («Tell It Like It Is») surt a centenars de discos i el bo pot quedar fora dels resultats
        consultes = [{'track': t} for t in noms]
        titols = [x for x in dict.fromkeys(titol if isinstance(titol, (list, tuple)) else [titol]) if NT(x)]
        for tt in reversed(titols):
            consultes = [{'track': t, 'release_title': tt} for t in noms] + consultes
        # l'artista que porten davant els noms dels arxius («01-01 Tyla's Dogs d'Amour - Last Bandit»): els temes d'un
        # grup surten a molts discos seus (recopilatoris, directes) i el bo pot quedar fora dels 100 primers resultats
        for a in reversed([x for x in dict.fromkeys(artista if isinstance(artista, (list, tuple)) else [artista]) if N(x)]):
            consultes = [{'track': t, 'artist': a} for t in noms] + consultes
        for q in consultes:
            r = self.api('/database/search', type='release', per_page=100, **q) or {}
            vistos = set()
            for x in (r.get('results') or []):
                k = ('m', x['master_id']) if x.get('master_id') else ('r', x.get('id'))
                if x.get('id'):
                    edicions.setdefault(k, []).append(x['id'])     # les edicions d'aquest disc que han sortit
                if k in vistos:
                    continue
                vistos.add(k)
                punts[k] = punts.get(k, 0) + 1
                mostra.setdefault(k, x)
        # primer els que surten amb més temes; després, els de l'any de la carpeta
        cands = sorted(punts, key=lambda k: (-punts[k], str(mostra[k].get('year') or '') != any_ if any_ else 0))
        cands = [k for k in cands if punts[k] >= min(2, len(noms))][:6]
        bons = []
        for k in cands:
            if k[0] == 'm':
                m = self.api(f"/masters/{k[1]}")
                rel = self.release(m['main_release']) if m else None
                if rel:
                    rel['master'] = m
            else:
                rel = self.release(k[1])
            if not rel:
                continue
            seus = [x['titol'] for x in rel['temes'] if NT(x['titol'])]
            iguals = comu.temes_coincidents([t for t in (temes or []) if NT(t)], seus)
            # 08/12/2026, discos incomplets: una carpeta amb només una part dels temes («Powertrippin'» amb 6 dels 12,
            # 4 dels 11 de Marc Broussard) també és el disc si TOTS els temes de la carpeta (4 o més) hi són i no és
            # un recopilatori; i un senzill de 2 temes, si l'artista és el de la carpeta i té exactament aquests 2
            compil = lambda r: any('compil' in str(x).lower() for x in (r.get('desc') or []) + (r.get('formats') or []))
            sencer = lambda i, s, r: (len(meus) >= 4 and i == len(meus) and len(s) >= i and not compil(r)) or \
                (len(meus) == 2 and i == 2 and len(s) == 2 and any(comu.mateix_artista(r.get('artista'), a)
                    or comu.mateix_artista(comu.artista_principal(r.get('artista')), a) for a in arts_ok))
            encaixa = lambda i, s, r=None: (i >= 3 and i >= TEMES_IGUALS * len(meus) and i >= TEMES_IGUALS * len(s)) \
                or (r is not None and sencer(i, s, r))
            if k[0] == 'm' and not encaixa(iguals, seus, rel):
                # l'edició principal pot tenir els temes escrits d'una altra manera (amb la data al costat, The Fartz
                # 14/11/2026): es miren les altres edicions del mateix disc que han sortit a la cerca (com a molt 2)
                for rid in [r for r in dict.fromkeys(edicions.get(k, [])) if r != rel['id']][:2]:
                    r2 = self.release(rid)
                    if not r2:
                        continue
                    s2 = [x['titol'] for x in r2['temes'] if NT(x['titol'])]
                    i2 = comu.temes_coincidents([t for t in (temes or []) if NT(t)], s2)
                    if encaixa(i2, s2, r2):
                        r2['master'] = rel.get('master')
                        rel, seus, iguals = r2, s2, i2
                        break
            if encaixa(iguals, seus, rel):
                anys = {str((rel.get('master') or {}).get('year') or '')[:4], str(rel.get('any') or '')[:4]}
                # el que s'assembla més en conjunt: un recopilatori amb els mateixos temes i molts més queda per sota
                bons.append(((round(iguals / max(len(meus), len(seus)), 3), any_ in anys), rel))
        if not bons:
            return None
        bons.sort(key=lambda b: b[0], reverse=True)
        millor = bons[0]
        # un altre disc (no una altra edició del mateix) que hi encaixa gairebé igual de bé: no es pot saber quin és
        # (una altra fitxa del mateix disc a Discogs, amb el nom escrit diferent i els mateixos temes, no hi compta:
        # «Atom Smash - Love Is In The Missile» i «Atomsmash - Love is in the Missle», 13/11/2026)
        def mateix(b):
            if (N(b['artista']), NT(b['titol'])) == (N(millor[1]['artista']), NT(millor[1]['titol'])):
                return True
            t1 = [x['titol'] for x in millor[1]['temes'] if NT(x['titol'])]
            t2 = [x['titol'] for x in b['temes'] if NT(x['titol'])]
            return len(t1) >= 3 and comu.temes_coincidents(t1, t2) >= 0.8 * len(t1) and comu.temes_coincidents(t2, t1) >= 0.8 * len(t2)
        if any(millor[0][0] - b[0][0] < 0.1 and not mateix(b[1]) for b in bons[1:]):
            return None
        millor[1]['per_temes'] = True
        return millor[1]

    def caratules_master(self, master_id):
        """Les imatges de la versió principal d'un disc (la principal primer): per si cap imatge de l'edició no es pot
        baixar (17/12/2026)."""
        m = self.api(f'/masters/{master_id}') or {}
        return [i['uri'] for i in sorted(m.get('images', []), key=lambda i: i.get('type') != 'primary') if i.get('uri')]

    def release(self, rid):
        rel = self.api(f'/releases/{rid}')
        if not rel:
            return None
        out = {'id': rel['id'], 'url': rel.get('uri'), 'any': str(rel.get('year') or ''), 'generes': rel.get('genres', []),
               'notes': rel.get('notes') or '',
               'estils': rel.get('styles', []), 'pais': rel.get('country', ''),
               'segell': ', '.join(dict.fromkeys(re.sub(r'\s*\(\d+\)$', '', l['name']) for l in rel.get('labels', []))),
               'catno': ', '.join(dict.fromkeys(l.get('catno', '') for l in rel.get('labels', []) if l.get('catno') and l.get('catno') != 'none')),
               'barcode': next((i['value'] for i in rel.get('identifiers', []) if i.get('type') == 'Barcode'), ''),
               'formats': [f.get('name') for f in rel.get('formats', [])],
               'desc': list(dict.fromkeys(x for f in rel.get('formats', []) for x in (f.get('descriptions') or []))),
               'master_id': rel.get('master_id'),
               'artista': ', '.join(re.sub(r'\s*\(\d+\)$', '', a['name']) for a in rel.get('artists', [])),
               'artista_id': (rel.get('artists') or [{}])[0].get('id'),
               'titol': rel.get('title', ''),
               'caratula': next((i['uri'] for i in rel.get('images', []) if i.get('type') == 'primary'), (rel.get('images') or [{}])[0].get('uri')),
               # totes les imatges, la principal primer: si una no es pot baixar, es prova la següent (17/12/2026)
               'caratules': [i['uri'] for i in sorted(rel.get('images', []), key=lambda i: i.get('type') != 'primary')
                             if i.get('uri')],
               'credits': [(re.sub(r'\s*\(\d+\)$', '', x['name']), x.get('role', '')) for x in rel.get('extraartists', [])],
               'temes': [{'n': t.get('position', ''), 'titol': t.get('title', ''), 'durada': t.get('duration', ''),
                          'compositors': [re.sub(r'\s*\(\d+\)$', '', e['name']) for e in t.get('extraartists', [])
                                          if _COMPOSA.search(e.get('role', ''))]}
                         for t in _pistes(rel.get('tracklist', []))]}
        # 29/12/2026: molts discos porten els compositors als crèdits generals de l'edició («Written-By», amb les
        # pistes «1 to 5, 7» o per a tot el disc), no a cada tema
        try:
            generals = credits_per_pista(rel.get('extraartists', []), [t['n'] for t in out['temes']])
            for t in out['temes']:
                if not t['compositors'] and generals.get(t['n']):
                    t['compositors'] = generals[t['n']]
        except Exception:
            pass
        # una edició amb el nom del grup per títol («Levee Walkers Featuring Jaz Coleman», 7" de 8447328) no diu quin
        # disc és: el títol bo és el de la versió principal («Freedom Song / Tears For The West»; 09/12/2026)
        art0 = re.sub(r'\s*\(\d+\)$', '', ((rel.get('artists') or [{}])[0].get('name') or ''))
        if art0 and out['master_id'] and re.match(r'^\s*' + re.escape(art0) + r'\s*(?:$|(?:feat(?:uring)?\.?|ft\.|with|&|and)\s)',
                                                 out['titol'], re.I):
            m = self.api(f"/masters/{out['master_id']}") or {}
            if m.get('title') and not re.match(r'^\s*' + re.escape(art0) + r'\s*(?:$|(?:feat|ft\.|with|&|and)\b)', m['title'], re.I):
                out['titol'] = m['title']
        return out

    def compositors_edicions(self, master_id, salta=None, maxim=4):
        """Els compositors dels temes segons ALTRES edicions del mateix disc (la principal primer i després les més
        antigues): moltes edicions de Discogs no porten crèdits i una altra sí. Com a molt `maxim` edicions; s'atura a
        la primera que en porta. Torna la llista de temes d'aquella edició ([] si cap; 29/12/2026)."""
        if not master_id:
            return []
        m = self.api(f'/masters/{master_id}') or {}
        ids = [m.get('main_release')]
        try:
            vs = self.versions(master_id, pagines=1)
        except Exception:
            vs = []
        vs.sort(key=lambda v: (not re.search(r'CD|LP|Vinyl', str(v.get('format') or v.get('major_formats') or ''), re.I),
                               str(v.get('released') or '9999')))
        ids += [v.get('id') for v in vs]
        vistos, n = {salta}, 0
        for rid in ids:
            if not rid or rid in vistos:
                continue
            vistos.add(rid)
            n += 1
            if n > maxim:
                break
            r = self.release(rid)
            if r and sum(1 for t in r.get('temes') or [] if t.get('compositors')) >= max(1, len(r.get('temes') or []) // 2):
                return r['temes']
        return []

    def versions(self, master_id, pagines=3):
        """Totes les edicions d'un disc (versió principal de Discogs): id, any, segell, país i format, sense els temes."""
        out = []
        for p in range(1, pagines + 1):
            r = self.api(f'/masters/{master_id}/versions', per_page=100, page=p) or {}
            out += r.get('versions') or []
            if p >= ((r.get('pagination') or {}).get('pages') or 1):
                break
        return out

    def membres(self, artista_id):
        if not artista_id:
            return []
        a = self.api(f'/artists/{artista_id}') or {}
        return [re.sub(r'\s*\(\d+\)$', '', m['name']) for m in a.get('members', []) if m.get('active', True)]

    def recomanacions(self, release_id):
        """Llegeix l'apartat «Recommendations» de la pàgina web de l'edició."""
        if self.sense_recomanacions:
            return []       # la web de Discogs ja ha dit que no en aquesta execució: no s'hi perd més temps
        try:
            s = sopa(f'https://www.discogs.com/release/{release_id}')
        except Exception as e:
            log(f'  Discogs no deixa llegir les recomanacions ({e}); no es torna a provar fins a la propera execució')
            self.sense_recomanacions = True
            return []
        out = []
        for li in (s.select('#release-recommendations li') if s else []):
            links = [a for a in li.select('a') if txt(a)]
            if links:
                href = links[0].get('href') or ''
                out.append({'titol': txt(links[0]), 'artista': re.sub(r'\s*\(\d+\)$', '', txt(links[1])) if len(links) > 1 else '',
                            'url': urllib.parse.urljoin('https://www.discogs.com', href) if href else ''})
        return out

    def coleccio(self, usuari):
        pag, out = 1, []
        while True:
            r = self.api(f'/users/{usuari}/collection/folders/0/releases', per_page=100, page=pag)
            if not r:
                break
            out += r.get('releases', [])
            if pag >= r.get('pagination', {}).get('pages', 1):
                break
            pag += 1
        return out


# ---------------- MusicBrainz ----------------
# API oberta i gratuïta. Demana com a màxim una consulta per segon i un User-Agent que identifiqui l'aplicació.
MB = 'https://musicbrainz.org/ws/2'
MB_UA = {'User-Agent': 'Discoteca/1.0 ( https://github.com/itutzo/discoteca-app )', 'Accept': 'application/json'}
MB_COMPOSICIO = ('composer', 'writer', 'lyricist')
MB_MUSICS = ('instrument', 'vocal', 'performer', 'conductor')     # la resta (productor, enginyer...) no són intèrprets


_mb_caigut = [0.0]       # si MusicBrainz no respon (503), no s'hi torna fins al cap de 5 minuts: no es perd temps a cada disc


class MBEnPausa(ErrorHTTP):
    """No s'ha consultat MusicBrainz perquè fa poc ha dit 503 (pausa de 5 minuts, compartida per tots els processos).
    No és un intent fallat: el disc es torna a provar sense gastar intents (07/12/2026)."""
    def __init__(self):
        super().__init__(503)


def mb_pausa():
    """Segons que queden de la pausa de MusicBrainz (d'aquest procés o d'un altre de la Discoteca); 0 si no n'hi ha."""
    return max(0.0, 20 - (time.time() - _mb_caigut[0]), comu.mb_caigut())


# 29/12/2026 (mesurat al PC: MusicBrainz diu 503 al 80 % de les consultes, saturació seva; una sola prova deixava
# gairebé tots els discos sense MusicBrainz): cada consulta s'insisteix unes quantes vegades, a poc a poc (mai més
# d'una per segon), abans de donar-la per perduda i fer la pausa. «Completa aquest disc» (MB_FORCA) insisteix més i
# no fa cas de la pausa compartida: l'has demanat tu i val la pena esperar uns segons.
MB_INSISTEIX = 3
MB_FORCA = False
MB_AVIS = None          # «Completa aquest disc»: avisa la pàgina de cada reintent, perquè l'espera tingui explicació
_mb_forca_t0 = [0.0]    # quan ha començat a fallar MusicBrainz amb MB_FORCA: s'hi insisteix fort 90 s en total, no més


def _mb(path, **q):
    r = memoria_discogs(_mb_url(path, q))       # desada al PC (30 dies un disc, 7 una cerca): no es pregunta
    if r is not None:
        return r
    if mb_pausa() > 0 and not MB_FORCA:
        raise MBEnPausa()
    fort = MB_FORCA and (not _mb_forca_t0[0] or time.time() - _mb_forca_t0[0] < 90)
    intents = 8 if fort else MB_INSISTEIX
    for i in range(intents):
        try:
            r = _mb_ara(path, **dict(q))
            comu.mb_be()
            return r
        except ErrorHTTP as e:
            if e.code != 503:
                raise
            if MB_FORCA and not _mb_forca_t0[0]:
                _mb_forca_t0[0] = time.time()
            if MB_FORCA and time.time() - _mb_forca_t0[0] >= 90:
                intents = min(intents, MB_INSISTEIX)       # un disc demanat a mà no s'hi està minuts
            if i < intents - 1:
                if MB_AVIS:
                    try:
                        MB_AVIS(i + 2, intents)
                    except Exception:
                        pass
                time.sleep(min(2 + i, 4))
                continue
            _mb_caigut[0] = time.time()
            comu.mb_caigut(marca=True)
            raise


def _mb_url(path, q):
    q = dict(q)
    q['fmt'] = 'json'
    return MB + path + '?' + urllib.parse.urlencode(q)


def _mb_ara(path, **q):
    url = _mb_url(path, q)
    r = get(url, headers=MB_UA, json_=True)
    if r and not ('query=' in url and not any(r.get(k) for k in ('release-groups', 'releases', 'artists'))):
        memoria_discogs(url, r)         # una cerca sense resultats no es desa: el disc hi pot entrar demà
    return r


def mb_any_edicio(barcode='', catno='', segell='', titol=''):
    """L'any d'una edició que Discogs no data (28/12/2026, «The Psychedelic Sounds Of…» de Collectables): l'edició de
    MusicBrainz amb el mateix codi de barres o, si no, amb el mateix núm. de catàleg i segell, i un títol que s'hi
    assembla. Torna l'any més antic de les que encaixen, o '' si no n'hi ha cap (mai s'endevina)."""
    qs = []
    bc = re.sub(r'\D', '', barcode or '')
    if len(bc) >= 8:
        qs.append('barcode:' + bc)
    if catno and segell:
        qs.append(f'catno:{_lucene(catno.split(",")[0].strip())} AND label:{_lucene(segell.split(",")[0].strip())}')
    tn = N(titol)
    for q in qs:
        r = _mb('/release', query=q, limit=10) or {}
        anys = sorted(str(x.get('date') or '')[:4] for x in r.get('releases') or []
                      if re.match(r'(19|20)\d{2}', str(x.get('date') or ''))
                      and (not tn or tn in N(x.get('title')) or N(x.get('title')) in tn))
        if anys:
            return anys[0]
    return ''


def _lucene(t):
    return '"' + re.sub(r'([\\"])', r'\\\1', str(t)) + '"'


def _mb_credit(rel):
    """Una relació d'artista de MusicBrainz com a crèdit (nom, rol), amb el mateix format que AllMusic i Discogs."""
    nom = (rel.get('artist') or {}).get('name') or ''
    attrs = [a.capitalize() for a in rel.get('attributes') or [] if a not in ('additional', 'guest', 'solo')]
    rol = {'vocal': 'Vocals', 'instrument': 'Instruments', 'performer': 'Performer'}.get(rel.get('type'), rel.get('type', '').title())
    rol = ', '.join(attrs) if attrs and rel.get('type') in ('instrument', 'vocal') else rol
    if 'guest' in (rel.get('attributes') or []):
        rol += ', Guest'
    return nom, rol


def musicbrainz(artista, titol, rg_id=''):
    """Disc a MusicBrainz: any, gèneres, temes amb durada i compositors, intèrprets i caràtula (Cover Art Archive).
    Amb `rg_id` (la fitxa ja hi és enllaçada) no es torna a buscar pel nom. Si MusicBrainz deixa de respondre a mig
    disc, torna el que ja ha respost amb `parcial` (29/12/2026: abans es llençava tot)."""
    if rg_id:
        try:
            return _mb_disc({'id': rg_id})
        except ErrorHTTP as e:
            if e.code != 404:
                raise
    m = re.match(r'^(.*),\s*(the|los|las|el|la|les)$', str(artista or '').strip(), re.I)
    art_cerca = f'{m.group(2)} {m.group(1)}' if m else artista             # «Cure, The» -> «The Cure»
    r = _mb('/release-group/', query=f'releasegroup:{_lucene(titol)} AND artist:{_lucene(art_cerca)}', limit=10) or {}
    art_ok = lambda rg: any(N(artista) in N(c.get('name') or (c.get('artist') or {}).get('name')) or
                            N(c.get('name') or '') in N(artista) for c in rg.get('artist-credit') or [] if c.get('name'))
    cands = [x for x in r.get('release-groups') or [] if art_ok(x)]
    cands.sort(key=lambda x: (x.get('primary-type') != 'Album', -int(x.get('score') or 0)))
    rg = next((x for x in cands if NT(x.get('title')) == NT(titol)), None) or \
        next((x for x in cands if NT(titol) in NT(x.get('title')) or NT(x.get('title')) in NT(titol)), None)
    if not rg:
        return None
    return _mb_disc(rg)


def _mb_disc(rg):
    try:
        g = _mb(f"/release-group/{rg['id']}", inc='genres+releases+url-rels') or {}
    except (MBEnPausa, ErrorHTTP) as e:
        if isinstance(e, ErrorHTTP) and e.code != 503 or not rg.get('title'):
            raise
        g = {'parcial': True}           # trobat pel nom, però la fitxa del disc no respon: l'enllaç i l'any ja valen
    out = {'url': f"https://musicbrainz.org/release-group/{rg['id']}",
           'any': (g.get('first-release-date') or rg.get('first-release-date') or '')[:4],
           'generes': [x['name'] for x in sorted(g.get('genres') or [], key=lambda x: -int(x.get('count') or 0))],
           'wikidata': _qid_wikidata(g.get('relations')),
           'caratula': f"https://coverartarchive.org/release-group/{rg['id']}/front-500",
           'temes': [], 'credits': []}
    if g.get('parcial'):
        out['parcial'] = True
    # l'edició oficial més antiga és la que té els crèdits de l'original
    rels = sorted(g.get('releases') or [], key=lambda x: (x.get('status') != 'Official', not x.get('date'), x.get('date') or ''))
    if rels:
        try:
            rel = _mb(f"/release/{rels[0]['id']}",
                      inc='recordings+artist-credits+artist-rels+recording-level-rels+work-rels+work-level-rels') or {}
        except (MBEnPausa, ErrorHTTP) as e:
            if isinstance(e, ErrorHTTP) and e.code != 503:
                raise
            out['parcial'] = True
            return out
        out['credits'] = [_mb_credit(x) for x in rel.get('relations') or [] if x.get('artist') and x.get('type') in MB_MUSICS]
        media = rel.get('media') or []
        for med in media:
            for t in med.get('tracks') or []:
                rec = t.get('recording') or {}
                comp = []
                for x in rec.get('relations') or []:
                    if x.get('artist') and x.get('type') in MB_MUSICS:
                        out['credits'].append(_mb_credit(x))
                    for w in ((x.get('work') or {}).get('relations') or []) if x.get('type') == 'performance' else []:
                        if w.get('type') in MB_COMPOSICIO and (w.get('artist') or {}).get('name'):
                            comp.append(w['artist']['name'])
                ms = t.get('length') or rec.get('length') or 0
                out['temes'].append({'n': t.get('number') or t.get('position') or '', 'titol': t.get('title') or rec.get('title') or '',
                                     'disc': med.get('position') if len(media) > 1 else None,
                                     'compositors': list(dict.fromkeys(comp)),
                                     'durada': f'{ms // 60000}:{ms // 1000 % 60:02d}' if ms else ''})
    return out


def mb_grup_per_nom(artista, titol):
    """L'identificador del disc (release-group) a MusicBrainz buscat per artista i títol, amb una sola consulta, per
    contrastar «Falten cançons» quan la fitxa no té enllaç a MusicBrainz (29/12/2026). Qui crida comprova els temes.
    Torna '' si no hi és; llança l'error si MusicBrainz no respon."""
    m = re.match(r'^(.*),\s*(the|los|las|el|la|les)$', str(artista or '').strip(), re.I)
    art = f'{m.group(2)} {m.group(1)}' if m else artista
    r = _mb('/release-group/', query=f'releasegroup:{_lucene(titol)} AND artist:{_lucene(art)}', limit=10)
    if r is None:
        raise OSError('MusicBrainz no respon')
    for x in sorted(r.get('release-groups') or [], key=lambda x: -int(x.get('score') or 0)):
        noms = [c.get('name') or (c.get('artist') or {}).get('name') or '' for c in x.get('artist-credit') or [] if isinstance(c, dict)]
        if any(N(art) and (N(art) in N(n) or N(n) in N(art)) for n in noms if N(n)) and \
                (NT(x.get('title')) == NT(titol) or NT(titol) in NT(x.get('title')) or NT(x.get('title')) in NT(titol)):
            return x.get('id') or ''
    return ''


_MB_EDS = {}


def mb_edicions_temes(rg_id):
    """Els temes de cada edició oficial d'un disc de MusicBrainz (release group): [[títol, ...], ...], la més antiga
    primer. Una sola consulta (com a molt 25 edicions), desada mentre dura l'execució. Per contrastar «Falten cançons»
    amb una segona font (29/12/2026)."""
    if rg_id in _MB_EDS:
        return _MB_EDS[rg_id]
    r = _mb('/release', **{'release-group': rg_id, 'inc': 'recordings', 'status': 'official', 'limit': 25})
    if r is None:
        raise OSError('MusicBrainz no respon')      # no es desa: es tornarà a provar (una resposta buida sí que es desa)
    rels = sorted(r.get('releases') or [], key=lambda x: (not x.get('date'), x.get('date') or ''))
    out = []
    for rel in rels:
        t = [(t.get('title') or (t.get('recording') or {}).get('title') or '') for med in rel.get('media') or []
             if 'video' not in str(med.get('format') or '').lower() and 'dvd' not in str(med.get('format') or '').lower()
             for t in med.get('tracks') or []]
        t = [x for x in t if x]
        if t:
            out.append(t)
    _MB_EDS[rg_id] = out
    return out


def _qid_wikidata(relations):
    """L'element de Wikidata (Q…) que MusicBrainz enllaça a un disc, o ''."""
    for r in relations or []:
        if r.get('type') == 'wikidata':
            m = re.search(r'/(Q\d+)$', str((r.get('url') or {}).get('resource') or ''))
            if m:
                return m.group(1)
    return ''


def mb_grup(rg_id):
    """Gèneres i element de Wikidata d'un disc de MusicBrainz (release-group) que la fitxa ja té enllaçat i comprovat:
    una sola consulta (per triar l'estil per coincidència de fonts, 21/11/2026)."""
    g = _mb(f'/release-group/{rg_id}', inc='genres+url-rels') or {}
    return {'generes': [x['name'] for x in sorted(g.get('genres') or [], key=lambda x: -int(x.get('count') or 0))],
            'wikidata': _qid_wikidata(g.get('relations'))}


# ---------------- Wikidata (els gèneres de la fitxa del disc a la Wikipedia) ----------------
WD = 'https://www.wikidata.org/w/api.php'
WD_UA = {'User-Agent': 'Discoteca/1.0 ( https://github.com/itutzo/discoteca-app )', 'Accept': 'application/json'}


def wikidata_generes(qid):
    """Els gèneres (propietat P136) d'un disc a Wikidata, en anglès, en l'ordre de la fitxa: com a màxim 2 consultes.
    L'element ve de l'enllaç de MusicBrainz, així que és el disc exacte (no es busca pel nom)."""
    if not re.fullmatch(r'Q\d+', str(qid or '')):
        return []
    q = {'action': 'wbgetentities', 'ids': qid, 'props': 'claims', 'format': 'json'}
    e = get(WD + '?' + urllib.parse.urlencode(q), headers=WD_UA, json_=True) or {}
    ids = []
    for c in (((e.get('entities') or {}).get(qid) or {}).get('claims') or {}).get('P136') or []:
        v = ((c.get('mainsnak') or {}).get('datavalue') or {}).get('value')
        if isinstance(v, dict) and re.fullmatch(r'Q\d+', str(v.get('id') or '')) and v['id'] not in ids:
            ids.append(v['id'])
    if not ids:
        return []
    q = {'action': 'wbgetentities', 'ids': '|'.join(ids[:20]), 'props': 'labels', 'languages': 'en', 'format': 'json'}
    l = (get(WD + '?' + urllib.parse.urlencode(q), headers=WD_UA, json_=True) or {}).get('entities') or {}
    return [((l.get(i) or {}).get('labels') or {}).get('en', {}).get('value') for i in ids[:20]
            if ((l.get(i) or {}).get('labels') or {}).get('en', {}).get('value')]


def wikidata_any(qid):
    """L'any de publicació (propietat P577, la data més antiga) d'un disc a Wikidata, la base de dades de la
    Wikipedia: una consulta. L'element ve de l'enllaç de MusicBrainz, així que és el disc exacte. '' si no en diu res."""
    if not re.fullmatch(r'Q\d+', str(qid or '')):
        return ''
    q = {'action': 'wbgetentities', 'ids': qid, 'props': 'claims', 'format': 'json'}
    e = get(WD + '?' + urllib.parse.urlencode(q), headers=WD_UA, json_=True) or {}
    anys = []
    for c in (((e.get('entities') or {}).get(qid) or {}).get('claims') or {}).get('P577') or []:
        v = ((c.get('mainsnak') or {}).get('datavalue') or {}).get('value')
        m = re.match(r'\+?((?:19|20)\d{2})-', str((v or {}).get('time') or '')) if isinstance(v, dict) else None
        if m:
            anys.append(m.group(1))
    return min(anys) if anys else ''


# ---------------- Last.fm ----------------
def lastfm_etiquetes_disc(artista, titol, key):
    """Les etiquetes més posades a un disc a Last.fm (album.getinfo), en l'ordre de Last.fm."""
    if not key:
        return []
    r = get('https://ws.audioscrobbler.com/2.0/?' + urllib.parse.urlencode(
        {'method': 'album.getinfo', 'artist': artista, 'album': titol, 'api_key': key, 'format': 'json',
         'autocorrect': 1}), json_=True) or {}
    t = (r.get('album') or {}).get('tags') or {}
    t = t.get('tag') if isinstance(t, dict) else []
    if isinstance(t, dict):
        t = [t]
    return [x.get('name').strip() for x in t or [] if isinstance(x, dict) and (x.get('name') or '').strip()]


def lastfm_similars(artista, key):
    if not key:
        return []
    r = get('https://ws.audioscrobbler.com/2.0/?' + urllib.parse.urlencode(
        {'method': 'artist.getsimilar', 'artist': artista, 'api_key': key, 'format': 'json', 'limit': 25, 'autocorrect': 1}), json_=True) or {}
    return [{'nom': a['name'], 'url': a.get('url') or ''} for a in r.get('similarartists', {}).get('artist', [])]


def lastfm_discos(artista, key, n=2):
    """Els discos més escoltats d'un artista a Last.fm (per proposar discos dels artistes similars)."""
    if not key:
        return []
    r = get('https://ws.audioscrobbler.com/2.0/?' + urllib.parse.urlencode(
        {'method': 'artist.gettopalbums', 'artist': artista, 'api_key': key, 'format': 'json', 'limit': n + 3,
         'autocorrect': 1}), json_=True) or {}
    out = []
    for x in (r.get('topalbums') or {}).get('album', []):
        t = (x.get('name') or '').strip()
        if t and t.lower() not in ('(null)', 'null', 'undefined') and len(out) < n:
            out.append({'titol': t, 'artista': (x.get('artist') or {}).get('name') or artista, 'url': x.get('url') or ''})
    return out


def lastfm_info(artista, key):
    """Oients i etiquetes d'estil (amb el seu pes 0-100) d'un artista a Last.fm."""
    q = {'artist': artista, 'api_key': key, 'format': 'json', 'autocorrect': 1}
    r = get('https://ws.audioscrobbler.com/2.0/?' + urllib.parse.urlencode(dict(q, method='artist.getinfo')), json_=True) or {}
    a = r.get('artist') or {}
    try:
        oients = int(a['stats']['listeners'])
    except Exception:
        oients = None
    if oients is None:
        return None
    t = get('https://ws.audioscrobbler.com/2.0/?' + urllib.parse.urlencode(dict(q, method='artist.gettoptags')), json_=True) or {}
    tags = []
    for x in (t.get('toptags') or {}).get('tag', [])[:15]:
        try:
            n = int(x.get('count') or 0)
        except ValueError:
            n = 0
        if n >= 5:
            tags.append([x['name'].strip().lower(), n])
    return {'o': oients, 't': tags}



def lastfm_temes(artista, titol, key):
    """Temes d'un disc a Last.fm amb la durada (per calcular el bitrate quan cap altra font la dona)."""
    if not key:
        return []
    r = get('https://ws.audioscrobbler.com/2.0/?' + urllib.parse.urlencode(
        {'method': 'album.getinfo', 'artist': artista, 'album': titol, 'api_key': key, 'format': 'json',
         'autocorrect': 1}), json_=True) or {}
    t = ((r.get('album') or {}).get('tracks') or {}).get('track') or []
    if isinstance(t, dict):         # un disc d'un sol tema no ve en llista
        t = [t]
    out = []
    for x in t:
        try:
            s = int(x.get('duration') or 0)
        except (TypeError, ValueError):
            s = 0
        out.append({'n': str((x.get('@attr') or {}).get('rank') or ''), 'titol': x.get('name') or '',
                    'durada': f'{s // 60}:{s % 60:02d}' if s else ''})
    return out

def lastfm_top_temes(artista, key, n=200):
    """Els temes més escoltats d'un artista a Last.fm: [(títol, escoltes)] (per marcar els temes destacats)."""
    if not key:
        return []
    r = get('https://ws.audioscrobbler.com/2.0/?' + urllib.parse.urlencode(
        {'method': 'artist.gettoptracks', 'artist': artista, 'api_key': key, 'format': 'json', 'limit': n,
         'autocorrect': 1}), json_=True) or {}
    out = []
    for x in (r.get('toptracks') or {}).get('track', []) or []:
        try:
            out.append((x.get('name') or '', int(x.get('playcount') or 0)))
        except (TypeError, ValueError):
            pass
    return out


# ---------------- Apple Music ----------------
AP = 'https://music.apple.com'


def _seccio(s, patro):
    h = next((x for x in s.find_all('h2') if re.search(patro, x.get_text(), re.I)), None)
    if not h:
        return None
    el = h
    for _ in range(6):
        el = el.parent
        if el is None:
            return None
        if len(el.select('a[href*="/album/"], a[href*="/artist/"]')) >= 2:
            return el
    return None


def _album_de(d, artista, url_artista=None):
    """Diu si la pàgina d'un disc d'Apple Music és de l'artista (per les dades del disc o, si no n'hi ha,
    pel primer enllaç d'artista de la pàgina, que és el de la capçalera)."""
    autors = []
    for sc in d.select('script[type="application/ld+json"]'):
        try:
            j = json.loads(sc.string or sc.get_text() or '{}')
        except ValueError:
            continue
        for x in (j if isinstance(j, list) else [j]):
            if isinstance(x, dict) and x.get('byArtist'):
                ba = x['byArtist']
                autors += [y for y in (ba if isinstance(ba, list) else [ba]) if isinstance(y, dict)]
    if not autors:
        el = d.select_one('a[href*="/artist/"]')
        autors = [{'name': txt(el), 'url': el.get('href', '')}] if el else []
    url_id = lambda u: (re.search(r'/(\d+)(?:[/?]|$)', u or '') or [None, None])[1]
    for y in autors:
        if url_artista and url_id(y.get('url')) and url_id(y.get('url')) == url_id(url_artista):
            return True
        if N(y.get('name')) and N(y.get('name')) == N(artista):
            return True
    return False


def apple(artista, titol):
    out = {'artistes': [], 'discos': []}
    s = sopa(AP + '/es/search?term=' + urllib.parse.quote(artista))
    a = next((x['href'] for x in (s.select('a[href*="/artist/"]') if s else []) if N(x.get_text()) == N(artista)), None)
    if a:
        d = sopa(urllib.parse.urljoin(AP, a))
        box = _seccio(d, 'Artistas similares|Similar Artists') if d else None
        if box:
            vist = {}
            for x in box.select('a[href*="/artist/"]'):
                if txt(x) and txt(x) not in vist:
                    vist[txt(x)] = urllib.parse.urljoin(AP, x['href'].split('?')[0])
            out['artistes'] = [{'nom': k, 'url': v} for k, v in vist.items()][:25]
    s = sopa(AP + '/es/search?term=' + urllib.parse.quote(f'{artista} {titol}'))
    # el disc ha de ser de l'artista: si no, quan el nom és una paraula corrent («Borracho»)
    # Apple dona un senzill d'un altre artista i les seves recomanacions no hi tenen res a veure
    d = None
    for b in list(dict.fromkeys(x['href'].split('?')[0] for x in (s.select('a[href*="/album/"]') if s else [])
                                if N(titol) in N(x.get_text())))[:3]:
        p = sopa(urllib.parse.urljoin(AP, b))
        if p and _album_de(p, artista, a):
            d = p
            break
    if d:
        box = _seccio(d, 'También te puede gustar|You Might Also Like')
        if box:
            for li in box.select('li'):
                al = li.select_one('a[href*="/album/"]')
                if not al:
                    continue
                t = txt(al)
                ar = li.select_one('a[href*="/artist/"]')
                nom = txt(ar) if ar else txt(li).replace(t, '').strip()
                out['discos'].append({'titol': t, 'artista': nom, 'url': urllib.parse.urljoin(AP, al['href'].split('?')[0])})
    return out


_motiu_desc = {}


def _es_webp(b):
    return bool(b) and b[:4] == b'RIFF' and b[8:12] == b'WEBP'


def descarrega(url):
    """Una imatge. Es demana en JPEG: des del desembre de 2026 Discogs (i.discogs.com) envia WebP quan el navegador
    diu que l'accepta, i les caràtules es desen en JPEG (18/12/2026, Loveslug «Beef Jerky»). Si encara arriba en WebP,
    es torna a demanar sense imitar el navegador."""
    acc = {'Accept': 'image/jpeg,image/png;q=0.9,image/*;q=0.5,*/*;q=0.1'}
    try:
        b = get(url, headers=acc, binari=True)
        if b is None:
            _motiu_desc[url] = 'no existeix (404)'
        elif _es_webp(b):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=dict(acc, **{'User-Agent': UA})),
                                            timeout=30) as rr:
                    b2 = rr.read()
                if b2[:3] == b'\xff\xd8\xff':
                    return b2
            except Exception:
                pass
        return b
    except Exception as e:
        _motiu_desc[url] = repr(e)
        return None


def motiu_descarrega(url, b):
    """Per què no s'ha pogut fer servir una imatge baixada (per al registre; 17/12/2026)."""
    host = urllib.parse.urlparse(url or '').netloc
    if b:
        tipus = 'PNG' if b[:4] == b'\x89PNG' else 'WebP' if b[8:12] == b'WEBP' else 'GIF' if b[:3] == b'GIF' else \
            'HTML' if b.lstrip()[:1] == b'<' else f'{b[:4]!r}'
        return f'{host}: no és JPEG ({tipus}, {len(b)} bytes)'
    return f"{host}: {_motiu_desc.pop(url, 'sense resposta')}"

