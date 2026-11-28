"""Horaires constatés et spotting, aéroport par aéroport, à partir de l'archive des vols (jours/AAAA-MM-JJ.json.gz).
Ce ne sont PAS des horaires officiels : ce sont les vols réellement captés par les antennes ADSB.lol (licence ODbL),
regroupés sur les 28 derniers jours. Un vol « habituel » a été vu au moins 2 jours ; son heure est l'heure médiane
de décollage (ou d'atterrissage) constatée, en temps universel (le site la convertit en heure locale).
Écrit aeroports/<CODE>.json et aeroports/index.json."""
import json, gzip, glob, pathlib, statistics, collections, urllib.request, datetime, sys

FENETRE = 28
RAPPEL_RARE = 7          # un « visiteur rare » doit avoir été vu dans les 7 derniers jours
GROS = {"A388", "B748", "B744", "B74F", "B742", "A346", "A345", "A343", "A342", "A359", "A35K", "B77W", "B77L", "B772", "B773",
        "B788", "B789", "B78X", "A332", "A333", "A338", "A339", "B763", "B764", "B762", "MD11", "A124", "A225", "B52", "IL76",
        "A3ST", "A337", "BLCF", "B74S", "CONC", "C5M", "A400", "B703", "DC10", "IL96", "IL62", "T144", "AN22"}

F = sorted(glob.glob("jours/????-??-??.json.gz"))[-FENETRE:]
if not F:
    print("Aucune journée dans l'archive."); sys.exit(0)
J = [pathlib.Path(f).name[:10] for f in F]
hier = J[-1]
recents = set(J[-RAPPEL_RARE:])

try:
    with urllib.request.urlopen("https://pablopacaut17-sudo.github.io/cotes-et-routes/data/airports.json", timeout=120) as r:
        AP = {(a[0] or a[1]): a for a in json.loads(r.read())["airports"]}
except Exception as e:
    print("Liste des aéroports indisponible :", e); AP = {}
try:
    from timezonefinder import TimezoneFinder
    TF = TimezoneFinder()
except Exception:
    TF = None

dep = collections.defaultdict(lambda: collections.defaultdict(list))   # aéroport -> (indicatif, destination) -> [(jour, heure, type)]
arr = collections.defaultdict(lambda: collections.defaultdict(list))
hier_dep = collections.defaultdict(list); hier_arr = collections.defaultdict(list)
types = collections.defaultdict(collections.Counter)
passages = collections.defaultdict(list)  # aéroport -> [(jour, heure, type, immat, indicatif, sens, autre)]
for f, j in zip(F, J):
    d = json.load(gzip.open(f)); c = d["champs"]
    iR, iT, iI, i0, i1, iD, iA = (c.index(k) for k in ("immatriculation", "type", "indicatif", "debut_utc", "fin_utc", "depart", "arrivee"))
    for v in d["vols"]:
        t, cs, im = v[iT] or "", (v[iI] or "").strip(), v[iR] or ""
        if v[iD]:
            a = v[iD]; types[a][t] += 1
            if cs: dep[a][(cs, v[iA] or "")].append((j, v[i0], t))
            passages[a].append((j, v[i0], t, im, cs, "D", v[iA] or ""))
            if j == hier: hier_dep[a].append([v[i0], cs, v[iA] or "", t, im])
        if v[iA]:
            a = v[iA]; types[a][t] += 1
            if cs: arr[a][(cs, v[iD] or "")].append((j, v[i1], t))
            passages[a].append((j, v[i1], t, im, cs, "A", v[iD] or ""))
            if j == hier: hier_arr[a].append([v[i1], cs, v[iD] or "", t, im])

def minutes(h): return int(h[:2]) * 60 + int(h[3:5])
def hhmm(m): return "%02d:%02d" % (int(m) // 60 % 24, int(m) % 60)
def habituels(M):
    L = []
    for (cs, autre), obs in M.items():
        jours = sorted({o[0] for o in obs})
        if len(jours) < 2: continue
        h = statistics.median(minutes(o[1]) for o in obs)
        t = collections.Counter(o[2] for o in obs if o[2]).most_common(1)
        L.append([hhmm(h), cs, autre, len(jours), t[0][0] if t else "", jours[-1]])
    return sorted(L)

out = pathlib.Path("aeroports"); out.mkdir(exist_ok=True)
for p in out.glob("*.json"): p.unlink()
index = {}
for a in set(types):
    if sum(types[a].values()) < 3: continue
    info = AP.get(a)
    tz = ""
    if TF and info and info[7] is not None:
        try: tz = TF.timezone_at(lat=info[7], lng=info[8]) or ""
        except Exception: tz = ""
    n = sum(types[a].values())
    # visiteurs rares : type vu au plus 2 fois sur la période dans cet aéroport, dont une fois cette semaine
    rares = [list(x) for x in passages[a] if x[2] and types[a][x[2]] <= 2 and x[0] in recents and n >= 50] if len(J) >= 7 else []  # il faut une semaine de recul
    # créneaux des gros porteurs et avions remarquables : jours de la semaine et heures où on les voit
    cren = {}
    for x in passages[a]:
        if x[2] in GROS:
            k = cren.setdefault(x[2], {"n": 0, "jours": [0] * 7, "heures": [0] * 24})
            k["n"] += 1
            k["jours"][datetime.date.fromisoformat(x[0]).weekday()] += 1
            k["heures"][int(x[1][:2])] += 1
    doc = {"code": a, "nom": info[2] if info else a, "ville": info[3] if info else "", "pays": info[4] if info else "", "tz": tz,
           "maj": hier, "jours": len(J), "periode": [J[0], J[-1]], "mouvements": n,
           "departs": habituels(dep[a]), "arrivees": habituels(arr[a]),
           "hier_departs": sorted(hier_dep[a]), "hier_arrivees": sorted(hier_arr[a]),
           "types": dict(types[a].most_common(40)), "rares": sorted(rares, reverse=True)[:60], "creneaux": cren,
           "source": "ADSB.lol (ODbL 1.0) : vols captés par des antennes bénévoles, pas les horaires officiels des compagnies"}
    (out / (a + ".json")).write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    index[a] = [n, len(doc["departs"]) + len(doc["arrivees"]), len(rares)]
(out / "index.json").write_text(json.dumps({"maj": hier, "jours": len(J), "aeroports": index}, separators=(",", ":")), encoding="utf-8")
taille = sum(p.stat().st_size for p in out.glob("*.json"))
print(f"{len(index)} aéroports, {taille / 1e6:.1f} Mo, période {J[0]} → {J[-1]} ({len(J)} jours)")

# ---- Compagnies : lignes exploitées (d'après l'indicatif radio : 3 lettres OACI de la compagnie + numéro) ----
import csv, io, re
NOMS = {}
try:
    with urllib.request.urlopen("https://raw.githubusercontent.com/jpatokal/openflights/master/data/airlines.dat", timeout=60) as r:
        for row in csv.reader(io.StringIO(r.read().decode("utf-8", "replace"))):
            if len(row) >= 8 and re.fullmatch(r"[A-Z]{3}", row[4] or ""):
                if row[4] not in NOMS or row[7] == "Y":  # base OpenFlights (ODbL) : nom, IATA, pays ; les compagnies actives d'abord
                    NOMS[row[4]] = [row[1], row[3] if re.fullmatch(r"[A-Z0-9]{2}", row[3] or "") else "", row[6]]
except Exception as e:
    print("Noms des compagnies indisponibles :", e)
# Noms actuels des filiales (absents ou périmés dans OpenFlights, qui date de 2014 environ)
NOMS.update({"EJU": ["easyJet Europe", "EC", "Austria"], "EZS": ["easyJet Switzerland", "DS", "Switzerland"],
             "RUK": ["Ryanair UK", "RK", "United Kingdom"], "MAY": ["Malta Air", "AL", "Malta"], "LDM": ["Lauda Europe", "", "Malta"],
             "RYS": ["Buzz", "", "Poland"], "WUK": ["Wizz Air UK", "W9", "United Kingdom"], "WMT": ["Wizz Air Malta", "W4", "Malta"],
             "EWE": ["Eurowings Europe", "", "Austria"], "NOZ": ["Norwegian Air Shuttle", "DY", "Norway"],
             "NSZ": ["Norwegian Air Sweden", "D8", "Sweden"], "TOM": ["TUI Airways", "BY", "United Kingdom"],
             "JAF": ["TUI fly Belgium", "TB", "Belgium"], "TUI": ["TUIfly", "X3", "Germany"], "TFL": ["TUI fly Netherlands", "OR", "Netherlands"],
             "HOP": ["HOP!", "A5", "France"], "CLH": ["Lufthansa CityLine", "CL", "Germany"]})
# Groupes : une même marque exploitée par plusieurs certificats (« easyJet » = EZY + EJU + EZS)
GROUPES = {"G-EASYJET": ("easyJet (avec ses filiales)", ["EZY", "EJU", "EZS"]),
           "G-TRANSAVIA": ("Transavia (France et Pays-Bas)", ["TVF", "TRA"]),
           "G-RYANAIR": ("Ryanair (avec ses filiales)", ["RYR", "RUK", "MAY", "LDM", "RYS"]),
           "G-WIZZ": ("Wizz Air (avec ses filiales)", ["WZZ", "WUK", "WMT", "WAZ"]),
           "G-EUROWINGS": ("Eurowings (avec ses filiales)", ["EWG", "EWE", "EWL"]),
           "G-NORWEGIAN": ("Norwegian (avec ses filiales)", ["NOZ", "NSZ"]),
           "G-TUI": ("TUI (toutes ses compagnies)", ["TOM", "JAF", "TUI", "BLX", "TFL"]),
           "G-BA": ("British Airways (avec BA CityFlyer)", ["BAW", "SHT", "CFE"]),
           "G-LUFTHANSA": ("Lufthansa (avec Lufthansa CityLine)", ["DLH", "CLH"]),
           "G-AIRFRANCE": ("Air France (avec HOP!)", ["AFR", "HOP"])}
RX = re.compile(r"^([A-Z]{3})\d")
CP = collections.defaultdict(lambda: {"routes": collections.Counter(), "jours": collections.defaultdict(set), "types": collections.Counter(), "avions": set(), "n": 0})
for f, j in zip(F, J):
    d = json.load(gzip.open(f)); c = d["champs"]
    iR, iT, iI, iD, iA = (c.index(k) for k in ("immatriculation", "type", "indicatif", "depart", "arrivee"))
    for v in d["vols"]:
        m = RX.match((v[iI] or "").strip())
        if not m: continue
        x = CP[m.group(1)]; x["n"] += 1
        if v[iT]: x["types"][v[iT]] += 1
        if v[iR]: x["avions"].add(v[iR])
        if v[iD] and v[iA] and v[iD] != v[iA]:
            x["routes"][(v[iD], v[iA])] += 1; x["jours"][(v[iD], v[iA])].add(j)
oc = pathlib.Path("compagnies"); oc.mkdir(exist_ok=True)
for p in oc.glob("*.json"): p.unlink()
idx = {}
for k, x in CP.items():
    if x["n"] < 5: continue
    nom = NOMS.get(k, ["", "", ""])
    routes = [[a, b, n, len(x["jours"][(a, b)])] for (a, b), n in x["routes"].most_common()]
    doc = {"code": k, "nom": nom[0], "iata": nom[1], "pays": nom[2], "maj": hier, "jours": len(J), "periode": [J[0], J[-1]], "vols": x["n"],
           "avions": len(x["avions"]), "types": dict(x["types"].most_common(20)), "routes": routes[:1500],
           "source": "ADSB.lol (ODbL 1.0) ; noms des compagnies : OpenFlights (ODbL 1.0)"}
    (oc / (k + ".json")).write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    idx[k] = [nom[0], nom[1], x["n"]]
for g, (nom_g, membres) in GROUPES.items():
    ms = [m for m in membres if m in idx]
    if len(ms) < 2: continue
    rt, jr, ty, av, n = collections.Counter(), collections.defaultdict(set), collections.Counter(), set(), 0
    for m in ms:
        x = CP[m]; n += x["n"]; ty.update(x["types"]); av |= x["avions"]; rt.update(x["routes"])
        for k_, js in x["jours"].items(): jr[k_] |= js
    routes = [[a, b, c_, len(jr[(a, b)])] for (a, b), c_ in rt.most_common()]
    doc = {"code": g, "nom": nom_g, "iata": "", "pays": "", "membres": [[m, NOMS.get(m, [m])[0] or m] for m in ms], "maj": hier, "jours": len(J),
           "periode": [J[0], J[-1]], "vols": n, "avions": len(av), "types": dict(ty.most_common(20)), "routes": routes[:1500],
           "source": "ADSB.lol (ODbL 1.0) ; noms des compagnies : OpenFlights (ODbL 1.0)"}
    (oc / (g + ".json")).write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    idx[g] = [nom_g, "", n]
(oc / "index.json").write_text(json.dumps({"maj": hier, "compagnies": idx}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
print(f"{len(idx)} compagnies, {sum(p.stat().st_size for p in oc.glob('*.json')) / 1e6:.1f} Mo")
