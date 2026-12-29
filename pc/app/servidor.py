# -*- coding: utf-8 -*-
"""Servidor local de la Discoteca: http://localhost:8800
Només escolta el mateix PC (127.0.0.1): cap altre aparell de la xarxa ni d'internet hi pot entrar.
El mòbil i la tauleta fan servir la versió web (itutzo.github.io/discoteca), que llegeix del Dropbox.
A més, només accepta peticions fetes des de la mateixa Discoteca: una altra pàgina web oberta
al navegador no pot esborrar ni canviar res."""
import json, os, re, sys, shutil, subprocess, threading, time, urllib.error, urllib.parse, urllib.request
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import comu
from comu import llegeix, desa, BLOC, log
BLOC.ESPERA = 20      # la pàgina no espera més de 20 s si la tasca té les dades bloquejades (27/12/2026)

PORT = 8800
WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'web')
ESTAT = os.path.join(comu.DADES, 'estat.json')
proces = {'p': None}
SERVIDOR = {'srv': None}
TIPUS = {'.png': 'image/png', '.json': 'application/manifest+json', '.ico': 'image/x-icon'}
NO_AUTORITZAT = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Discoteca</title><body style="font:16px system-ui;padding:32px;max-width:520px;margin:auto;color:#1d1a19;background:#f3f1ef">
<h1 style="color:#8a1c1c">Discoteca</h1><p>Des del mòbil o la tauleta, fes servir <b>itutzo.github.io/discoteca</b>.</p></body>"""


def importar_caratules_inicials():
    """El primer cop copia les caràtules convertides des d'Access (Documents\\Discos_export\\jpg)."""
    origen = os.path.join(os.path.expanduser('~'), 'Documents', 'Discos_export', 'jpg')
    if not os.path.isdir(origen):
        return
    ja = set(os.listdir(comu.CARATULES))
    nous = [f for f in os.listdir(origen) if f.lower().endswith('.jpg') and f not in ja]
    if not nous:
        return
    log(f'Copiant {len(nous)} caràtules inicials des de {origen}')
    for f in nous:
        shutil.copy2(os.path.join(origen, f), os.path.join(comu.CARATULES, f))


# ---------- MusicBrainz per a la fitxa d'artista ----------
# La pàgina consulta MusicBrainz a través d'aquí: amb la identificació que MusicBrainz demana (User-Agent),
# una consulta per segon com a màxim i memòria d'una hora (obrir i tornar a obrir la fitxa no torna a preguntar).
MB_UA = {'User-Agent': 'Discoteca/1.0 ( https://github.com/itutzo/discoteca-app )', 'Accept': 'application/json'}
MB_CAMI = re.compile(r'(artist|release-group|release)(/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})?')
MB_BLOC = threading.Lock()
MB_ULTIM = [0.0]
MB_MEMORIA = {}


def consulta_mb(cami):
    """Retorna (codi, json) d'una consulta a l'API de MusicBrainz; `cami` és, p. ex., «artist/<id>?inc=url-rels»."""
    base, _, q = cami.partition('?')
    if not MB_CAMI.fullmatch(base):
        return 400, None
    url = 'https://musicbrainz.org/ws/2/' + base + '?' + (q + '&' if q else '') + 'fmt=json'
    ara = time.time()
    m = MB_MEMORIA.get(url)
    if m and ara - m[0] < 3600:
        return 200, m[1]
    for i in range(3):
        with MB_BLOC:
            comu.mb_torn()      # el mateix ritme que les tasques de completar.py (07/12/2026): mai més d'1 per segon
            MB_ULTIM[0] = time.time()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=MB_UA), timeout=20) as r:
                j = json.loads(r.read().decode('utf-8'))
            if len(MB_MEMORIA) > 500:
                MB_MEMORIA.clear()
            MB_MEMORIA[url] = (time.time(), j)
            return 200, j
        except urllib.error.HTTPError as e:
            if e.code == 503:
                comu.mb_caigut(marca=True)      # les tasques tampoc no hi pregunten durant 5 minuts
            if e.code not in (429, 502, 503, 504) or i == 2:
                return e.code, None
        except Exception:
            if i == 2:
                return 504, None
        time.sleep(2 if i == 0 else 5)
    return 504, None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(b)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(b)

    def _file(self, path, ctype):
        if not os.path.isfile(path):
            self.send_error(404)
            return
        with open(path, 'rb') as f:
            b = f.read()
        self.send_response(200)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(b)))
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        self.wfile.write(b)

    def _local(self):
        return self.client_address[0] in ('127.0.0.1', '::1', '::ffff:127.0.0.1')

    def _permes(self, q):
        if not self._local():
            return False
        # contra «DNS rebinding»: el navegador ha de dir que parla amb localhost
        host = (self.headers.get('Host') or '').lower()
        if host not in (f'localhost:{PORT}', f'127.0.0.1:{PORT}', 'localhost', '127.0.0.1'):
            return False
        # contra pàgines web estranyes que intentin fer canvis: l'origen ha de ser la mateixa Discoteca
        origen = self.headers.get('Origin')
        if origen and origen.lower() not in (f'http://localhost:{PORT}', f'http://127.0.0.1:{PORT}'):
            return False
        if self.command == 'POST' and (self.headers.get('Sec-Fetch-Site') or 'same-origin') not in ('same-origin', 'none'):
            return False
        return True

    def _denega(self):
        b = NO_AUTORITZAT.encode('utf-8')
        self.send_response(403)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _reanomena(self):
        """El títol o l'artista han canviat: es reanomenen ara mateix la carpeta del NAS i els arxius
        (si el completador ja treballa, ho farà ell en acabar o la propera vegada)."""
        if not (proces['p'] and proces['p'].poll() is None):
            proces['p'] = subprocess.Popen(
                [sys.executable, os.path.join(os.path.dirname(__file__), 'completar.py'), '--mode', 'reanomena'],
                creationflags=0x08000000 if os.name == 'nt' else 0)

    def _body(self):
        n = int(self.headers.get('Content-Length') or 0)
        return self.rfile.read(n) if n else b''

    # ---------- GET ----------
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        p = urllib.parse.unquote(u.path)
        q = urllib.parse.parse_qs(u.query)
        if p in ('/favicon.png', '/icona-180.png', '/icona-512.png', '/manifest.json', '/favicon.ico'):
            nom = 'favicon.png' if p == '/favicon.ico' else p[1:]
            return self._file(os.path.join(WEB, nom), TIPUS[os.path.splitext(nom)[1]])
        if not self._permes(q):
            return self._denega()
        if p in ('/', '/index.html'):
            return self._file(os.path.join(WEB, 'index.html'), 'text/html; charset=utf-8')
        if p == '/api/dades':
            try:
                comu.aplica_canvis_mobil()
            except Exception as e:
                log(f'Error incorporant canvis del mòbil: {e!r}')
            with BLOC:
                return self._json({'artistes': llegeix('artistes.json', {}), 'discs': llegeix('discs.json', [])})
        if p == '/api/mb':
            codi, j = consulta_mb((q.get('p') or [''])[0])
            return self._json(j if j is not None else {'error': codi}, 200 if j is not None else 502)
        if p == '/api/lastfm':
            return self._json(llegeix('lastfm.json', {}))
        if p == '/api/so':
            return self._json(llegeix('so.json', {}))
        if p == '/api/recs-tots':
            return self._json(llegeix('recs.json', {}))
        if p.startswith('/api/recs/'):
            recs = llegeix('recs.json', {})
            return self._json(recs.get(p.rsplit('/', 1)[1]) or {})
        if p == '/api/descarregar':
            try:
                comu.aplica_canvis_mobil()
            except Exception as e:
                log(f'Error incorporant canvis del mòbil: {e!r}')
            return self._json(llegeix('descarregar.json', []))
        if p == '/api/ignorats':
            return self._json(llegeix('ignorats.json', {'artistes': [], 'discos': []}))
        if p == '/api/estat':
            st = llegeix('estat.json', {})
            st['propi'] = bool(proces['p'] and proces['p'].poll() is None)      # llançat des d'aquesta pàgina
            st['en_marxa'] = st['propi'] or bool(comu.feina_en_marxa())        # o la tasca diària (29/12/2026)
            return self._json(st)
        if p == '/api/salut':
            return self._json(salut())
        if p == '/api/plex/reproductors':
            try:
                import plex
                if not plex.configurat():
                    return self._json({'configurat': False, 'reps': []})
                return self._json({'configurat': True, 'reps': [{k: r[k] for k in ('id', 'nom', 'pc')} for r in plex.reproductors()]})
            except Exception as e:
                log(f'Plex: error {e!r}')
                return self._json({'configurat': True, 'reps': [], 'motiu': str(e)})
        if p.startswith('/caratules/'):
            nom = os.path.basename(p)
            return self._file(os.path.join(comu.CARATULES, nom), 'image/jpeg')
        self.send_error(404)

    # ---------- POST ----------
    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        p = urllib.parse.unquote(u.path)
        q = urllib.parse.parse_qs(u.query)
        if not self._permes(q):
            return self._denega()
        try:
            if p == '/api/atura' and self._local():
                self._json({'ok': True})
                threading.Thread(target=SERVIDOR['srv'].shutdown, daemon=True).start()
                return
            if p == '/api/disc':
                rec = json.loads(self._body())
                base = rec.pop('_base', None)       # la fitxa tal com la va carregar la pàgina (29/12/2026)
                reanomena = False
                with BLOC:
                    discs = llegeix('discs.json', [])
                    k = str(rec.get('id'))
                    for i, d in enumerate(discs):
                        if str(d.get('id')) == k:
                            # la pàgina pot tenir una còpia antiga: la carpeta i els reanomenaments pendents
                            # els porta el programa, no el formulari
                            for c in ('carpeta', 'carpeta_nova', 'arxius_pendents', 'reanomena_nas'):
                                if d.get(c):
                                    rec[c] = d[c]
                            rec = comu.fusiona_desada(d, rec, base)   # ni marques ni dades noves de la tasca es perden
                            reanomena = comu.marca_reanomena(d, rec)
                            discs[i] = rec
                            break
                    else:
                        discs.append(rec)
                    desa('discs.json', discs)
                if reanomena:
                    self._reanomena()
                return self._json({'ok': True, 'id': rec.get('id')})
            if p == '/api/esborra':
                k = str(json.loads(self._body()).get('id'))
                with BLOC:
                    discs = llegeix('discs.json', [])
                    for d in discs:
                        if str(d.get('id')) == k and d.get('carpeta'):
                            # que la lectura del NAS no la torni a afegir com a pendent
                            ig = llegeix('ignorats.json', {'artistes': [], 'discos': []})
                            if d['carpeta'] not in ig.setdefault('carpetes', []):
                                ig['carpetes'].append(d['carpeta'])
                                desa('ignorats.json', ig)
                    desa('discs.json', [d for d in discs if str(d.get('id')) != k])
                return self._json({'ok': True})
            if p == '/api/artista':
                x = json.loads(self._body())
                nom = str(x.get('nom', '')).strip()
                if not nom:
                    return self._json({'ok': False}, 400)
                with BLOC:
                    arts = llegeix('artistes.json', {})
                    if x.get('id') and str(x['id']) in arts:
                        # corregir el nom d'un artista (s'aplica a tots els seus discos i a les seves carpetes del NAS)
                        canvia = arts[str(x['id'])] != nom
                        arts[str(x['id'])] = nom
                        desa('artistes.json', arts)
                        if canvia:
                            discs = llegeix('discs.json', [])
                            if comu.marca_reanomena_artista(discs, x['id']):
                                desa('discs.json', discs)
                                self._reanomena()
                        return self._json({'ok': True, 'id': str(x['id'])})
                    for k, v in arts.items():
                        if comu.N(v) == comu.N(nom):
                            return self._json({'ok': True, 'id': k})
                    k = 'a' + str(int(time.time() * 1000))
                    arts[k] = nom
                    desa('artistes.json', arts)
                return self._json({'ok': True, 'id': k})
            if p == '/api/descarregar':
                x = json.loads(self._body())
                with BLOC:
                    L = comu.aplica_descarregar(llegeix('descarregar.json', []), x)
                    desa('descarregar.json', L)
                return self._json({'ok': True})
            if p == '/api/ignora':
                x = json.loads(self._body())
                with BLOC:
                    ig = llegeix('ignorats.json', {'artistes': [], 'discos': []})
                    llista = ig.setdefault(x.get('tipus', 'artistes'), [])
                    if x.get('clau') and x['clau'] not in llista:
                        llista.append(x['clau'])
                    desa('ignorats.json', ig)
                return self._json({'ok': True})
            if p == '/api/caratula':
                k = os.path.basename(q.get('id', [''])[0])
                if not k:
                    return self._json({'ok': False}, 400)
                with open(os.path.join(comu.CARATULES, k + '.jpg'), 'wb') as f:
                    f.write(self._body())
                return self._json({'ok': True})
            if p == '/api/plex/play':
                import plex
                rec = json.loads(self._body() or b'{}')
                with BLOC:
                    discs = llegeix('discs.json', [])
                    arts = llegeix('artistes.json', {})
                d = next((x for x in discs if str(x.get('id')) == str(rec.get('id'))), None)
                if not d:
                    return self._json({'ok': False, 'motiu': 'No trobo el disc'})
                tema = None
                if rec.get('tema') is not None:
                    temes = d.get('temes') or []
                    i = int(rec['tema'])
                    tema = temes[i] if 0 <= i < len(temes) else None
                try:
                    return self._json(plex.reprodueix(d, arts.get(str(d.get('artista')), ''), tema, rec.get('desti') or None))
                except Exception as e:
                    log(f'Plex: error {e!r}')
                    return self._json({'ok': False, 'motiu': str(e)})
            if p == '/api/allmusic':
                # Obre al Chrome la cerca del disc a AllMusic (29/12/2026). El programa no hi fa cap consulta:
                # només obre la pestanya, com l'enllaç «Obre'l a AllMusic» de la fitxa.
                k = q.get('id', [''])[0]
                d = next((x for x in llegeix('discs.json', []) if str(x.get('id')) == k), None)
                if not d:
                    return self._json({'ok': False})
                nom = re.sub(r'^(.*), (The)$', r'\2 \1', llegeix('artistes.json', {}).get(str(d.get('artista')), ''), flags=re.I)
                comu.obre_navegador('https://www.allmusic.com/search/albums/'
                                    + urllib.parse.quote((nom + ' ' + (d.get('titol') or '')).strip(), safe=''))
                return self._json({'ok': True})
            if p == '/api/completa':
                if proces['p'] and proces['p'].poll() is None:
                    return self._json({'ok': False, 'motiu': 'Ja està treballant'})
                args = [sys.executable, os.path.join(os.path.dirname(__file__), 'completar.py')]
                mode = q.get('mode', ['tot'])[0]
                altra = comu.feina_en_marxa()
                if altra and mode != 'disc':     # «Completa aquest disc» sí que es fa (només aquell disc)
                    return self._json({'ok': False, 'motiu': f'Ja està treballant («{altra}»)'})
                args += ['--mode', mode]
                if q.get('n'):
                    args += ['--n', q['n'][0]]
                if q.get('id'):
                    args += ['--id', q['id'][0]]
                flags = 0x08000000 if os.name == 'nt' else 0   # sense finestra
                proces['p'] = subprocess.Popen(args, creationflags=flags)
                return self._json({'ok': True})
        except Exception as e:
            log(f'Error al servidor: {e!r}')
            return self._json({'ok': False, 'motiu': str(e)}, 500)
        self.send_error(404)


def salut():
    """Panell «Estat de la Discoteca» (29/12/2026): d'un cop d'ull, si tot va bé. Només llegeix: res d'internet."""
    out = {'ara': time.strftime('%Y-%m-%dT%H:%M:%S')}
    try:
        ok = comu.nas_connectat()
        out['nas'] = bool(ok)
        out['nas_motiu'] = '' if ok else (comu._nas.get('motiu') or '')
    except Exception as e:
        out['nas'], out['nas_motiu'] = None, repr(e)
    out['feina'] = comu.feina_en_marxa() or ''
    try:
        out['mb_pausa'] = int(comu.mb_caigut() or 0)
    except Exception:
        out['mb_pausa'] = 0
    out['feines'] = llegeix('salut.json', {})
    try:
        discs = llegeix('discs.json', [])
        out['discs'] = len(discs)
        out['pendents'] = sum(1 for d in discs if d.get('estat') == 'pendent')
        out['sense_font'] = sum(1 for d in discs if d.get('font_fallada'))
        out['falten'] = sum(1 for d in discs if d.get('falten'))
        out['nova_dif'] = sum(1 for d in discs if d.get('nova_dif'))
    except Exception as e:
        out['error_dades'] = repr(e)
    # avisos i errors del registre de les últimes 24 hores (els 8 últims) i línies de l'informe del format del NAS
    try:
        with open(comu.REGISTRE, 'rb') as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 400000))
            linies = f.read().decode('utf-8', 'replace').splitlines()[1:]
        des = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(time.time() - 86400))
        av = [l for l in linies if l[:19] >= des and re.search(r'AVÍS|ERROR|error ', l)]
        out['avisos_n'], out['avisos'] = len(av), av[-8:]
    except OSError:
        out['avisos_n'], out['avisos'] = 0, []
    try:
        with open(os.path.join(comu.DADES, 'format_nas_informe.txt'), encoding='utf-8') as f:
            inf = [l.strip() for l in f if l.strip()]
        out['informe_n'], out['informe'] = len(inf), inf[:12]
    except OSError:
        out['informe_n'], out['informe'] = 0, []
    return out


class Servidor(ThreadingHTTPServer):
    # Al Windows, «reutilitzar l'adreça» deixa obrir una segona Discoteca al mateix port: llavors la vella
    # continua contestant i els canvis nous no es veuen. Sense això, la segona veu que el port és ocupat.
    allow_reuse_address = os.name != 'nt'


def reprograma_tasca():
    """Torna a registrar la tasca diària amb la ruta actual de la carpeta (per si s'ha mogut)."""
    try:
        import eines, contextlib, io
        with contextlib.redirect_stdout(io.StringIO()):
            eines.programar('14:30')
    except Exception as e:
        log(f'No s\'ha pogut reprogramar la tasca diària: {e!r}')


def vigila_carpetes_noves(cada=600, quiet=600):
    """Discos copiats a Mi Musica (29/12/2026, Ignasi: «no els reconeixia o llegia al NAS»): abans només es llegien a
    la tasca de les 14:30 o amb un botó, i els copiats a la tarda no apareixien fins a la nit. Mentre la Discoteca és
    oberta, cada 10 minuts es mira la llista de carpetes (només els noms, no s'obre res) i, si n'hi ha alguna que no
    és de cap fitxa ni ignorada i fa 10 minuts que no canvia (la còpia ja ha acabat), es llança `completar.py --mode
    nous` (llegir el NAS, ajuntar, completar els discos nous i el guardià), si no hi ha cap altre procés treballant.
    Cada carpeta només fa llançar el procés una vegada per sessió."""
    vistes = set()
    while True:
        time.sleep(cada)
        try:
            arrel = comu.config().get('carpeta_musica', r'C:\SynologyMusic\Mi Musica')
            if not os.path.isdir(arrel) or (proces['p'] and proces['p'].poll() is None) or comu.feina_en_marxa():
                continue            # una altra feina en marxa: es torna a mirar d'aquí a 10 minuts (29/12/2026)
            with BLOC:
                discs = llegeix('discs.json', [])
                ig = llegeix('ignorats.json', {})
            conegudes = {d.get('carpeta') for d in discs} | set(ig.get('carpetes', []))
            ara = time.time()
            noves = [e.name for e in os.scandir(arrel) if e.is_dir() and not e.name.startswith('.')
                     and e.name not in conegudes and e.name not in vistes and ara - e.stat().st_mtime > quiet]
            if not noves:
                continue
            vistes.update(noves)
            log(f'Carpetes noves a Mi Musica ({len(noves)}: {"; ".join(noves[:5])}{" …" if len(noves) > 5 else ""}): '
                f'es llegeixen i es completen ara')
            proces['p'] = subprocess.Popen(
                [sys.executable, os.path.join(os.path.dirname(__file__), 'completar.py'), '--mode', 'nous'],
                creationflags=0x08000000 if os.name == 'nt' else 0)
        except Exception as e:
            log(f'Vigilant carpetes noves: error {e!r}')


def main():
    importar_caratules_inicials()
    threading.Thread(target=reprograma_tasca, daemon=True).start()
    threading.Thread(target=vigila_carpetes_noves, daemon=True).start()
    try:
        srv = Servidor(('127.0.0.1', PORT), Handler)
        SERVIDOR['srv'] = srv
    except OSError:
        # ja està obert: només obrim el navegador
        comu.obre_navegador(f'http://localhost:{PORT}/')
        return
    print(f'Discoteca oberta a http://localhost:{PORT}/  (tanca aquesta finestra per aturar-la)')
    threading.Timer(0.8, lambda: comu.obre_navegador(f'http://localhost:{PORT}/')).start()
    srv.serve_forever()


if __name__ == '__main__':
    main()
