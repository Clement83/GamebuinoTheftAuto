"""Accessibilite de la carte (tools/reach.py) + invariants de la carte LIVREE.

Deux familles :
  * tests unitaires sur de petites grilles (poches, recalage, ancres de lore) ;
  * invariants sur gta/citymap_data.cpp tel que livre : aucune cour muree, tout
    POI atteignable en voiture, chaque lieu nomme par une mission pose sur son
    decor (quai, casse, chantier, arriere-cour du commissariat). Ce sont eux qui
    auraient attrape le bug « colis des quais derriere les conteneurs ».
"""
import csv
import re
from types import SimpleNamespace

from tools import reach

# --- petit tileset de test ---------------------------------------------------
NAMES = ["grass", "road_h", "road_v", "road_cross", "pavement", "water",
         "building_a", "building_b", "port_facade_a", "port_sign", "sand",
         "dock", "junk_ground", "junk_fence", "cons_ground", "cons_fence",
         "plan_door"]
TI = {n: i for i, n in enumerate(NAMES)}
SI = {TI[n] for n in ("water", "building_a", "building_b", "port_facade_a",
                      "port_sign", "junk_fence", "cons_fence")}
CH = {".": "grass", "-": "road_h", "|": "road_v", "+": "road_cross",
      "p": "pavement", "~": "water", "#": "building_a", "B": "building_b",
      "P": "port_facade_a", "S": "port_sign", ":": "sand", "=": "dock",
      "j": "junk_ground", "F": "junk_fence", "c": "cons_ground",
      "f": "cons_fence", "D": "plan_door"}


def grid_of(rows):
    h, w = len(rows), len(rows[0])
    assert all(len(r) == w for r in rows)
    return [TI[CH[c]] for r in rows for c in r], w, h


def at(grid, w, x, y):
    return NAMES[grid[y * w + x]]


# --- poches ------------------------------------------------------------------

def test_poche_d_herbe_muree_est_rebouchee_avec_le_bati_voisin():
    g, w, h = grid_of(["-----",
                       "#PPP#",
                       "#P.P#",
                       "#PPP#",
                       "#####"])
    sealed, kept = reach.seal_pockets(g, w, h, SI, TI)
    assert (sealed, kept) == (1, [])
    assert at(g, w, 2, 2) == "port_facade_a"      # le bati qui l'entoure
    assert reach.find_pockets(g, w, h, SI, TI) == []


def test_cour_ouverte_sur_la_rue_n_est_pas_touchee():
    rows = ["-----",
            "#.###",
            "#...#",
            "#####"]
    g, w, h = grid_of(rows)
    assert reach.seal_pockets(g, w, h, SI, TI) == (0, [])
    assert g == grid_of(rows)[0]


def test_ilot_entoure_d_eau_reste_accessible_a_la_nage():
    g, w, h = grid_of(["-----",
                       "~~~~~",
                       "~~:~~",
                       "~~~~~"])
    assert reach.find_pockets(g, w, h, SI, TI) == []
    assert reach.seal_pockets(g, w, h, SI, TI) == (0, [])
    assert at(g, w, 2, 2) == "sand"


def test_poche_contenant_une_porte_est_signalee_pas_rebouchee():
    g, w, h = grid_of(["-----",
                       "#####",
                       "#D.##",
                       "#####"])
    sealed, kept = reach.seal_pockets(g, w, h, SI, TI)
    assert sealed == 0 and len(kept) == 1 and len(kept[0]) == 2
    assert at(g, w, 1, 2) == "plan_door"


def test_enseigne_jamais_recopiee_dans_une_poche():
    g, w, h = grid_of(["-----",
                       "#SSS#",
                       "#S.S#",
                       "#SBS#",
                       "#####"])
    reach.seal_pockets(g, w, h, SI, TI)
    assert at(g, w, 2, 2) == "building_b"         # la seule facade pleine voisine


def test_carte_sans_route_inchangee():
    rows = ["#####",
            "#.#.#",
            "#####"]
    g, w, h = grid_of(rows)
    assert reach.drive_reach(g, w, h, SI, TI) is None
    assert reach.seal_pockets(g, w, h, SI, TI) == (0, [])
    assert g == grid_of(rows)[0]


def test_seal_idempotent():
    g, w, h = grid_of(["--------",
                       "#.#P.P##",
                       "###PPP##",
                       "########"])
    reach.seal_pockets(g, w, h, SI, TI)
    again = list(g)
    assert reach.seal_pockets(g, w, h, SI, TI) == (0, [])
    assert g == again


# --- recalage des POI --------------------------------------------------------

def test_poi_inatteignable_recale_sur_la_rue_la_plus_proche():
    g, w, h = grid_of(["#######",
                       "#.#####",          # (1,1) : cour muree (cible d'origine)
                       "#######",
                       "..p----",
                       "......."])
    pois = [dict(name="X", x0=0, y0=0, x1=6, y1=4, tx=1, ty=1)]
    moved = reach.snap_pois(pois, g, w, h, SI, TI)
    assert moved == [("X", (1, 1), (2, 3))]       # trottoir, pas l'herbe plus proche
    assert (pois[0]["tx"], pois[0]["ty"]) == (2, 3)


def test_poi_deja_atteignable_non_deplace():
    g, w, h = grid_of(["-----",
                       "..p.."])
    pois = [dict(name="X", x0=0, y0=0, x1=4, y1=1, tx=0, ty=1)]
    assert reach.snap_pois(pois, g, w, h, SI, TI) == []
    assert (pois[0]["tx"], pois[0]["ty"]) == (0, 1)


# --- ancres de lore ----------------------------------------------------------

def _city(rows, pois, **extra):
    g, w, h = grid_of(rows)
    return SimpleNamespace(grid=g, w=w, h=h, pois=pois, **extra)


def test_ancre_quais_sur_la_tuile_de_quai():
    c = _city(["~~~~~~~",
               "|=====~",          # quai relie a la rue
               "|PPPPP~",
               "|P.PPP~",
               "+------"],
              [dict(name="Les Quais", x0=0, y0=0, x1=6, y1=4, tx=3, ty=4)])
    reach.finalize_access(c, SI, TI)
    p = c.pois[0]
    assert at(c.grid, c.w, p["tx"], p["ty"]) == "dock"
    assert (p["tx"], p["ty"]) == (3, 1)           # le quai le plus proche de l'origine


def test_ancre_quais_ignoree_sans_quai_atteignable():
    c = _city(["~~=~~",                            # jetee isolee en mer
               "~~~~~",
               "..p..",
               "-----"],
              [dict(name="Les Quais", x0=0, y0=0, x1=4, y1=3, tx=2, ty=2)])
    reach.finalize_access(c, SI, TI)
    assert (c.pois[0]["tx"], c.pois[0]["ty"]) == (2, 2)


def test_ancre_casse_dans_l_enceinte_a_cote_de_la_zone():
    c = _city(["FFFFFFFFF",
               "FjjjjjjjF",
               "FFFFjFFFF",
               "----+----"],
              [dict(name="La Casse", x0=0, y0=0, x1=8, y1=3, tx=0, ty=3)],
              casse=(4, 1))
    reach.finalize_access(c, SI, TI)
    p = c.pois[0]
    assert (p["tx"], p["ty"]) == (1, 1)           # contre la cloture, pas sur la zone
    assert at(c.grid, c.w, p["tx"], p["ty"]) == "junk_ground"


def test_ancre_chantier_sur_le_portail():
    c = _city(["fffff",
               "fcccf",
               "ffcff",
               "--+--"],
              [dict(name="Chantier", x0=0, y0=0, x1=4, y1=3, tx=0, ty=3)],
              chantier=dict(crane=(2, 1), entrance=(2, 2)))
    reach.finalize_access(c, SI, TI)
    assert (c.pois[0]["tx"], c.pois[0]["ty"]) == (2, 2)


def test_fourriere_derriere_le_commissariat():
    c = _city(["#######",
               "#pppp.|",          # cour derriere, ouverte a l'est
               "#BBB#.|",          # le commissariat (3 de large)
               "#BBB#.|",
               "--p---+"],
              [dict(name="Commissariat", x0=1, y0=2, x1=3, y1=3, tx=2, ty=4)])
    reach.finalize_access(c, SI, TI)
    lot = reach._poi(c.pois, "La Fourriere")
    assert lot is not None
    assert (lot["tx"], lot["ty"]) == (2, 1)       # pile derriere le batiment
    assert lot["y1"] < 2                          # toute la cour est au nord


def test_fourriere_sans_cour_retombe_sur_le_parvis():
    c = _city(["#####",
               "#BBB#",
               "#BBB#",
               "--p--"],
              [dict(name="Commissariat", x0=1, y0=1, x1=3, y1=2, tx=2, ty=3)])
    reach.finalize_access(c, SI, TI)
    lot = reach._poi(c.pois, "La Fourriere")
    assert (lot["tx"], lot["ty"]) == (2, 3)


def test_finalize_idempotent():
    rows = ["~~~~~~~",
            "|=====~",
            "|PPPPP~",
            "|P.PPP~",
            "+------"]
    c = _city(rows, [dict(name="Les Quais", x0=0, y0=0, x1=6, y1=4, tx=2, ty=3)])
    reach.finalize_access(c, SI, TI)
    snap = (list(c.grid), [(p["name"], p["tx"], p["ty"]) for p in c.pois])
    out = reach.finalize_access(c, SI, TI)
    assert out["sealed"] == 0 and out["moved"] == []
    assert snap == (list(c.grid), [(p["name"], p["tx"], p["ty"]) for p in c.pois])


# --- invariants de la carte livree (gta/citymap_data.cpp) --------------------

def _shipped():
    with open("assets/tileset.csv") as f:
        rows = list(csv.DictReader(f))
    ti = {r["name"]: i for i, r in enumerate(rows)}
    si = {i for i, r in enumerate(rows) if r["solid"] == "1"}
    h_txt = open("gta/citymap.h").read()
    w = int(re.search(r"#define CITY_W (\d+)", h_txt).group(1))
    h = int(re.search(r"#define CITY_H (\d+)", h_txt).group(1))
    cpp = open("gta/citymap_data.cpp").read()
    body = re.search(r"cityMap\[[^\]]*\]\s*=\s*\{(.*?)\};", cpp, re.S).group(1)
    grid = [int(v) for v in re.findall(r"\d+", body)]
    assert len(grid) == w * h
    pois = {m.group(1): tuple(int(v) for v in m.groups()[1:])
            for m in re.finditer(
                r'\{ "([^"]+)", (\d+), (\d+), (\d+), (\d+), (\d+), (\d+) \}', cpp)}
    return grid, w, h, ti, si, pois


def test_carte_livree_sans_poche_fermee():
    grid, w, h, ti, si, _ = _shipped()
    pockets = reach.find_pockets(grid, w, h, si, ti)
    assert pockets == [], "%d poche(s) fermee(s), ex. %s" % (
        len(pockets), [(c[0] % w, c[0] // w) for c in pockets[:5]])


def test_carte_livree_tous_les_pois_atteignables_en_voiture():
    grid, w, h, ti, si, pois = _shipped()
    drive = reach.drive_reach(grid, w, h, si, ti)
    bad = [n for n, p in pois.items()
           if not drive[(p[5] >> 3) * w + (p[4] >> 3)]]
    assert not bad, "POI dont la cible est inatteignable en voiture : %s" % bad


def test_carte_livree_lieux_de_mission_sur_leur_decor():
    grid, w, h, ti, si, pois = _shipped()
    names = {i: n for n, i in ti.items()}

    def tile(poi):
        p = pois[poi]
        return names[grid[(p[5] >> 3) * w + (p[4] >> 3)]]

    assert tile("Les Quais") == "dock"            # le colis se prend SUR le quai
    assert tile("Vieux-Port") == "dock"
    assert tile("La Casse") == "junk_ground"      # la caisse est DANS la casse
    assert tile("Chantier") == "cons_ground"      # au portail du chantier
    com, lot = pois["Commissariat"], pois["La Fourriere"]
    assert lot[3] < com[1], "la fourriere doit etre derriere (au nord du) commissariat"
    assert com[0] - 1 <= lot[4] >> 3 <= com[2] + 1


def test_carte_livree_tous_les_pois_de_mission_existent():
    _, _, _, _, _, pois = _shipped()
    src = open("gta/game_state.h").read()
    used = set(re.findall(
        r'\{\s*OBJ_\w+,\s*-?\d+,\s*-?\d+,\s*\d+,\s*(?:true|false),\s*EV_\w+,\s*"([^"]+)"',
        src))
    assert len(used) >= 12, "objectifs non reconnus dans game_state.h"
    missing = used - set(pois)
    assert not missing, "POI de mission absents de la carte : %s" % sorted(missing)
