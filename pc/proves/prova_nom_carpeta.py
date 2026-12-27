import sys, os, tempfile
sys.path.insert(0, sys.argv[1])
import comu
tmp = tempfile.mkdtemp(prefix='any_')
comu.DADES = comu.CARATULES = tmp; comu.REGISTRE = os.path.join(tmp, 'r.txt')
import completar as C
CASOS = [("Magpie Salute, the 2017 - The magpipe Salute  FLAC", {'any': '2017', 'titol': 'The Magpie Salute', 'titol_abans': 'The magpipe Salute'}, "Magpie Salute, the - 2017 - The Magpie Salute"),
         ("'77 - High Decibels", {'any': '2011', 'titol': 'High Decibels'}, "'77 - 2011 - High Decibels"),
         ("Dag Nasty - Dag With Shawn (2010)", {'any': '2010', 'titol': 'Dag With Shawn'}, "Dag Nasty - 2010 - Dag With Shawn"),
         ("Rufio - MCMLXXXV (1985)", {"any": "2003", "titol": "MCMLXXXV"}, "Rufio - 2003 - MCMLXXXV (1985)"),
         ("[1981] Rose Tattoo - Assault & Battery", {'any': '1981', 'titol': 'Assault & Battery'}, "Rose Tattoo - 1981 - Assault & Battery"),
         ("Thelonious Monster - Beautiful Mess", {'any': '1992', 'titol': 'Beautiful Mess'}, "Thelonious Monster - 1992 - Beautiful Mess"),
         ("Brides of Destruction - Here Come the Brides", {'any': '2004', 'titol': 'Here Come the Brides'}, "Brides of Destruction - 2004 - Here Come The Brides"),
         ("Blink-182 - Enema Of The State 320", {'any': '1999', 'titol': 'Enema Of The State'}, "Blink-182 - 1999 - Enema Of The State")]
for c, d, esperat in CASOS:
    os.makedirs(os.path.join(tmp, 'nas', c)); d['carpeta'] = c
    C.posa_any_carpeta(d, os.path.join(tmp, 'nas'))
    print(('OK   ' if esperat is None or d['carpeta'] == esperat else 'MIRAR ') + c + '  ->  ' + d['carpeta'])

# 27/12/2026: noms «d'escena» (Artista-Títol-Any-GRUP): com es llegeixen i que no passen per «Artista - Any - Títol»
ESCENA = [("Midnight_To_Twelve-King_Of_Spain-2006-CCR", ('Midnight To Twelve', '2006', 'King Of Spain'), False),
          ("Artist_Name-Album_Title-WEB-2019-GRP", ('Artist Name', '2019', 'Album Title'), False),
          ("AC-DC-1980-Back_In_Black", ('AC-DC', '1980', 'Back In Black'), True),
          ("Lo-Pro - 2003 - Lo-Pro", ('Lo-Pro', '2003', 'Lo-Pro'), True),
          ("Fumes, The - 2006 - Guns Of Gold", ('Fumes, The', '2006', 'Guns Of Gold'), True)]
for c, esperat, format_ in ESCENA:
    r = C.parteix_carpeta(c)
    ok = r == esperat and bool(C.CARPETA.match(c)) == format_
    print(('OK   ' if ok else 'MIRAR ') + c + '  ->  ' + ' | '.join(r) + ('' if ok else f'  (format: {bool(C.CARPETA.match(c))})'))
T = ['Midnight To Twelve-how Bad-ccr', 'Midnight To Twelve-king Of Spain-ccr', 'Midnight To Twelve-remembering-ccr']
r = comu.neteja_titols_temes(T, 'Midnight To Twelve', 'King Of Spain')
print(('OK   ' if r == ['How Bad', 'King Of Spain', 'Remembering'] else 'MIRAR ') + 'temes «-ccr»  ->  ' + ' | '.join(r))
r = comu.neteja_titols_temes(['Spider-Man', 'Ant-Man', 'X-Men'], 'Marvel', 'Herois')
print(('OK   ' if r == ['Spider-Man', 'Ant-Man', 'X-Men'] else 'MIRAR ') + 'temes «-Man» es queden  ->  ' + ' | '.join(r))
r = comu.neteja_titols_temes(['Honeybrains MP3-320'], 'Royal Blood', 'Honeybrains')
print(('OK   ' if r == ['Honeybrains'] else 'MIRAR ') + 'senzill «MP3-320»  ->  ' + ' | '.join(r))
r = comu.neteja_titols_temes(['Song 2'], 'Blur', 'Blur') + comu.neteja_titols_temes(['Highway 192'], 'X', 'Y')
print(('OK   ' if r == ['Song 2', 'Highway 192'] else 'MIRAR ') + 'números sols es queden  ->  ' + ' | '.join(r))
