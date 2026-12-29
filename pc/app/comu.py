# -*- coding: utf-8 -*-
"""Funcions comunes de la Discoteca: rutes, lectura i escriptura segura de dades."""
from difflib import SequenceMatcher
import functools, json, os, re, shutil, threading, time, unicodedata, configparser, datetime

ARREL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # ...\Discoteca
DADES = os.path.join(ARREL, 'dades')
CARATULES = os.path.join(ARREL, 'caratules')
COPIES = os.path.join(DADES, 'copies')
REGISTRE = os.path.join(DADES, 'registre.txt')
CONFIG_DIR = os.path.join(os.path.expanduser('~'), '.discoteca')
CONFIG = os.path.join(CONFIG_DIR, 'config.ini')

for d in (DADES, CARATULES, COPIES):
    os.makedirs(d, exist_ok=True)

class _Bloc:
    """El bloc per llegir, canviar i desar les dades, ara també entre processos (27/12/2026, cas American Dog): la
    tasca diària, «Completa aquest disc» i la pàgina són processos diferents i, amb un bloc només de fils, un procés
    podia desar la llista de discos que havia llegit abans que l'altre hi desés els seus canvis (un disc trobat va
    quedar sense l'enllaç de Discogs). A més del bloc de fils, s'agafa un arxiu de bloqueig fora de Dropbox
    (`~/.discoteca/bloc-<carpeta>.lock`, un per carpeta de dades: les proves amb una còpia no esperen el programa).
    Si l'altre procés el té més de `ESPERA` segons (per exemple, mentre reanomena carpetes del NAS), es continua
    com abans, sense esperar més, i es diu al registre: mai es queda penjat."""
    ESPERA = 120

    def __init__(self):
        self._r, self._n, self._f = threading.RLock(), 0, None

    def _agafa_arxiu(self):
        import hashlib
        os.makedirs(CONFIG_DIR, exist_ok=True)
        ruta = os.path.join(CONFIG_DIR, 'bloc-%s.lock' % hashlib.md5(os.path.normcase(DADES).encode('utf-8')).hexdigest()[:8])
        f = open(ruta, 'a+b')
        fi = time.time() + self.ESPERA
        while True:
            try:
                if os.name == 'nt':
                    import msvcrt
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return f
            except OSError:
                if time.time() > fi:
                    f.close()
                    try:
                        log(f'AVÍS: un altre procés de la Discoteca té les dades bloquejades fa més de {self.ESPERA} s; es continua sense esperar-lo')
                    except Exception:
                        pass
                    return None
                time.sleep(0.2)

    def _deixa_arxiu(self, f):
        try:
            if os.name == 'nt':
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            f.close()

    def acquire(self, *a, **k):
        r = self._r.acquire(*a, **k)
        if r:
            if self._n == 0:
                try:
                    self._f = self._agafa_arxiu()
                except Exception:
                    self._f = None
            self._n += 1
        return r

    def release(self):
        self._n -= 1
        if self._n == 0 and self._f is not None:
            f, self._f = self._f, None
            self._deixa_arxiu(f)
        self._r.release()

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()
        return False


# ---- Una sola feina alhora (29/12/2026, revisió de fiabilitat) ----
# La tasca de les 14:30, els botons de la pàgina i el vigilant de carpetes noves són processos diferents de
# completar.py. Abans res impedia que en corressin dos alhora: es trepitjaven les desades, reanomenaven el NAS a la
# vegada i feien el doble de consultes a Discogs (429). Ara cada execució agafa un bloqueig de feina (fora de Dropbox,
# l'allibera el sistema si el procés es tanca de cop) i n'apunta el mode, perquè la pàgina sàpiga qui treballa.
_FEINA = {'f': None}


def _ruta_feina():
    import hashlib
    clau = hashlib.md5(os.path.normcase(DADES).encode('utf-8')).hexdigest()[:8]
    return os.path.join(CONFIG_DIR, f'feina-{clau}.lock'), os.path.join(CONFIG_DIR, f'feina-{clau}.json')


def _prova_bloqueig(f):
    try:
        if os.name == 'nt':
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def agafa_feina(mode, espera=0):
    """Agafa el bloqueig de feina (esperant com a molt `espera` segons). Torna True si l'ha agafat; es manté fins que
    el procés acaba. Si l'arxiu no es pot fer servir, torna True (com abans: mai atura res)."""
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        ruta, info = _ruta_feina()
        f = open(ruta, 'a+b')
    except OSError:
        return True
    fi = time.time() + espera
    while not _prova_bloqueig(f):
        if time.time() >= fi:
            f.close()
            return False
        time.sleep(5)
    _FEINA['f'] = f
    try:
        with open(info, 'w', encoding='utf-8') as g:
            json.dump({'mode': mode, 'pid': os.getpid(), 'inici': datetime.datetime.now().isoformat(timespec='seconds')}, g)
    except OSError:
        pass
    return True


def feina_en_marxa():
    """El mode de la feina que corre ara (tasca diària, botó o vigilant), o '' si no n'hi ha cap."""
    if _FEINA['f']:
        return 'aquest procés'
    try:
        ruta, info = _ruta_feina()
        if not os.path.exists(ruta):
            return ''
        with open(ruta, 'a+b') as f:
            if _prova_bloqueig(f):
                if os.name == 'nt':
                    import msvcrt
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
                return ''                      # en tancar l'arxiu (no Windows) el bloqueig es deixa sol
        try:
            with open(info, encoding='utf-8') as g:
                return json.load(g).get('mode') or 'feina'
        except (OSError, ValueError):
            return 'feina'
    except OSError:
        return ''


BLOC = _Bloc()

PLANTILLA_CONFIG = """[discoteca]
# Usuari de Discogs i de Last.fm
usuari_discogs = itutzo
usuari_lastfm = itutzo

# Escriu aquí la teva clau personal de Discogs (Discogs > Settings > Developers > Generate new token)
discogs_token =

# Escriu aquí la teva API key de Last.fm (https://www.last.fm/api/account/create)
lastfm_key =

# Carpeta de música del NAS
carpeta_musica = C:\\SynologyMusic\\Mi Musica

# Adreça del NAS a casa (per no canviar noms d'arxius quan no hi ha connexió). Si es deixa buida, es busca sola
nas_adreca =

# Clau del Plex per fer sonar els discos al Plexamp (app.plex.tv > disc > ⋯ > Info > Mostra l'XML: el codi del final de l'adreça, després de «X-Plex-Token=»)
plex_token =

# Quants discos completa cada vegada
discos_per_tanda = 100
"""


def config():
    os.makedirs(CONFIG_DIR, exist_ok=True)
    if not os.path.exists(CONFIG):
        with open(CONFIG, 'w', encoding='utf-8') as f:
            f.write(PLANTILLA_CONFIG)
    c = configparser.ConfigParser(interpolation=None)
    c.read(CONFIG, encoding='utf-8')
    return c['discoteca'] if 'discoteca' in c else {}


def clau_mobil():
    """Clau d'accés per al mòbil i la tauleta (es crea sola el primer cop)."""
    import secrets
    config()
    cp = configparser.ConfigParser(interpolation=None)
    cp.read(CONFIG, encoding='utf-8')
    if not cp.has_section('discoteca'):
        cp.add_section('discoteca')
    k = cp.get('discoteca', 'clau_mobil', fallback='').strip()
    if not k:
        k = secrets.token_urlsafe(12)
        with open(CONFIG, 'a', encoding='utf-8') as f:
            f.write(f"\n# Clau perquè el mòbil i la tauleta puguin entrar (no la comparteixis)\nclau_mobil = {k}\n")
    return k


def ip_local():
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('192.168.1.1', 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return '127.0.0.1'


def llegeix(nom, defecte):
    p = os.path.join(DADES, nom)
    if not os.path.exists(p):
        return defecte
    with open(p, encoding='utf-8') as f:
        t = f.read()
    try:
        return json.loads(t)
    except json.JSONDecodeError as e:
        # arxiu amb un tros repetit al final (07/12/2026: la pàgina i «Completa aquest disc» van escriure alhora i
        # discs.json va quedar amb 60 lletres de més; tota la Discoteca donava «Error: Extra data»). Si el principi
        # és un arxiu sencer i el que sobra és curt, es fa servir el principi, es desa una còpia de l'espatllat i
        # s'arregla. Qualsevol altre error es diu, com sempre.
        if e.msg != 'Extra data' or len(t) - e.pos > 100000:
            raise
        dades = json.JSONDecoder().raw_decode(t)[0]
        try:
            os.makedirs(COPIES, exist_ok=True)
            with open(os.path.join(COPIES, f'{nom[:-5]}-espatllat-{datetime.datetime.now():%Y-%m-%d-%H%M%S}.json'),
                      'w', encoding='utf-8', newline='') as f:
                f.write(t)
            log(f'AVÍS: {nom} tenia {len(t) - e.pos} lletres de més al final; arreglat (còpia a dades\\copies)')
            desa(nom, dades)
        except Exception:
            pass
        return dades


# ---- MusicBrainz compartit entre processos (07/12/2026) ----
# La pàgina (servidor.py) i les tasques (completar.py) són processos diferents i cadascun portava el seu ritme d'una
# consulta per segon: si treballaven alhora (la tasca de les 14:30 i «Completa aquest disc»), MusicBrainz rebia el
# doble i deia 503 a tot. Ara el torn i la pausa es comparteixen amb un arxiu petit fora de Dropbox.
MB_ESTAT = os.path.join(CONFIG_DIR, 'musicbrainz.json')
MB_RITME = 1.1          # segons entre consultes (MusicBrainz demana com a màxim una per segon)
MB_PAUSA = 300          # després d'un 503, 5 minuts sense consultar-hi (cap procés)


def _mb_estat():
    try:
        with open(MB_ESTAT, encoding='utf-8') as f:
            j = json.load(f)
        return j if isinstance(j, dict) else {}
    except Exception:
        return {}


def _mb_desa(j):
    try:
        t = f'{MB_ESTAT}.{os.getpid()}.tmp'
        with open(t, 'w', encoding='utf-8') as f:
            json.dump(j, f)
        os.replace(t, MB_ESTAT)
    except Exception:
        pass


def mb_torn():
    """Espera el torn per fer una consulta a MusicBrainz (ritme compartit per tots els processos de la Discoteca).
    Un arxiu de bloqueig (creat en exclusiva) fa que dos processos no agafin el mateix torn; si un procés es tanca
    a mig torn, el bloqueig caduca sol als 5 segons."""
    bloc = MB_ESTAT + '.bloc'
    for _ in range(100):
        try:
            fd = os.open(bloc, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(bloc) > 5:
                    os.remove(bloc)
            except OSError:
                pass
            time.sleep(0.1)
            continue
        except OSError:
            break                       # sense accés a l'arxiu: es fa servir només el ritme propi del procés
        try:
            j = _mb_estat()
            espera = MB_RITME - (time.time() - float(j.get('ultim') or 0))
            if espera > 0:
                time.sleep(min(espera, MB_RITME))
            j['ultim'] = time.time()
            _mb_desa(j)
            return
        finally:
            os.close(fd)
            try:
                os.remove(bloc)
            except OSError:
                pass


def torn_compartit(nom, ritme):
    """El mateix que mb_torn() per a una altra font (29/12/2026, Discogs: límit de 60 consultes per minut per token).
    Si la tasca diària i «Completa aquest disc» treballen alhora, abans feien el doble de consultes i Discogs
    responia 429 (30-60 s d'espera). L'última consulta de tots els processos es desa a ~/.discoteca/torn-<nom>."""
    arxiu = os.path.join(CONFIG_DIR, f'torn-{nom}')
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
    except OSError:
        pass
    bloc = arxiu + '.bloc'
    for _ in range(100):
        try:
            fd = os.open(bloc, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(bloc) > 5:
                    os.remove(bloc)
            except OSError:
                pass
            time.sleep(0.05)
            continue
        except OSError:
            return                       # sense accés a l'arxiu: només el ritme propi del procés
        try:
            try:
                with open(arxiu, encoding='utf-8') as f:
                    ultim = float(f.read().strip() or 0)
            except (OSError, ValueError):
                ultim = 0
            espera = ritme - (time.time() - ultim)
            if espera > 0:
                time.sleep(min(espera, ritme))
            try:
                with open(arxiu, 'w', encoding='utf-8') as f:
                    f.write(repr(time.time()))
            except OSError:
                pass
            return
        finally:
            os.close(fd)
            try:
                os.remove(bloc)
            except OSError:
                pass


MB_PAUSES = (20, 60, MB_PAUSA)     # 29/12/2026: pausa esglaonada (abans, 5 minuts al primer 503)


def mb_caigut(marca=False):
    """Segons de pausa que queden després d'un 503 de MusicBrainz (0 si no n'hi ha). Amb marca=True, n'apunta un ara.
    29/12/2026 (revisió d'agilitat): MusicBrainz respon aproximadament la meitat de les vegades, i 5 minuts de pausa
    al primer 503 el deixaven a zero. Ara la pausa creix amb els 503 seguits: 20 s, 60 s i 5 minuts; una resposta
    bona (mb_be) la torna a començar."""
    j = _mb_estat()
    n = int(j.get('n') or 1)
    if marca:
        recent = time.time() - float(j.get('caigut') or 0) < MB_PAUSA + 120
        n = min(n + 1, len(MB_PAUSES)) if recent and j.get('n') else 1
        j['caigut'], j['n'] = time.time(), n
        _mb_desa(j)
        return MB_PAUSES[n - 1]
    pausa = MB_PAUSES[min(n, len(MB_PAUSES)) - 1]
    return max(0.0, pausa - (time.time() - float(j.get('caigut') or 0)))


def mb_be():
    """MusicBrainz ha respost bé: la propera pausa tornarà a començar per la curta."""
    j = _mb_estat()
    if j.get('n'):
        j['n'] = 0
        _mb_desa(j)


def desa(nom, dades):
    """Escriu de manera atòmica i guarda una còpia diària."""
    with BLOC:
        p = os.path.join(DADES, nom)
        if os.path.exists(p):
            avui = datetime.date.today().isoformat()
            copia = os.path.join(COPIES, f'{nom[:-5]}-{avui}.json')
            if not os.path.exists(copia):
                try:
                    shutil.copy2(p, copia)
                    netejar_copies()
                except OSError:
                    pass
        # un arxiu temporal per a cada procés: la pàgina (servidor.py) i completar.py són processos diferents i, amb
        # el mateix nom, si desaven alhora barrejaven el contingut (07/12/2026)
        tmp = f'{p}.{os.getpid()}.tmp'
        text = json.dumps(dades, ensure_ascii=False, separators=(',', ':'))
        with open(tmp, 'w', encoding='utf-8') as f:
            f.write(text)
        # Dropbox, l'antivirus o l'altre procés (la pàgina llegint) poden tenir l'arxiu obert un moment: ho tornem a
        # provar sovint (esperes curtes: el forat per canviar l'arxiu sol ser curt) durant 3 minuts com a molt. Mai
        # s'hi escriu directament: si algú el llegís a mitges veuria un arxiu trencat (07/12/2026, prova_desa al PC).
        # Si no hi ha manera, es diu l'error i l'arxiu es queda com estava (la desada següent ho tornarà a provar).
        limit, espera = time.time() + 180, 0.05
        while True:
            try:
                os.replace(tmp, p)
                return
            except PermissionError:
                if time.time() > limit:
                    try:
                        os.remove(tmp)
                    except OSError:
                        pass
                    raise
                time.sleep(espera)
                espera = min(espera * 1.5, 1.0)


def netejar_copies(guardar=30):
    fitxers = sorted(os.listdir(COPIES))
    per_nom = {}
    for f in fitxers:
        per_nom.setdefault(f.rsplit('-', 3)[0], []).append(f)
    for llista in per_nom.values():
        for f in llista[:-guardar]:
            try:
                os.remove(os.path.join(COPIES, f))
            except OSError:
                pass


def obre_navegador(url):
    """Obre la pàgina amb Chrome (mai amb Edge, encara que sigui el navegador predeterminat del Windows)."""
    import subprocess, webbrowser
    for base in (os.environ.get('ProgramFiles'), os.environ.get('ProgramFiles(x86)'), os.environ.get('LOCALAPPDATA')):
        chrome = os.path.join(base or '', 'Google', 'Chrome', 'Application', 'chrome.exe')
        if base and os.path.isfile(chrome):
            subprocess.Popen([chrome, url])
            return
    webbrowser.open(url)


MIDA_MAX_REGISTRE = 2 * 1024 * 1024


def log(text):
    linia = f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}  {text}"
    try:
        print(linia, flush=True)
    except Exception:
        pass
    try:
        # quan el registre passa de 2 MB, el vell es guarda a registre-anterior.txt i se'n comença un de nou
        if os.path.getsize(REGISTRE) > MIDA_MAX_REGISTRE:
            os.replace(REGISTRE, os.path.join(DADES, 'registre-anterior.txt'))
    except OSError:
        pass
    with open(REGISTRE, 'a', encoding='utf-8') as f:
        f.write(linia + '\n')


# --- el NAS (Synology Drive) hi és? ---------------------------------------------------------------
# Si es reanomenen carpetes o arxius de «Mi Musica» mentre el Synology Drive no té connexió amb el NAS, el canvi
# només es fa al PC i, quan torna la connexió, el client es queda amb els dos noms (carpetes repetides i còpies
# «..._CaseConflict.mp3», com el 04/11/2026). Abans de canviar cap nom es comprova que el NAS respon.
SYNO = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'SynologyDrive')
_IP_LOCAL = re.compile(r'\b((?:192\.168|10)\.\d{1,3}\.\d{1,3}(?:\.\d{1,3})?|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}):(\d{2,5})\b')
_ERR_SYNO = re.compile(r'Fail to open channel|error while connecting|I/O error', re.I)
_nas = {'t': 0, 'ok': True, 'avis': False}


def _cua(ruta, n=65536):
    """Les últimes línies d'un arxiu de text (sense llegir-lo sencer)."""
    try:
        with open(ruta, 'rb') as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - n))
            return f.read().decode('utf-8', 'replace').splitlines()
    except OSError:
        return []


def adreca_nas():
    """L'adreça del NAS a la xarxa de casa: «nas_adreca = 192.168.0.27:6690» al config.ini o, si no hi és,
    la que fa servir el Synology Drive (la seva base de dades o el seu registre). None si no se sap."""
    a = str(config().get('nas_adreca', '') or '').strip()
    if a:
        h, _, p = a.partition(':')
        return h, int(p or 6690)
    try:
        import sqlite3, tempfile
        db = os.path.join(SYNO, 'data', 'db', 'sys.sqlite')
        if os.path.exists(db):
            tmp = os.path.join(tempfile.gettempdir(), 'discoteca-syno-sys.sqlite')
            shutil.copyfile(db, tmp)          # una còpia: el Synology Drive té l'original obert
            con = sqlite3.connect(tmp)
            try:
                for ip, port in con.execute('SELECT server_ip, server_port FROM connection_table'):
                    m = _IP_LOCAL.match(f'{ip}:{port}')
                    if m:
                        return m.group(1), int(m.group(2))
            finally:
                con.close()
    except Exception:
        pass
    # el registre de la interfície del Synology Drive porta l'adreça de casa a cada intent de connexió
    for linia in reversed(_cua(os.path.join(SYNO, 'log', 'ui.log'), 1 << 20)):
        m = _IP_LOCAL.search(linia)
        if m:
            return m.group(1), int(m.group(2))
    return None


# 28/12/2026: el Synology Drive estava tancat de 15:01 a 15:41 i a les 15:40 el guardià va canviar l'any de 218
# carpetes: el NAS responia, però el client no era en marxa per veure els canvis de nom. En tornar-se a obrir, va
# tornar a baixar les carpetes amb el nom vell i va pujar les noves com si fossin discos nous (discos doblats).
# Ara, a més del NAS, cal que el client (el seu «daemon») sigui en marxa.
_PID_SYNO = re.compile(r'^\d{4}-\d\d-\d\dT[\d:]+ \(\s*(\d+):')
_SYNO_PARA = ('unlink daemon', 'WorkerManager: stop all worker')
_SYNO_ENGEGA = 'is now running in the background'


def syno_en_marxa():
    """(True/False, motiu): el client del Synology Drive és en marxa. Ho diu el seu registre (daemon.log): l'última
    línia porta el número del procés, que ha de ser viu, i després de l'últim «engegat» no hi pot haver «aturat».
    Si no hi ha registre (no és aquest PC o no hi ha Synology Drive), True, com abans."""
    try:
        logs = [os.path.join(SYNO, 'log', f) for f in os.listdir(os.path.join(SYNO, 'log')) if f.startswith('daemon.log')]
    except OSError:
        return True, ''
    if not logs:
        return True, ''
    linies = _cua(max(logs, key=lambda f: os.path.getmtime(f) if os.path.exists(f) else 0), 65536)
    para = max((i for i, l in enumerate(linies) if any(m in l for m in _SYNO_PARA)), default=-1)
    engega = max((i for i, l in enumerate(linies) if _SYNO_ENGEGA in l), default=-1)
    if para > engega:
        return False, 'el Synology Drive està tancat'
    pid = next((m.group(1) for m in map(_PID_SYNO.match, reversed(linies)) if m), None)
    if pid and os.name == 'nt':
        try:
            import subprocess
            r = subprocess.run(['tasklist', '/FI', f'PID eq {pid}', '/NH', '/FO', 'CSV'], capture_output=True,
                               text=True, timeout=15, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            if r.returncode == 0 and f'"{pid}"' not in r.stdout:
                return False, 'el Synology Drive està tancat'
        except Exception:
            pass        # si no es pot preguntar a Windows, es fa cas del registre
    return True, ''


def nas_connectat(cache=120):
    """True si es poden reanomenar carpetes i arxius del NAS sense perill: el NAS respon a la xarxa de casa i el
    Synology Drive no està donant errors de connexió ara mateix. Si no se sap l'adreça del NAS, True (com abans)."""
    import socket
    if time.time() - _nas['t'] < cache:
        return _nas['ok']
    ok, motiu = True, ''
    a = adreca_nas()
    if a:
        try:
            socket.create_connection(a, timeout=4).close()
        except OSError:
            ok, motiu = False, f'el NAS ({a[0]}) no respon'
    elif not _nas['avis']:
        _nas['avis'] = True
        log('  NAS: no sé l\'adreça del NAS per comprovar si hi és (es pot posar «nas_adreca» al config.ini)')
    ui = os.path.join(SYNO, 'log', 'ui.log')
    try:
        recent = time.time() - os.path.getmtime(ui) < 600
    except OSError:
        recent = False
    if ok and recent and any(_ERR_SYNO.search(l) for l in _cua(ui, 8192)[-15:]):
        ok, motiu = False, 'el Synology Drive té errors de connexió'
    if ok:
        ok, motiu = syno_en_marxa()
    if not ok and _nas['ok']:
        log(f'  NAS: {motiu}; no es canvia cap nom de carpeta ni d\'arxiu fins que torni la connexió')
    _nas.update(t=time.time(), ok=ok, motiu=motiu or '')
    return ok


def N(s):
    """Normalitza noms per comparar: sense accents, articles ni signes."""
    s = unicodedata.normalize('NFD', str(s or '')).encode('ascii', 'ignore').decode().lower()
    s = re.sub(r'\s*\(\d+\)$', '', s)          # "Tool (2)" de Discogs
    s = re.sub(r',\s*the$', '', s)
    s = re.sub(r'\b(the|a|an)\b', '', s)
    return re.sub(r'[^a-z0-9]', '', s)


# Norma de l'Ignasi (14/11/2026): un grup que ja tens es reconeix encara que estigui escrit diferent, i el nom bo és
# el de la portada del disc, que és el que ell ja hi té («Million $ Reload», no «Million Dollar Reload»). Els símbols
# es llegeixen com a paraules, les abreviatures es despleguen, els números en lletres valen com a xifres, i no compten
# «The», la inicial del mig amb punt ni les lletres doblades. Cap altra falta: «Ryan Adams» no és «Bryan Adams».
# És la mateixa regla que la funció claus() de la pàgina (index.html), que fa servir «Per a tu».
_SIMBOL = {'$': ('dollar', 's', ''), '@': ('at', 'a'), '%': ('percent', ''), '#': ('number', ''), '!': ('', 'i'),
           '€': ('euro', 'e'), '£': ('pound', 'l')}
_PARAULA = {'dr': 'doctor', 'st': 'saint', 'mt': 'mount', 'mr': 'mister', 'mrs': 'missus', 'jr': 'junior',
            'sr': 'senior', 'bros': 'brothers', 'vs': 'versus', 'n': 'and', 'y': 'and', 'et': 'and',
            **{w: str(i) for i, w in enumerate('zero one two three four five six seven eight nine ten eleven twelve '
                                               'thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty'.split())},
            'hundred': '100', 'thousand': '1000', 'million': '1000000'}


@functools.lru_cache(maxsize=None)
def claus_nom(nom):
    """Totes les maneres equivalents d'escriure un nom d'artista, per comparar-lo amb els que ja tens: n'hi ha prou que
    en coincideixi una. Inclou sempre N(nom)."""
    s = ''.join(c for c in unicodedata.normalize('NFD', str(nom or '').lower()) if not unicodedata.combining(c))
    s = re.sub(r"[’‘`´]", "'", s)
    s = re.sub(r'\s*[\(\[][^\)\]]*[\)\]]', ' ', s)
    s = re.sub(r'\s*[&+]\s*', ' and ', s)
    v = [s]
    for c, op in _SIMBOL.items():
        if c in s:
            v = [x.replace(c, f' {o} ' if o else '') for x in v for o in op]
    K = set()
    for x in v[:8]:
        x = unicodedata.normalize('NFD', x).encode('ascii', 'ignore').decode()
        w = [p for p in re.sub(r'[^a-z0-9]+', ' ', re.sub(r',\s*the\s*$', '', x)).split() if p != 'the']
        K.add(''.join(_PARAULA.get(p, p) for p in w))
        K.add(''.join(w))
        K.add(''.join(re.sub(r'([a-z])\1+', r'\1', _PARAULA.get(p, p)) for p in w))
    m = re.sub(r'(\b[a-z]{2,}\s+)[a-z]\.\s+(?=\S)', r'\1', s)
    if m != s:
        K.add(N(m))
    K.add(N(nom))
    K.discard('')
    return frozenset(K)


def artista_principal(a):
    """El primer artista d'un disc amb convidats («Levee Walkers, Ayron Jones», «Levee Walkers Featuring Ayron Jones»
    -> «Levee Walkers»; 09/12/2026). Només per comparar amb l'artista de la carpeta."""
    return re.split(r'\s*,\s*|\s+(?:feat(?:uring)?\.?|ft\.)\s+', str(a or ''), maxsplit=1, flags=re.I)[0].strip()


def sense_banda(a):
    """El músic sense la seva banda d'acompanyament: «Bob Seger And The Silver Bullet Band» -> «Bob Seger», «Tom Petty
    & The Heartbreakers» -> «Tom Petty» (29/12/2026, «Night Moves»). Només per comparar amb l'artista de la fitxa quan
    el disc ja s'ha trobat pels temes; no canvia cap nom."""
    return re.split(r'\s+(?:and|&|with|y|i)\s+(?:the|his|her|los|las|els|les)\s+', str(a or ''), maxsplit=1, flags=re.I)[0].strip()


def mateix_artista(a, b):
    """Dos noms d'artista són el mateix grup escrit diferent (vegeu claus_nom)."""
    return N(a) == N(b) or bool(claus_nom(a) & claus_nom(b))


_UNIO = {'the', 'and', 'with', 'featuring', 'feat', 'ft', 'y', 'i', 'et', 'und', 'con', 'amb'}


def mateixos_musics(a, b):
    """Els mateixos noms units de manera diferent: «Thelonious Monk Quartet With John Coltrane» (portada) = «The
    Thelonious Monk Quartet, John Coltrane» (Discogs), «X & Y» = «X and Y» = «X, Y» (27/12/2026). Mateixes paraules,
    sense comptar «the», «and», «with», «feat.», comes ni «&»; com a mínim dues paraules."""
    def paraules(x):
        x = unicodedata.normalize('NFD', re.sub(r'\s*\(\d+\)$', '', str(x or ''))).encode('ascii', 'ignore').decode()
        return {w for w in re.findall(r'[a-z0-9]+', x.lower()) if w not in _UNIO}
    pa, pb = paraules(a), paraules(b)
    return len(pa) >= 2 and pa == pb


NUMS = {'one': '1', 'two': '2', 'three': '3', 'four': '4', 'five': '5', 'six': '6', 'seven': '7', 'eight': '8',
        'nine': '9', 'ten': '10', 'eleven': '11', 'twelve': '12', 'thirteen': '13', 'fourteen': '14', 'fifteen': '15',
        'sixteen': '16', 'seventeen': '17', 'eighteen': '18', 'nineteen': '19', 'twenty': '20',
        'i': '1', 'ii': '2', 'iii': '3', 'iv': '4', 'v': '5', 'vi': '6', 'vii': '7', 'viii': '8', 'ix': '9', 'x': '10'}


# notes d'edició o de format que porten els noms de les carpetes baixades i que no són del títol del disc
SOROLL = r'remaster|reissue|re-issue|deluxe|edition|expanded|anniversary|bonus|explicit|kbps|\b320\b|\b256\b|\b192\b|flac|mp3|web|rip|vinyl|lossless'


# identificadors que porten alguns noms de carpeta baixats o copiats d'un enllaç (MusicBrainz, Discogs):
# «Recuerda Tu Muerte (df9ee6b2-c437-445a-8302-c8d2faf1fe45)». No són del nom del disc ni del grup, i els seus
# guions i xifres es llegien com «Artista - Any - Títol» (any «8302»). Norma general del 05/12/2026.
_ID_SOROLL = re.compile(r'\s*[\(\[]?\s*(?:https?://\S+|\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b)\s*[\)\]]?', re.I)


def sense_ids(s):
    """Treu els identificadors (UUID de MusicBrainz, enllaços) d'un nom de carpeta o de disc."""
    s = str(s or '')
    t = re.sub(r'\s+', ' ', _ID_SOROLL.sub(' ', s)).strip(' -–—.')
    return t or s


def mida_jpeg(b):
    """Amplada i alçada d'una imatge JPEG (només llegeix la capçalera); None si no es pot saber."""
    if not b or b[:2] != b'\xff\xd8':
        return None
    i = 2
    while i + 9 < len(b):
        if b[i] != 0xFF:
            i += 1
            continue
        m = b[i + 1]
        if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7 or m == 0xFF:
            i += 1 if m == 0xFF else 2
            continue
        llarg = int.from_bytes(b[i + 2:i + 4], 'big')
        if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
            h, w = int.from_bytes(b[i + 5:i + 7], 'big'), int.from_bytes(b[i + 7:i + 9], 'big')
            return (w, h) if w and h else None
        if m == 0xDA:
            return None
        i += 2 + llarg
    return None


def caratula_quadrada(b):
    """Una portada de CD o de vinil és (gairebé) quadrada. Una imatge molt més alta que ampla o al revés és la
    caràtula d'un casset (J-card), sovint escanejada de costat, o una contraportada: surt girada o tallada a la fitxa
    (27/12/2026, Matthew Good Band «Underdogs»). Si no es pot saber la mida, es dona per bona."""
    m = mida_jpeg(b)
    return not m or 0.85 <= m[0] / m[1] <= 1 / 0.85


def any_valid(a):
    """Un any de disc versemblant (1900 fins a l'any vinent)."""
    try:
        return 1900 <= int(str(a).strip()[:4]) <= time.localtime().tm_year + 1
    except (TypeError, ValueError):
        return False


def any_solt(s):
    """Un «nom» que només és un any, amb parèntesis, claudàtors o signes al voltant («(1989)», «[1994]», «1994»,
    «- 1994 -»): no és el nom de cap grup (21/12/2026, carpeta «(1994)  - In The Trees» de The Watchmen). Torna l'any
    o ''."""
    m = re.fullmatch(r'[\s\(\)\[\]\{\}\-–—_.,;:\'"]*((?:19|20)\d{2})[\s\(\)\[\]\{\}\-–—_.,;:\'"]*', str(s or ''))
    return m.group(1) if m and any_valid(m.group(1)) else ''


def titol_net(t):
    """«Dag With Shawn (2010)» -> («Dag With Shawn», «2010»); «Can I Say (Reissue)» -> («Can I Say», '').
    Treu l'any entre parèntesis o claudàtors del final i les notes d'edició o de format."""
    t, any_ = str(t or '').strip(), ''
    while True:
        m = re.search(r'\s*[\(\[]\s*((?:19|20)\d{2})\s*[\)\]]\s*$', t)
        if m and m.start() > 0:
            any_ = any_ or m.group(1)
            t = t[:m.start()].rstrip(' -–—')
            continue
        m = re.search(r'\s*[\(\[][^\(\)\[\]]*(?:' + SOROLL + r')[^\(\)\[\]]*[\)\]]\s*$', t, re.I)
        if m and m.start() > 0:
            t = t[:m.start()].rstrip(' -–—')
            continue
        return t.strip(), any_


def NT(s):
    """Com N() però «Fifteen» = «15» i «IV» = «4», per comparar títols (sense l'any ni les notes d'edició del final)."""
    s = titol_net(s)[0] or str(s or '')
    s = unicodedata.normalize('NFD', str(s or '')).encode('ascii', 'ignore').decode().lower()
    s = s.replace('&', ' and ')                 # «Hips & Makers» = «Hips And Makers»
    s = re.sub(r'[\(\[][^\)\]]*(remaster|reissue|deluxe|edition|expanded|anniversary|bonus)[^\)\]]*[\)\]]', '', s)
    s = re.sub(r'[\(\[]\s*(19|20)\d{2}\s*[\)\]]\s*$', '', s)       # «Dag With Shawn (2010)»
    s = ' '.join(NUMS.get(w, w) for w in re.findall(r'[a-z0-9]+', s))
    return N(s)


# ------------------------------------------------------------------ identificació robusta (13/11/2026)
# Norma de l'Ignasi: un disc s'ha de reconèixer pel títol, l'any i els noms dels temes encara que la carpeta o els
# arxius estiguin escrits de qualsevol manera (espais, signes, majúscules, accents, claudàtors, «FLAC», «320»...).
# Aquestes funcions només serveixen per COMPARAR i BUSCAR: no canvien res del que es mostra a la fitxa.
_FORMAT = r'flac|mp3|aac|m4a|ogg|wav|ape|alac|lossless|hi-?res|web(?:-?rip)?|cd-?rip|vinyl-?rip|rip|vbr|cbr|v0|v2|' \
          r'\d{2,4}\s*kbps|kbps|24\s*bits?|16\s*bits?|320|256|224|192|160|128'
_FORMAT_FINAL = re.compile(r'(?:[\s\-–—_.]+|^)(?:' + _FORMAT + r')\s*$', re.I)
_ANY_ENTRE = re.compile(r'\s*[\(\[]\s*((?:19|20)\d{2})\s*[\)\]]\s*')
_GRUP_SOROLL = re.compile(r'\s*[\(\[][^\(\)\[\]]*\b(?:' + _FORMAT + r'|' + SOROLL + r')\b[^\(\)\[\]]*[\)\]]\s*', re.I)


_TIPUS_DISC = re.compile(r'\s*[\(\[]\s*(?:full[ -]?album|studio album|album|àlbum|álbum|lp|ep|single|cd)\s*[\)\]]\s*$', re.I)


def nom_net(s, artista=False, the_davant=False):
    """Un nom d'artista o de disc tal com ve d'una carpeta, sense el soroll: guions baixos, anys entre claudàtors o
    parèntesis («[1978]», «(2020)»), etiquetes de format o de bitrate al final o entre claudàtors («FLAC», «320»,
    «[MP3 320kbps]», «(Remastered)») i espais repetits. Per a l'artista, també l'any solt al principi o al final
    («Magpie Salute 2018»); amb the_davant (només per buscar), «Magpie Salute, The» passa a «The Magpie Salute».
    Torna (net, any). Si no en queda res, torna el nom original."""
    orig = str(s or '').strip()
    t, any_ = orig.replace('_', ' '), ''
    m = _ANY_ENTRE.search(t)
    while m:
        any_ = any_ or m.group(1)
        t = (t[:m.start()] + ' ' + t[m.end():]).strip()
        m = _ANY_ENTRE.search(t)
    t = _GRUP_SOROLL.sub(' ', t)
    # «Welcome to the Cruel World (1994) [Album]»: l'etiqueta del tipus de disc entre claudàtors o parèntesis, quan és
    # tot el que hi ha a dins, no és del títol (29/12/2026; «[The White Album]» es queda)
    if not artista:
        t = _TIPUS_DISC.sub(' ', t)
    t = re.sub(r'\s+', ' ', t).strip(' -–—.')
    while True:
        m = _FORMAT_FINAL.search(t)
        if not m or m.start() == 0:
            break
        t = t[:m.start()].strip(' -–—.')
    if artista:
        # notes amb comes entre parèntesis («Grease Helmet (FIN,pre-Ajattara,Amorphis) [glam,hard-rock]»), 14/11/2026
        t = re.sub(r'\s+', ' ', re.sub(r'\s*[\(\[][^\(\)\[\]]*,[^\(\)\[\]]*[\)\]]', ' ', t)).strip(' -–—.') or t
        m = re.match(r'^((?:19|20)\d{2})\s+(?=\D)', t) or re.search(r'\s+((?:19|20)\d{2})$', t)
        if m and len(t) - len(m.group(0)) >= 2:
            any_ = any_ or m.group(1)
            t = (t[:m.start()] + t[m.end():]).strip(' -–—.')
        m = re.match(r'^(.+?),\s*the$', t, re.I) if the_davant else None
        if m:
            t = 'The ' + m.group(1).strip()
    t = re.sub(r'\s+', ' ', t).strip(' -–—.')
    return (t or orig), any_


# països o regions que algunes baixades enganxen al final del nom («Feel The Shake usa», «Crate Diggin USA»,
# «... (Japan)»): no formen part del títol. Només per buscar (14/11/2026), mai per canviar el que es mostra.
_PAIS_FINAL = re.compile(r'(?:\s+[-–—]?\s*|\s*[\(\[]\s*)(?:usa|us|uk|eu|euro|europe|jap|japan|jpn|jp|ger|germany|'
                         r'fra|france|ita|italy|spain|esp|can|canada|aus|australia|import|promo)\s*[\)\]]?\s*$', re.I)


def sense_pais(s):
    """«Feel The Shake usa» -> «Feel The Shake»; «Born In The USA» es queda igual si no hi queden almenys 2 paraules."""
    s = str(s or '').strip()
    m = _PAIS_FINAL.search(s)
    if m and m.start() > 0:
        resta = s[:m.start()].strip(' -–—.,')
        if len(re.findall(r'\w+', resta)) >= 2 and not re.search(r'\b(in|the|of)\s*$', resta, re.I):
            return resta
    return s


def sense_any_davant(s):
    """«1993 powertrippin» -> («powertrippin», «1993»): l'any enganxat al principi del títol, sense guió («almighty,
    the - 1993 powertrippin», 08/12/2026). Només per buscar (una variant més, que només s'accepta si els temes
    encaixen): hi ha discos que comencen amb un any de debò («1999», «1984 Revisited»). Si no en queden almenys 3
    lletres, es queda igual."""
    s = str(s or '').strip()
    m = re.match(r'^[\(\[]?((?:19|20)\d{2})[\)\]]?\s+(\S.*)$', s)
    if m and len(re.sub(r'[^A-Za-z]', '', m.group(2))) >= 3:
        return m.group(2).strip(' -–—.'), m.group(1)
    return s, ''


# noms de carpeta «d'escena» (baixades): «Midnight_To_Twelve-King_Of_Spain-2006-CCR» = artista, títol, any i, al final,
# el grup que ho va publicar a internet (no és del disc). Sense espais, amb guionets enganxats de separador i guions
# baixos en lloc d'espais. Es llegien com «Artista - Any - Títol» amb l'artista «Midnight_To_Twelve-King_Of_Spain» i el
# títol «CCR» (27/12/2026). Norma general: qualsevol nom amb aquesta forma, no només aquest disc.
_ESCENA_ETIQ = re.compile(r'^(?:\d?x?cd\d?|\d?lp|ep|web|flac|mp3|vinyl|vls|remastered|reissue|deluxe|limited(?:_edition)?|'
                          r'promo|bootleg|retail|advance|bonus(?:_tracks?)?|ltd|ost|single|[\(\[].*[\)\]])$', re.I)


def nom_escena(nom):
    """«Midnight_To_Twelve-King_Of_Spain-2006-CCR» -> («Midnight To Twelve», «2006», «King Of Spain»); si el nom no té
    aquesta forma, None. Condicions: cap espai, un camp que és l'any (19xx/20xx), almenys l'artista i el títol davant
    i, darrere, com a molt el grup (sense guions baixos: «AC-DC-1980-Back_In_Black» no ho és). Les etiquetes de
    format o d'edició («WEB», «2CD», «FLAC», «(CATNO)») no són del títol."""
    s = str(nom or '').strip()
    if not s or re.search(r'\s', s) or '-' not in s:
        return None
    camps = [c for c in s.split('-') if c]
    anys = [i for i, c in enumerate(camps) if re.fullmatch(r'(?:19|20)\d{2}', c) and any_valid(c)]
    if not anys:
        return None
    i = anys[-1]
    darrere = camps[i + 1:]
    if i < 2 or len(darrere) > 1 or any('_' in c or len(c) > 12 for c in darrere):
        return None
    cos = [c for c in camps[1:i] if not _ESCENA_ETIQ.match(c)]
    art = camps[0].replace('_', ' ').strip()
    tit = ' - '.join(c.replace('_', ' ').strip() for c in cos).strip()
    if not art or not tit or not re.search(r'[A-Za-z]', art + tit):
        return None
    return art, camps[i], tit


def sense_parentesi(s):
    """«You, We See You Crawling (Live, 1990)» -> («You, We See You Crawling», «1990»): treu el que va entre
    parèntesis o claudàtors al final (i en torna l'any, si n'hi ha). Només per buscar."""
    s, any_ = str(s or '').strip(), ''
    while True:
        m = re.search(r'\s*[\(\[]([^\(\)\[\]]*)[\)\]]\s*$', s)
        if not m or m.start() == 0:
            return s, any_
        a = re.search(r'\b((?:19|20)\d{2})\b', m.group(1))
        any_ = any_ or (a.group(1) if a else '')
        s = s[:m.start()].strip(' -–—.,')


_NUM_INICI = re.compile(r'^[\(\[]?\d{1,3}(?:[-.]\d{1,3})?[\)\]]?(?:\s*[-–—.]\s*|\s+)(?=\S)')
_PREFIXOS = (('claudators', re.compile(r'^\[([^\]]+)\]\s*(\S.*)$')),
             ('guio', re.compile(r'^(.+?)\s+[-–—]\s+(\S.*)$')),
             # el guionet enganxat («Dozer-Rising») només fa de separador si després no n'hi ha cap amb espais: a
             # «Lo-Pro - Battle Song» el guionet és del nom del grup (07/12/2026)
             ('guio_junt', re.compile(r'^([^-–—]+?)(?:\s+[-–—]\s*|\s*[-–—]\s+|[-–—](?!.*\s[-–—]\s))(\S.*)$')))


def sep_guions_baixos(nom):
    """Noms d'arxiu amb guions baixos com a separadors («Sponge_Recuerda Tu Muerte_01_Beef Relief», 05/12/2026):
    es llegeixen com «Sponge - Recuerda Tu Muerte - 01 - Beef Relief». Només si no porten guions de separació i un
    dels camps és el número de pista («01», «7», «012»; no «182» de Blink_182) amb alguna cosa després; la resta del nom es queda igual (els noms
    amb guions baixos entre paraules sense número, «the_magpie_salute-sooner_or_later», no es toquen)."""
    s = str(nom or '')
    if '_' not in s or re.search(r'\s[-–—]\s', s):
        return s
    parts = s.split('_')
    i = next((k for k, x in enumerate(parts) if re.fullmatch(r'\s*(?:\d{1,2}|0\d{2})\s*', x)), None)
    if i is None or i == len(parts) - 1:
        return s
    cap = [x.strip() for x in parts[:i + 1]]
    cua = re.sub(r'\s+', ' ', ' '.join(x.strip() for x in parts[i + 1:])).strip()
    if not cua or any(not x for x in cap):
        return s
    return ' - '.join(cap + [cua])


def temes_nets(temes, titol=''):
    """Els títols dels temes trets dels noms dels arxius, nets per buscar-los i comparar-los: sense el número de pista
    que no s'havia pogut separar («(01) ...», «01-01 ...», «1-07 - ...»), sense guions baixos i sense el nom del grup
    o del disc que porten davant tots els arxius («Dozer - Rising», «[California Breed] The Way»,
    «the_magpie_salute-sooner_or_later»). Només es treu el que es repeteix a la majoria de temes (60 %), perquè un
    tema que comença amb un número («99 Problems») o amb un guió es quedi igual.
    Torna (temes, artista): l'artista és el nom repetit davant dels temes, si n'hi ha i no és el títol del disc."""
    ts = [re.sub(r'\s+', ' ', sep_guions_baixos(t).replace('_', ' ')).strip() for t in temes or []]
    ts = [t for t in ts if t]
    n = len(ts)
    if n == 0:
        return [], ''
    minim = max(2, int(0.6 * n + 0.999)) if n > 1 else 2
    if sum(1 for t in ts if _NUM_INICI.match(t)) >= minim:
        ts = [_NUM_INICI.sub('', t, count=1) if _NUM_INICI.match(t) else t for t in ts]
    elif n == 1 and re.match(r'^[\(\[]?\d{1,3}(?:[-.]\d{1,3})?[\)\]]?\s+[-–—]\s+\S', ts[0]):
        ts = [_NUM_INICI.sub('', ts[0], count=1)]       # un sol arxiu: «07 - Night Of The Thumpasorus Peoples»
    artista = ''
    for _ in range(2):          # «[Grup] Disc - Tema»: pot haver-hi dos prefixos seguits
        millor = None
        for tipus, rx in _PREFIXOS:
            comptes = {}
            for t in ts:
                m = rx.match(t)
                if m and N(m.group(1)):
                    comptes.setdefault(N(m.group(1)), [m.group(1).strip(), 0])[1] += 1
            for k, (nom, c) in comptes.items():
                if c >= minim and (millor is None or c > millor[2]):
                    millor = (rx, k, c, nom)
        if not millor:
            break
        rx, k, _, nom = millor
        ts = [rx.match(t).group(2).strip() if rx.match(t) and N(rx.match(t).group(1)) == k else t for t in ts]
        if not artista and k != N(titol) and not re.match(r'^\d+$', k):
            artista = nom
    ts = treu_cua_repetida(ts, minim)            # «how Bad-ccr» (baixades d'escena, 27/12/2026)
    ts = treu_format_final(ts, minim)            # «Trouble's Coming FLAC 24bit» (27/12/2026)
    # el número de pista que quedava darrere del grup i el disc («Sponge - Recuerda Tu Muerte - 01 - Beef Relief»)
    if sum(1 for t in ts if _NUM_INICI.match(t)) >= minim:
        ts = [_NUM_INICI.sub('', t, count=1) if _NUM_INICI.match(t) else t for t in ts]
    return ts, artista


# el grup que va publicar una baixada «d'escena» enganxat al final de cada tema («midnight_to_twelve-how_bad-ccr»):
# un guionet i una sola paraula curta, la mateixa a la majoria de temes. No és del títol (27/12/2026).
_CUA_GRUP = re.compile(r'\s*-\s*([A-Za-z0-9]{2,8})$')
_CUA_ENGANXADA = re.compile(r'(?<=[A-Za-z0-9\'’)])-([A-Za-z]{3,8})$')


# format i bitrate junts al final («MP3-320», «FLAC 24bit», «MP3 320kbps»): no és mai part d'un títol, i es treu
# encara que sigui un sol tema (el senzill «Honeybrains MP3-320», 27/12/2026)
_FORMAT_DOBLE = re.compile(r'[\s\-–—_.]+(?:flac|mp3|aac|m4a|alac|ogg)[\s\-_]*(?:\d{2,3}\s*(?:kbps|k)?|\d{2}\s*bits?)\s*$',
                           re.I)


def treu_format_final(ts, minim):
    """«Trouble's Coming FLAC 24bit», «Dead Company MP3-320»: l'etiqueta de format o de bitrate enganxada al final de
    cada tema (27/12/2026, Royal Blood). Només si la majoria (minim) la porten, o si és format i bitrate junts."""
    ts = [_FORMAT_DOBLE.sub('', t).rstrip(' -–—.') if t and (m := _FORMAT_DOBLE.search(t)) and m.start() > 0 else t
          for t in ts]
    if sum(1 for t in ts if (m := _FORMAT_FINAL.search(t or '')) and m.start() > 0) < minim:
        return ts
    out = []
    for t in ts:
        while t and (m := _FORMAT_FINAL.search(t)) and m.start() > 0:
            t = t[:m.start()].rstrip(' -–—.')
        out.append(t)
    return out


def treu_cua_repetida(ts, minim):
    """Treu «-ccr» del final dels temes si la majoria (minim) acaben amb la mateixa paraula enganxada amb guionet."""
    # 29/12/2026 (Demolition 23: «Nothin's Alright-Final», «Hammersmith Palais-Final»…): la mateixa paraula enganxada
    # amb guionet, sense espais, al final de TOTS els temes (4 o més) tampoc és del títol, encara que porti majúscula
    plens = [t for t in ts if t]
    cues = {m.group(1).lower() for t in plens if (m := _CUA_ENGANXADA.search(t))}
    if len(plens) >= 4 and len(cues) == 1 and all(_CUA_ENGANXADA.search(t) for t in plens):
        return [_CUA_ENGANXADA.sub('', t) if t else t for t in ts]
    comptes = {}
    for t in ts:
        m = _CUA_GRUP.search(t or '')
        # els grups d'escena van en minúscules o majúscules («-ccr», «-FTD»); «Spider-Man», «Ant-Man» són del títol
        if m and m.start() > 0 and (m.group(1).islower() or m.group(1).isupper()):
            comptes[m.group(1).lower()] = comptes.get(m.group(1).lower(), 0) + 1
    if not comptes:
        return ts
    cua, c = max(comptes.items(), key=lambda kv: kv[1])
    if c < minim:
        return ts
    return [t[:m.start()].rstrip(' -') if (m := _CUA_GRUP.search(t or '')) and m.start() > 0
            and m.group(1).lower() == cua else t for t in ts]


_HASH_FINAL = re.compile(r'[\s\-_]+[\(\[]?(?=[0-9a-f]*\d)[0-9a-f]{8}[\)\]]?$', re.I)


def art_carpeta(nom):
    """Norma de l'Ignasi (14/11/2026): a la CARPETA, els grups que comencen amb «The» van amb «, The» al final
    («The Fumes» -> «Fumes, The - 2006 - Guns Of Gold»)."""
    nom = str(nom or '').strip()
    m = re.match(r'^the\s+(.+)$', nom, re.I)
    if m and N(m.group(1)) and not re.search(r',\s*the$', nom, re.I):
        return f'{m.group(1).strip()}, The'
    return nom


def art_arxius(nom):
    """... i als ARXIUS de dins, amb «The» davant («Fumes, The» -> «The Fumes - Guns Of Gold - 01 - ...»)."""
    nom = str(nom or '').strip()
    m = re.match(r'^(.+?),\s*the$', nom, re.I)
    return f'The {m.group(1).strip()}' if m else nom


def neteja_titols_temes(temes, artista='', titol='', numeros=True):
    """Els títols dels temes tal com s'han de veure a la fitxa i als noms dels arxius, sense el soroll que porten els
    arxius baixats (norma del 13/11/2026, disc de Dozer): el nom del grup o del disc davant de cada tema («Dozer -
    Rising», «[California Breed] The Way», «the_magpie_salute-sooner_or_later»), el número de pista sense separar
    («(01) …», «01 …»), guions baixos i un codi de descàrrega al final («…-490a0c8c»). Cada neteja només es fa si es
    repeteix a la majoria de temes (60 %, i com a mínim 2), i el prefix només es treu si és l'artista o el títol del
    disc: un recopilatori amb un artista diferent a cada tema («Brad Vs. Satchel») i el tema que es diu com el grup
    («Bad Company» de Bad Company) es queden igual. Torna la llista amb el mateix ordre i llargada."""
    orig = [str(t or '') for t in temes or []]
    ts = [sep_guions_baixos(t) if t.strip() else t for t in orig]
    plens = [i for i, t in enumerate(ts) if t.strip()]
    n = len(plens)
    if n < 2:
        return treu_format_final(ts, 2)          # un senzill: només «Honeybrains MP3-320» (format i bitrate junts)
    minim = max(2, int(0.6 * n + 0.999))
    out = list(ts)
    baixos = sum(1 for i in plens if '_' in ts[i] and ' ' not in ts[i].strip()) >= minim
    if baixos:
        out = [re.sub(r'\s+', ' ', t.replace('_', ' ')).strip() if t.strip() else t for t in out]
    # (als noms dels arxius no: si després del número de pista en queda un altre, és del títol, «1 Ghosts I» de NIN)
    if numeros and sum(1 for i in plens if _NUM_INICI.match(out[i].strip())) >= minim:
        out = [_NUM_INICI.sub('', t.strip(), count=1) if t.strip() and _NUM_INICI.match(t.strip()) else t for t in out]
    valids = {N(artista), N(nom_net(artista, artista=True, the_davant=True)[0]), N(titol), N(nom_net(titol)[0])} - {''}
    prefix_tret = False
    for _ in range(2):          # «[Grup] Disc - Tema»: pot haver-hi dos prefixos seguits
        fet = False
        for _tipus, rx in _PREFIXOS:
            # també «Marc Broussard; Bobby Schneck Jr; …; Terry Scott - Hallelujah…»: el grup i els músics
            # separats per «;» davant del tema (08/12/2026)
            casa = [i for i in plens if (lambda m: m and (N(m.group(1)) in valids or (
                ';' in m.group(1) and N(m.group(1).split(';')[0]) in valids)))(rx.match(out[i].strip()))]
            if len(casa) >= minim:
                for i in casa:
                    out[i] = rx.match(out[i].strip()).group(2).strip()
                fet = prefix_tret = True
                break
        if not fet:
            break
    if numeros and sum(1 for i in plens if _NUM_INICI.match(out[i].strip())) >= minim:
        out = [_NUM_INICI.sub('', t.strip(), count=1) if t.strip() and _NUM_INICI.match(t.strip()) else t for t in out]
    if sum(1 for i in plens if _HASH_FINAL.search(out[i])) >= minim:
        out = [_HASH_FINAL.sub('', t) if t.strip() else t for t in out]
    abans_cua = list(out)
    out = treu_cua_repetida(out, minim)          # «how Bad-ccr» -> «how Bad» (baixades d'escena, 27/12/2026)
    out = treu_format_final(out, minim)          # «Trouble's Coming FLAC 24bit» -> «Trouble's Coming»
    if out != abans_cua or prefix_tret:
        # el tema anava enganxat darrere del grup («Midnight To Twelve-how Bad»): la primera lletra, en majúscula
        out = [t[:1].upper() + t[1:] if t.strip() and t[:1].islower() else t for t in out]
    if baixos:
        out = [' '.join(w[:1].upper() + w[1:] for w in t.split(' ')) if t.strip() else t for t in out]
    out = [o if o.strip() else t for o, t in zip(out, ts)]       # mai deixar un tema sense nom
    # els guions baixos només es llegeixen com a guions si això ha servit per netejar el tema: si no, es queda el nom
    # tal com era (perquè la relectura dels arxius el pugui arreglar amb el número de pista)
    out = [o_ if o == s_ else o for o, s_, o_ in zip(out, ts, orig)]
    return out


def TT(s):
    """Clau d'un tema per comparar: com NT() però sense res del que va entre parèntesis o claudàtors
    («Killing Time (Original Demo Version)» = «Killing Time», «Last Bandit (Live Electric)» = «Last Bandit»)."""
    sense = re.sub(r'[\(\[][^\(\)\[\]]*[\)\]]', ' ', str(s or ''))
    # la data o la durada que algunes edicions posen al costat del tema («Music Critics - 1/24/81», «Dead Solger 11/15/82»,
    # «Gone 4:31»): no és del títol (14/11/2026, The Fartz)
    sense = re.sub(r'(?:\s*[-–—]?\s*(?:\d{1,2}[/.]\d{1,2}[/.]\d{2,4}|\d{1,2}:\d{2}))+\s*$', '', sense)
    return NT(sense) or NT(s)


def TF(s):
    """Clau d'un tema sense el que va entre parèntesis AL FINAL («(It's Not War) Just The End Of Love (Original Demo)»
    = «It's Not War Just The End Of Love»): el parèntesi del principi sí que és del títol (21/11/2026)."""
    sense = re.sub(r'(?:\s*[\(\[][^\(\)\[\]]*[\)\]])+\s*$', '', str(s or ''))
    return NT(sense) or NT(s)


_GUIO_SOL = re.compile(r'^(.+?)\s+[-–—]\s+(.+)$')


def parts_guio(s):
    """«Hole In The Sky - Black Sabbath» -> («Hole In The Sky», «Black Sabbath»): un tema amb un sol guió amb espais.
    En un disc de versions el grup original va darrere («Would - Alice In Chains»); en un recopilatori, davant."""
    s = str(s or '')
    if len(re.findall(r'\s[-–—]\s', s)) != 1:
        return None
    m = _GUIO_SOL.match(s.strip())
    return (m.group(1).strip(), m.group(2).strip()) if m else None


def tema_igual(a, b):
    """Dos títols de tema són el mateix tema: iguals o molt semblants (85 %), també sense el que va entre parèntesis.
    També si un dels dos porta un altre nom enganxat amb un guió («Hole In The Sky - Black Sabbath» = «Hole In The
    Sky»: el grup original d'una versió, Cardboard Vampyres 27/12/2026) i l'altra part és exactament el tema."""
    na, nb = NT(a), NT(b)
    if not na or not nb:
        return False
    if na == nb or SequenceMatcher(None, na, nb).ratio() >= 0.85:
        return True
    ta, tb = TT(a), TT(b)
    if len(ta) >= 3 and len(tb) >= 3 and (ta == tb or SequenceMatcher(None, ta, tb).ratio() >= 0.9):
        return True
    for x, y in ((a, b), (b, a)):
        p = parts_guio(x)
        if p and not parts_guio(y) and len(TT(y)) >= 4 and TT(y) in (TT(p[0]), TT(p[1])):
            return True
    return False


def temes_coincidents(meus, seus):
    """Quants temes de `meus` són a `seus` (títols tal com vénen, sense normalitzar)."""
    seus = [u for u in seus or [] if NT(u)]
    return sum(1 for t in meus or [] if NT(t) and any(tema_igual(t, u) for u in seus))


def aparella_temes(meus, seus):
    """Norma de l'Ignasi (21/11/2026, «Postcards From A Young Man»): cada tema de la fitxa es compara amb UN sol tema
    del disc de Discogs, i cada tema de Discogs només pot ser d'un tema de la fitxa. Abans, en un disc doble amb els
    mateixos temes a cada CD (disc + maquetes), els 24 temes de la fitxa «encaixaven» amb els 12 d'un CD senzill.
    Torna {índex a `meus`: índex a `seus`}. Primer els del mateix títol (també sense el que va entre parèntesis), el de
    la posició més pròxima abans; després els molt semblants (`tema_igual`), el més semblant abans."""
    meus, seus = list(meus or []), list(seus or [])
    nm, ns = [NT(t) for t in meus], [NT(u) for u in seus]
    tm, ts = [TT(t) for t in meus], [TT(u) for u in seus]
    fm, fs = [TF(t) for t in meus], [TF(u) for u in seus]
    parells = []
    for i, t in enumerate(meus):
        if not nm[i]:
            continue
        for j, u in enumerate(seus):
            if not ns[j]:
                continue
            if nm[i] == ns[j]:
                # exactament el mateix títol, abans que el mateix sense parèntesis: «Roi» és «Roi», no «Roi (Reprise)»
                # (29/12/2026, Last Splash: la fitxa havia quedat amb dos «Roi (Reprise)»)
                parells.append((-1, abs(i - j), 0, i, j))
            elif fm[i] == fs[j] or (len(tm[i]) >= 3 and tm[i] == ts[j]):
                parells.append((0, abs(i - j), 0, i, j))      # el mateix títol: mana la posició
            elif tema_igual(t, u):
                parells.append((1, -SequenceMatcher(None, tm[i], ts[j]).ratio(), abs(i - j), i, j))
    out, presos = {}, set()
    for *_, i, j in sorted(parells):
        if i not in out and j not in presos:
            out[i] = j
            presos.add(j)
    return out


def temes_aparellats(meus, seus):
    """Quants temes de `meus` tenen parella a `seus`, un a un (`aparella_temes`)."""
    return len(aparella_temes(meus, seus))


# Camps que la pàgina (PC i mòbil) escriu sencers en desar una fitxa: tots els altres són del programa (marques
# internes com «ident_temes», «dg_ok», «art_id3», «fmt_m», «edicions», «versio», «falten»...). Abans, desar una
# fitxa des de la pàgina (per exemple, posar-hi la nota) les esborrava, i una carpeta identificada amb el NAS
# desconnectat ja no es reanomenava mai (8 discos del 17/11/2026). Norma fixa del 22/11/2026: es conserven sempre.
CAMPS_PAGINA = {'id', 'artista', 'titol', 'any', 'barcode', 'catno', 'segell', 'edicio', 'classificacio', 'clasamg',
                'genere', 'estil', 'qualitat', 'bitrate', 'usuari', 'data', 'notes', 'suport', 'temes', 'interprets',
                'caratula', 'cv', 'estat', 'updatedAt', 'reintenta', 'proc', 'no_trobat', 'fonts', 'auto', 'carpeta',
                'discogs_release', 'discogs_master', 'completat', 'caratules', 'megasearch', 'revisar', 'am_mira', 'am_vist', 'am', 'any_meu'}


def conserva_interns(vell, nou):
    """La fitxa que envia la pàgina (`nou`) substitueix la que hi havia (`vell`), però els camps interns del
    programa que la pàgina no coneix es conserven. Torna `nou`."""
    for k, v in (vell or {}).items():
        if k not in CAMPS_PAGINA and k not in nou:
            nou[k] = v
    return nou


def fusiona_desada(fresc, rec, base):
    """Desada de la pàgina del PC (revisió 29/12/2026): la pàgina pot tenir una còpia de fa hores i, mentrestant,
    la tasca diària pot haver completat el disc. `base` és la fitxa tal com la pàgina la va carregar: només els
    camps que l'usuari ha canviat respecte de `base` passen a la fitxa fresca; la resta es queda com és ara.
    Sense `base` (pàgina antiga), es comporta com abans. Torna la fitxa nova."""
    if not isinstance(base, dict):
        return conserva_interns(fresc, rec)
    def forma(k, v):
        # la pàgina torna a escriure els camps amb la seva forma (temes de 6 o 7 columnes, l'any com a text, el
        # suport en ordre fix): es comparen amb la mateixa forma, perquè no semblin canvis de l'usuari (29/12/2026)
        if k == 'temes' and isinstance(v, list):
            return [[str(x[i]) if i < 4 else int(bool(x[i])) for i in range(7)]
                    for x in ([(list(t) + ['', '', '', '', 0, 0, 0])[:4] + [(list(t) + [0] * 7)[i] if len(t) > i else 0 for i in (4, 5, 6)]
                               for t in v if isinstance(t, (list, tuple))])]
        if k == 'suport':
            return sorted(x.strip().lower() for x in str(v or '').split(',') if x.strip())
        if v is None or isinstance(v, (str, int, float)) and not isinstance(v, bool):
            return str(v if v is not None else '').strip()
        return v
    igual = lambda a, b, k=None: json.dumps(forma(k, a), sort_keys=True, ensure_ascii=False) == json.dumps(forma(k, b), sort_keys=True, ensure_ascii=False)
    nou = dict(fresc)
    for k in (set(rec) | set(base)) & CAMPS_PAGINA:
        if k == 'id' or igual(rec.get(k), base.get(k), k):
            continue                      # no l'ha tocat: es queda el valor fresc
        if k in rec and rec[k] is not None:
            nou[k] = rec[k]
        else:
            nou.pop(k, None)
    return nou


def marca_reanomena(abans, d):
    """L'Ignasi ha canviat a mà el títol o l'artista: la carpeta del NAS i els arxius de dins s'han de dir igual."""
    if abans and d.get('carpeta') and (str(abans.get('titol') or '').strip() != str(d.get('titol') or '').strip()
                                       or str(abans.get('artista') or '') != str(d.get('artista') or '')):
        d['reanomena_nas'] = True
        return True
    return False


def marca_reanomena_artista(discs, id_art):
    """S'ha corregit el nom d'un artista: totes les seves carpetes del NAS es reanomenen. Torna quantes."""
    n = 0
    for d in discs:
        if str(d.get('artista')) == str(id_art) and d.get('carpeta'):
            d['reanomena_nas'] = True
            n += 1
    return n


def aplica_descarregar(llista, c):
    """Bandes per descarregar (dades/descarregar.json): afegeix, canvia o esborra una nota.
    c = {id, nom, nota, estat ('pendent'/'baixat'), esborra, quan}. Mateixa regla que aplicaDesc() de la pàgina."""
    ara = c.get('quan') or time.strftime('%Y-%m-%dT%H:%M:%S')
    i = next((n for n, x in enumerate(llista) if x.get('id') == c.get('id')), None)
    if c.get('esborra'):
        if i is not None:
            llista.pop(i)
        return llista
    if not c.get('id'):
        return llista
    if i is None:
        if not str(c.get('nom') or '').strip():
            return llista
        llista.append({'id': c['id'], 'creat': ara})
        i = len(llista) - 1
    x = llista[i]
    for k in ('nom', 'nota', 'estat'):
        if c.get(k) is not None:
            x[k] = str(c[k]).strip() if k == 'nom' else c[k]
    x.setdefault('estat', 'pendent')
    x['act'] = ara
    return llista


def aplica_canvis_mobil():
    """Incorpora al catàleg els canvis fets des del mòbil (dades\\mobil\\*.json) i després els esborra."""
    carpeta = os.path.join(DADES, 'mobil')
    if not os.path.isdir(carpeta):
        return 0
    fitxers = sorted(f for f in os.listdir(carpeta) if f.endswith('.json'))
    if not fitxers:
        return 0
    with BLOC:
        discs = llegeix('discs.json', [])
        arts = llegeix('artistes.json', {})
        ig = llegeix('ignorats.json', {'artistes': [], 'discos': []})
        desc = None
        fets = []
        for f in fitxers:
            try:
                with open(os.path.join(carpeta, f), encoding='utf-8') as fh:
                    c = json.load(fh)
            except Exception:
                continue          # encara s'està sincronitzant: ja ho farem la propera vegada
            t = c.get('tipus')
            if t == 'artista':
                if str(c['id']) in arts and arts[str(c['id'])] != c['nom']:
                    marca_reanomena_artista(discs, c['id'])
                arts[c['id']] = c['nom']
            elif t == 'esborra':
                for d in discs:
                    if str(d.get('id')) == str(c['id']) and d.get('carpeta'):
                        L = ig.setdefault('carpetes', [])      # que el NAS no la torni a afegir
                        if d['carpeta'] not in L:
                            L.append(d['carpeta'])
                discs = [d for d in discs if str(d.get('id')) != str(c['id'])]
            elif t == 'descarregar':
                if desc is None:
                    desc = llegeix('descarregar.json', [])
                aplica_descarregar(desc, c)
            elif t == 'ignora':
                L = ig.setdefault(c.get('llista', 'artistes'), [])
                if c.get('clau') and c['clau'] not in L:
                    L.append(c['clau'])
            elif t == 'disc':
                d = next((x for x in discs if str(x.get('id')) == str(c['id'])), None)
                if d is None:
                    d = {'id': c['id']}
                    discs.append(d)
                abans = dict(d)
                for k, v in (c.get('patch') or {}).items():
                    if v is None:
                        # El mòbil posa a null tot el que no és al formulari: els camps interns del programa
                        # (versio, falten, ident_temes...) no s'han d'esborrar mai (revisió 29/12/2026).
                        if k in CAMPS_PAGINA:
                            d.pop(k, None)
                    else:
                        d[k] = v
                if {'titol', 'artista'} & set(c.get('patch') or {}):
                    marca_reanomena(abans, d)
            fets.append(f)
        if fets:
            desa('artistes.json', arts)
            desa('ignorats.json', ig)
            desa('discs.json', discs)
            if desc is not None:
                desa('descarregar.json', desc)
            for f in fets:
                try:
                    os.remove(os.path.join(carpeta, f))
                except OSError:
                    pass
            log(f'Incorporats {len(fets)} canvis fets des del mòbil')
        return len(fets)


def suports(d):
    return [x for x in re.split(r'[\s,;/+]+', str(d.get('suport') or '').lower()) if x]


def afegeix_suport(d, nou):
    L = suports(d)
    if nou not in L:
        L.append(nou)
        d['suport'] = ', '.join(L)
        return True
    return False


# ---------------------------------------------------------------------------------------------------------------------
# Norma de l'Ignasi (14/11/2026): cada estil (i cada gènere) surt un sol cop, encara que s'hagi escrit de maneres
# diferents. Regla general, sense llistes per estil:
#  - no compten majúscules, accents, espais, guions, barres ni «&»/«and»/«n'» («Pop Rock» = «Pop-Rock» = «Pop/Rock»
#    = «PopRock»; «Rock & Roll» = «Rock n' Roll»); un «7» entre lletres és la barra mal picada («Pop7Rock»);
#  - les faltes es corregeixen paraula per paraula contra el vocabulari de les etiquetes de Last.fm desades a
#    lastfm.json (milers d'artistes): una paraula que no hi surt passa a la paraula que hi surt i que només té una
#    lletra de diferència (dues, si és llarga), si és clarament la més usada («Rcok», «Southen», «Alternarive»,
#    «Experiemntal», «Contemporany»); i un estil sencer que no surt a les fonts s'ajunta amb un de la discoteca que hi
#    sigui a una lletra («Blue Rock» → «Blues Rock»), però mai dos estils que existeixen tots dos («Punk Rock» /
#    «Funk Rock»);
#  - unes poques paraules en castellà o català passen a l'anglès de les fonts (ESTIL_TRAD);
#  - el nom que es queda és el més usat a les fonts (Last.fm: «Blues Rock» i no «Blues-Rock») i, si les fonts no en
#    diuen res, el més usat a la discoteca (que ve d'AllMusic, Discogs o MusicBrainz).
ESTIL_TRAD = {'alternativa': 'alternative', 'gotico': 'gothic', 'goticos': 'gothic', 'sureno': 'southern',
              'directo': 'live', 'psicodelia': 'psychedelia', 'psicodelico': 'psychedelic', 'psicodelica': 'psychedelic',
              'electronico': 'electronic', 'electronica': 'electronica', 'experimentale': 'experimental'}
# un estil sencer que és el mateix que un altre amb una altra paraula
# (els cinc darrers, aprovats per l'Ignasi el 14/11/2026, amb el nom que fan servir les fonts)
ESTIL_SIN = {'psychedelia': 'psychedelic', 'trash': 'thrash', 'southern': 'southern rock',
             'songsinger': 'singer-songwriter', 'songwriter': 'singer-songwriter', 'classicalrock': 'classic rock',
             'stoner': 'stoner rock'}
_PSICO = re.compile(r'^ps[iy]ch?[oe]deli(c|ch|co|ca)$')        # Psicodelic, Psicodelich, Psycodelich…
_PSICO_A = re.compile(r'^ps[iy]ch?[oe]delia$')                 # Psychodelia, Psycodelia


def _sense_accents(s):
    return unicodedata.normalize('NFD', str(s or '')).encode('ascii', 'ignore').decode()


def _dist(a, b, maxim=2):
    """Distància d'edició amb transposicions (Damerau). Para quan passa del màxim."""
    if abs(len(a) - len(b)) > maxim:
        return maxim + 1
    prev2, prev = None, list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            c = 0 if a[i - 1] == b[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + c)
            if prev2 is not None and i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        if min(cur) > maxim:
            return maxim + 1
        prev2, prev = prev, cur
    return prev[-1]


def _peces_estil(s):
    """Divideix un estil en paraules i separadors, mantenint com estava escrit."""
    s = str(s or '').strip()
    linies = [x.strip() for x in s.splitlines() if x.strip()]
    s = linies[0] if linies and all(N(x) == N(linies[0]) for x in linies) else ' '.join(linies)  # «X\nX» → «X»
    s = re.sub(r'(?<=[A-Za-z])7(?=[A-Za-z])', '/', s)                                            # «Pop7Rock»
    s = re.sub(r'(?<=[a-z])(?=[A-Z][a-z])', ' ', s)                                              # «PopRock»
    return [p for p in re.split(r"([A-Za-z0-9À-ÿ']+)", s) if p != '']


class Estils:
    """Vocabulari de les fonts (etiquetes de Last.fm desades) per corregir i triar el nom dels estils."""

    def __init__(self, lastfm=None, meus=None):
        # meus: {paraula: nombre de discos de la discoteca que la fan servir}. Una paraula que l'Ignasi fa servir en
        # molts discos («Trad», d'«American Trad Rock», d'AllMusic) no és cap falta encara que Last.fm no la tingui.
        self.meus = meus or {}
        self.tag = {}       # etiqueta exacta (minúscules) → nombre d'artistes
        self.par = {}       # paraula → nombre d'artistes
        for v in (lastfm or {}).values():
            if not isinstance(v, dict):
                continue
            for t in v.get('t') or []:
                if not t or not isinstance(t[0], str):
                    continue
                e = _sense_accents(t[0]).lower().strip()
                self.tag[e] = self.tag.get(e, 0) + 1
                for w in re.findall(r"[a-z0-9]+", e):
                    self.par[w] = self.par.get(w, 0) + 1
        self.claus_tag = {}
        for e, n in self.tag.items():
            k = self.clau_simple(e)
            if n > self.claus_tag.get(k, 0):
                self.claus_tag[k] = n
        self._cache = {}

    @staticmethod
    def clau_simple(s):
        s = _sense_accents(s).lower().replace('&', ' and ').replace('+', ' and ')
        s = re.sub(r"\bn'|'n'|\bn\b", ' and ', s)
        return re.sub(r'[^a-z0-9]', '', s)

    def paraula(self, w):
        """Corregeix una paraula (minúscules, sense accents)."""
        if w in self._cache:
            return self._cache[w]
        r = w
        if w.isdigit() or w in ('n', 'and'):
            pass
        elif _PSICO.match(w) and w != 'psychedelic':
            r = 'psychedelic'
        elif _PSICO_A.match(w) and w != 'psychedelia':
            r = 'psychedelia'
        elif w in ESTIL_TRAD:
            r = ESTIL_TRAD[w]
        elif self.par.get(w, 0) < 3 and len(w) >= 3 and self.par:
            maxim = 2 if len(w) >= 9 else 1
            cands = sorted(((n, x) for x, n in self.par.items() if n >= 20 and abs(len(x) - len(w)) <= maxim
                            and len(x) >= 3 and _dist(w, x, maxim) <= maxim), reverse=True)
            for t in ESTIL_TRAD:                       # «Aternativa» → «alternativa» → «alternative»
                if _dist(w, t, 1) <= 1 and len(w) >= 6:
                    cands.insert(0, (10 ** 9, ESTIL_TRAD[t]))
            if cands and (len(cands) == 1 or cands[0][0] >= 3 * cands[1][0]):
                n_meu = self.meus.get(w, 0)
                if n_meu < 5 or self.meus.get(cands[0][1], 0) >= 20 * n_meu:
                    r = cands[0][1]
        self._cache[w] = r
        return r

    def corregeix(self, s):
        """Torna l'estil amb les paraules corregides, mantenint els separadors i les majúscules d'origen."""
        out = []
        for p in _peces_estil(s):
            if re.fullmatch(r"[A-Za-z0-9À-ÿ']+", p) and not p.startswith("'") and p.lower() not in ("n'",):
                w = _sense_accents(p).lower().strip("'")
                c = self.paraula(w)
                if c == w and _sense_accents(p) != p:
                    out.append(_sense_accents(p))
                elif c == w:
                    out.append(p)
                else:
                    out.append(c.upper() if p.isupper() and len(p) > 1 else c.capitalize() if p[:1].isupper() else c)
            else:
                out.append(p)
        r = re.sub(r'\s+', ' ', ''.join(out)).strip()
        r = re.sub(r'\s*/\s*', '/', r)
        r = re.sub(r'\s*-\s*', '-', r)
        k = self.clau_simple(r)
        if k in ESTIL_SIN:
            r = ESTIL_SIN[k].title()
        return r

    def fonts(self, s):
        """Quantes vegades surt aquest estil, escrit exactament així, a les fonts."""
        return self.tag.get(_sense_accents(s).lower().strip(), 0)


def _titol_estil(s):
    """Majúscula a cada paraula; les sigles («EBM», «R&B») i «n'» es queden com són."""
    def f(m):
        w = m.group(0)
        if w.isupper() and len(w) <= 4 or w.lower() in ("n'", 'n', 'and') and m.start() > 0:
            return w if w.isupper() else w.lower()
        return w[:1].upper() + w[1:].lower() if not (len(w) > 1 and w[1:].isupper() and w[:1].isupper()) else w
    return re.sub(r"[A-Za-z0-9À-ÿ']+", f, s)


def unifica_estils_llista(valors, lastfm=None, comptats=None):
    """Rep tots els estils (o gèneres) de la discoteca i torna {valor original: nom bo}.
    `comptats`: {valor: nombre de discos}. Els grups i el nom bo es decideixen amb la regla de dalt."""
    comptats = comptats or {v: 1 for v in valors}
    if isinstance(lastfm, Estils):
        E = lastfm
    else:
        meus = {}
        for v, n in comptats.items():
            for w in set(re.findall(r'[a-z0-9]+', _sense_accents(v).lower())):
                meus[w] = meus.get(w, 0) + n
        E = Estils(lastfm, meus)
    corr = {v: E.corregeix(v) for v in comptats}
    grups = {}
    for v, c in corr.items():
        grups.setdefault(E.clau_simple(c), []).append(v)
    # un estil sencer que no surt a les fonts s'ajunta amb un altre de la discoteca a una lletra que sí que hi surt,
    # o que és molt més usat («Blue Rock» → «Blues Rock», «op/Rock» → «Pop/Rock»)
    pes = {k: sum(comptats[v] for v in vs) for k, vs in grups.items()}
    for k in sorted(grups, key=lambda k: pes[k]):
        if k not in grups or E.claus_tag.get(k, 0) >= 3 or len(k) < 6:
            continue
        maxim = 1
        cands = [(E.claus_tag.get(k2, 0), pes[k2], k2) for k2 in grups if k2 != k and _dist(k, k2, maxim) <= maxim
                 and (E.claus_tag.get(k2, 0) >= 3 or pes[k2] >= 5 * pes[k])]
        cands.sort(reverse=True)
        if cands and (len(cands) == 1 or cands[0][:2] != cands[1][:2]):
            k2 = cands[0][2]
            grups[k2] += grups.pop(k)
            pes[k2] += pes.pop(k)
    res = {}
    for k, vs in grups.items():
        formes = {}
        for v in vs:
            formes[corr[v]] = formes.get(corr[v], 0) + comptats[v]
        # forma: la que més surt a les fonts; si no, la de més discos (sense comptar majúscules)
        per_min = {}
        for f, n in formes.items():
            per_min.setdefault(f.lower(), []).append((n, f))
        millor = max(per_min, key=lambda m: (E.fonts(m), sum(n for n, _ in per_min[m]), m))
        bo = _titol_estil(max(per_min[millor])[1])
        for v in vs:
            res[v] = bo
    return res


def clau_estil(s, E=None):
    """Clau per comparar estils escrits diferent (sense vocabulari, només forma i paraules en castellà)."""
    E = E or _ESTILS_BUIT
    return E.clau_simple(E.corregeix(s))


_ESTILS_BUIT = Estils({})


# Còpies de conflicte del Synology Drive (04-05/11/2026, canvis de nom amb el NAS desconnectat): el client afegeix al
# nom «_DESKTOP-6JDAFRO_nov.-05-125427-2026_CaseConflict» (o «_Conflict»). Si és l'única còpia del tema, l'arxiu
# és bo i només li sobra aquest tros (28/12/2026: 443 arxius; Stereophonics «We Share The Same Sun»).
_CONFLICTE_COLA = re.compile(r'_[A-Za-z0-9][\w.-]*?_[^_]*?_(?:Case)?Conflict\w*$|\s*\((?:Case)?Conflict[^)]*\)$', re.I)


def sense_conflicte(nom):
    """El nom d'un arxiu sense la cua de còpia de conflicte del Synology Drive."""
    # només si porta la cua: un nom acabat en «_» («What Now_», el «?» que Windows no deixa posar) no és cap còpia
    # de conflicte (29/12/2026: aquests arxius sortien per sempre com a «sense format»)
    net = _CONFLICTE_COLA.sub('', nom or '')
    return net.rstrip(' _-') if net != (nom or '') else net
