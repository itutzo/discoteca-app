# -*- coding: utf-8 -*-
"""Prova tancada de l'escriptura de les dades (07/12/2026: discs.json espatllat amb «Extra data» perquè la pàgina i
completar.py van desar alhora). Carpeta temporal; no toca les dades de veritat.
Ús: python prova_desa.py <carpeta del codi>   (totes les línies han de dir OK)"""
import sys, os, json, tempfile, subprocess
CODI = sys.argv[1]
if len(sys.argv) > 2:                       # procés fill: desa moltes vegades llistes de mides diferents
    sys.path.insert(0, CODI)
    import comu
    comu.DADES, comu.COPIES, comu.REGISTRE = sys.argv[2], os.path.join(sys.argv[2], 'c'), os.path.join(sys.argv[2], 'r.txt')
    n = int(sys.argv[3])
    for i in range(60):
        comu.desa('discs.json', [{'id': k, 't': 'x' * ((i * 37 + n * 101) % 500)} for k in range(2000 + (i * n) % 300)])
    sys.exit(0)
sys.path.insert(0, CODI)
import comu
tmp = tempfile.mkdtemp(prefix='desa_')
comu.DADES, comu.COPIES, comu.REGISTRE = tmp, os.path.join(tmp, 'c'), os.path.join(tmp, 'r.txt')
os.makedirs(comu.COPIES)
mal = 0


def comprova(cond, text):
    global mal
    print(('OK   ' if cond else 'MAL  ') + text)
    mal += 0 if cond else 1


# 1. tres processos desant alhora el mateix arxiu: sempre ha de quedar un JSON sencer
ps = [subprocess.Popen([sys.executable, os.path.abspath(__file__), CODI, tmp, str(n)]) for n in (1, 2, 3)]
bons = True
while any(p.poll() is None for p in ps):
    try:
        with open(os.path.join(tmp, 'discs.json'), encoding='utf-8') as f:
            text = f.read()
        json.loads(text)                    # com comu.llegeix(): primer es llegeix i es tanca, després s'interpreta
    except (FileNotFoundError, PermissionError):
        pass
    except ValueError:
        bons = False
comprova(all(p.returncode == 0 for p in ps), 'tres processos desen alhora sense errors')
comprova(bons, "l'arxiu és sempre un JSON sencer mentre es desa")
comprova(isinstance(comu.llegeix('discs.json', None), list), "l'arxiu final es llegeix bé")
comprova(not [f for f in os.listdir(tmp) if f.endswith('.tmp')], 'no queden arxius temporals')
# 2. un arxiu amb un tros repetit al final (el cas del 07/12) es llegeix, s'arregla i se'n guarda còpia
bo = [{'id': 1, 'titol': 'Furiosity'}, {'id': 2, 'reintenta': True}]
t = json.dumps(bo, separators=(',', ':'))
with open(os.path.join(tmp, 'discs.json'), 'w', encoding='utf-8') as f:
    f.write(t + '"reintenta":true}]')
comprova(comu.llegeix('discs.json', None) == bo, 'arxiu amb lletres de més al final: es llegeix el contingut bo')
with open(os.path.join(tmp, 'discs.json'), encoding='utf-8') as f:
    comprova(f.read() == t, "l'arxiu queda arreglat")
comprova(any('espatllat' in f for f in os.listdir(comu.COPIES)), "es guarda una còpia de l'arxiu espatllat")
# 3. un arxiu tallat o trencat d'una altra manera NO s'arregla sol: es diu l'error
with open(os.path.join(tmp, 'discs.json'), 'w', encoding='utf-8') as f:
    f.write(t[:-5])
try:
    comu.llegeix('discs.json', None)
    comprova(False, 'arxiu tallat: ha de donar error')
except ValueError:
    comprova(True, 'arxiu tallat: dona error i no es toca')
print('\nTot correcte' if not mal else f"\n{mal} comprovacions han fallat: NO s'ha d'instal·lar")
sys.exit(1 if mal else 0)
