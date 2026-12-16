"""Accessibilite de la carte (pur, sans I/O) : zones atteignables, poches fermees.

Regles de franchissement = celles du firmware (gta/engine.h) :
  * voiture : toute tuile NON solide (routes, trottoirs, herbe, sable, quai...) ;
  * a pied  : idem + l'EAU (le joueur nage).
Les obstacles sont alignes sur la grille et les boites de collision font moins
d'une tuile : la connexite reelle du jeu est donc exactement la 4-connexite des
tuiles calculee ici.

Trois passes de generation en decoulent (cf. `finalize_access`) :
  * `seal_pockets` : une case libre que personne ne peut atteindre (cour d'herbe
    murée entre des immeubles/conteneurs) est un piege -- un PNJ de mission pose
    dedans devient intouchable, un joueur qui y atterrit n'en sort plus. On la
    rebouche avec le bati voisin ;
  * `place_anchors` : le point-cible d'un POI est LA ou la mission le raconte
    (le colis des quais sur le quai, la caisse de la casse dans la casse...) ;
  * `snap_pois` : ce point-cible (destination de mission, spawn de la caisse de
    mission) doit etre atteignable EN VOITURE depuis le reseau routier.
"""

_NEIGH = ((0, -1), (1, 0), (0, 1), (-1, 0))          # N E S W (ordre stable)
_ROADS = ("road_h", "road_v", "road_cross")
# Sols "neutres" qu'on a le droit de reboucher. Une poche qui contient autre
# chose (route, porte, sol de casse/chantier...) est laissee telle quelle et
# signalee : c'est une anomalie de placement, pas une cour perdue.
_SEALABLE = ("grass", "pavement", "sand")
# Tuiles de bati "pleines" utilisables comme rebouchage (jamais une enseigne,
# une porte ou une cloture : elles ne se repetent pas).
_FILL = ("building_a", "building_b",
         "port_facade_a", "port_facade_b", "cons_facade_a", "cons_facade_b",
         "junk_facade_a", "junk_facade_b", "cn_facade_a", "cn_facade_b")


def _ids(tile_index, names):
    return {tile_index[n] for n in names if n in tile_index}


def _flood(passable, w, h, seeds):
    """Masque (bytearray w*h) des cellules `passable` 4-connexes a `seeds`."""
    mask = bytearray(w * h)
    stack = []
    for i in seeds:
        if passable[i] and not mask[i]:
            mask[i] = 1
            stack.append(i)
    while stack:
        i = stack.pop()
        x, y = i % w, i // w
        for dx, dy in _NEIGH:
            nx, ny = x + dx, y + dy
            if 0 <= nx < w and 0 <= ny < h:
                j = ny * w + nx
                if passable[j] and not mask[j]:
                    mask[j] = 1
                    stack.append(j)
    return mask


def drive_reach(grid, w, h, solid_index, tile_index):
    """Masque des cellules atteignables EN VOITURE depuis le reseau routier.

    = la composante de tuiles non solides qui contient le plus de cases de
    route. Renvoie None s'il n'y a aucune route (carte de test minimale)."""
    roads = _ids(tile_index, _ROADS)
    passable = bytearray(0 if t in solid_index else 1 for t in grid)
    seen = bytearray(w * h)
    best, best_n = None, 0
    for i, t in enumerate(grid):
        if t not in roads or seen[i]:
            continue
        comp = _flood(passable, w, h, (i,))
        n = 0
        for j in range(w * h):
            if comp[j]:
                seen[j] = 1
                if grid[j] in roads:
                    n += 1
        if n > best_n:
            best, best_n = comp, n
    return best


def foot_reach(grid, w, h, solid_index, tile_index, drive=None):
    """Masque des cellules atteignables A PIED (marche + nage) depuis la zone
    carrossable principale. None s'il n'y a aucune route."""
    if drive is None:
        drive = drive_reach(grid, w, h, solid_index, tile_index)
    if drive is None:
        return None
    water = tile_index.get("water")
    passable = bytearray(1 if (t not in solid_index or t == water) else 0
                         for t in grid)
    return _flood(passable, w, h, [i for i in range(w * h) if drive[i]])


def find_pockets(grid, w, h, solid_index, tile_index):
    """Liste des poches fermees : composantes de cellules NON solides qu'on ne
    peut atteindre ni a pied ni a la nage. Chaque poche = liste d'indices."""
    foot = foot_reach(grid, w, h, solid_index, tile_index)
    if foot is None:
        return []
    lost = bytearray(1 if (t not in solid_index and not foot[i]) else 0
                     for i, t in enumerate(grid))
    seen = bytearray(w * h)
    pockets = []
    for i in range(w * h):
        if not lost[i] or seen[i]:
            continue
        comp = _flood(lost, w, h, (i,))
        cells = [j for j in range(w * h) if comp[j]]
        for j in cells:
            seen[j] = 1
        pockets.append(cells)
    return pockets


def seal_pockets(grid, w, h, solid_index, tile_index):
    """Rebouche les poches fermees faites de sol neutre (herbe/trottoir/sable).

    Chaque cellule prend la tuile de bati plein la plus frequente parmi ses 4
    voisines (a defaut : la plus frequente autour de la poche, puis building_a)
    -> la cour disparait dans le pate de maisons / la pile de conteneurs.
    Mute `grid`. Retourne (nb de cellules rebouchees, poches laissees telles
    quelles car elles contiennent autre chose que du sol neutre)."""
    sealable = _ids(tile_index, _SEALABLE)
    fill = _ids(tile_index, _FILL) & set(solid_index)
    fallback = tile_index.get("building_a")
    sealed, kept = 0, []
    for cells in find_pockets(grid, w, h, solid_index, tile_index):
        if any(grid[i] not in sealable for i in cells):
            kept.append(cells)
            continue
        around = {}                       # tuiles de bati bordant la poche
        own = {}                          # idem, par cellule
        for i in cells:
            x, y = i % w, i // w
            for dx, dy in _NEIGH:
                nx, ny = x + dx, y + dy
                if 0 <= nx < w and 0 <= ny < h:
                    t = grid[ny * w + nx]
                    if t in fill:
                        around[t] = around.get(t, 0) + 1
                        own.setdefault(i, {})
                        own[i][t] = own[i].get(t, 0) + 1
        if not around and (fallback is None or fallback not in solid_index):
            kept.append(cells)            # rien pour reboucher : on signale
            continue
        common = (min(around, key=lambda t: (-around[t], t)) if around
                  else fallback)
        for i in cells:
            c = own.get(i)
            grid[i] = min(c, key=lambda t: (-c[t], t)) if c else common
            sealed += 1
    return sealed, kept


def snap_pois(pois, grid, w, h, solid_index, tile_index):
    """Recale sur une case carrossable tout POI dont le point-cible ne l'est pas.

    On prend, dans la bbox du POI (a defaut sur toute la carte), la cellule
    atteignable en voiture la plus proche de l'ancienne cible, route/trottoir
    d'abord : un objectif "conduis jusqu'a X" se valide alors au bout d'une rue,
    pas derriere un mur. Mute les dicts. Retourne [(nom, ancienne, nouvelle)]."""
    drive = drive_reach(grid, w, h, solid_index, tile_index)
    if drive is None:
        return []
    road_pav = _ids(tile_index, _ROADS + ("pavement",))
    moved = []
    for p in pois:
        tx, ty = p["tx"], p["ty"]
        if 0 <= tx < w and 0 <= ty < h and drive[ty * w + tx]:
            continue

        def nearest(x0, y0, x1, y1):
            best, best_key = None, None
            for y in range(max(0, y0), min(h - 1, y1) + 1):
                for x in range(max(0, x0), min(w - 1, x1) + 1):
                    i = y * w + x
                    if not drive[i]:
                        continue
                    key = (0 if grid[i] in road_pav else 1,
                           (x - tx) ** 2 + (y - ty) ** 2, y, x)
                    if best_key is None or key < best_key:
                        best_key, best = key, (x, y)
            return best

        tgt = nearest(p["x0"], p["y0"], p["x1"], p["y1"]) \
            or nearest(0, 0, w - 1, h - 1)
        if tgt is None:
            continue
        moved.append((p["name"], (tx, ty), tgt))
        p["tx"], p["ty"] = tgt
    return moved


# --- ancres "de lore" ---------------------------------------------------------
# Par defaut le point-cible d'un quartier est la rue la plus proche de son
# centroide : correct pour un quartier quelconque, faux pour un lieu que les
# missions NOMMENT ("prends la caisse a la Casse", "un colis a prendre aux
# quais"). Ces lieux recoivent ici un point-cible pose sur le decor lui-meme.

QUAY_POIS = ("Les Quais", "Vieux-Port")   # cible = une tuile de quai (dock)
QUAY_MAX_DIST = 12                        # tuiles : au-dela, pas de quai "du lieu"
BACKLOT_POI = "La Fourriere"              # arriere-cour du commissariat
BACKLOT_OF = "Commissariat"
BACKLOT_DEPTH = 2                         # rangees examinees derriere le batiment


def _poi(pois, name):
    for p in pois:
        if p["name"] == name:
            return p
    return None


def place_anchors(city, solid_index, tile_index):
    """Pose les points-cibles "de lore". Mute city.pois ; idempotent.

    * La Casse  : dans l'enceinte, contre la cloture a cote de la zone de depose
      (la caisse de mission y est garee ; le broyeur reste degage) ;
    * Chantier  : sur le portail du chantier ;
    * quais     : la tuile de quai carrossable la plus proche du coeur du
      quartier (QUAY_POIS) ;
    * fourriere : la cour situee DERRIERE le commissariat (POI BACKLOT_POI, cree
      au besoin) -- "planque-le derriere le commissariat". Sans cour, il retombe
      sur le parvis du commissariat (les missions restent jouables).
    Chaque regle est sautee si son decor est absent ou inaccessible."""
    pois = getattr(city, "pois", None)
    if not pois:
        return
    grid, w, h = city.grid, city.w, city.h
    drive = drive_reach(grid, w, h, solid_index, tile_index)
    if drive is None:
        return

    def ok(x, y, tile=None):
        if not (0 <= x < w and 0 <= y < h) or not drive[y * w + x]:
            return False
        return tile is None or grid[y * w + x] == tile

    for p in pois:                      # reference stable = cible d'origine
        p.setdefault("ref", (p["tx"], p["ty"]))

    # La Casse : la zone de depose est au centre de l'enceinte (7 de large).
    p, zone = _poi(pois, "La Casse"), getattr(city, "casse", None)
    jg = tile_index.get("junk_ground")
    if p and zone and jg is not None and ok(zone[0], zone[1], jg):
        zx, zy = zone
        for cand in ((zx - 3, zy), (zx + 3, zy), (zx, zy + 1)):
            if ok(cand[0], cand[1], jg):
                p["tx"], p["ty"] = cand
                break

    # Chantier : le portail (seule ouverture de la palissade).
    p, ch = _poi(pois, "Chantier"), getattr(city, "chantier", None)
    if p and ch and ok(*ch["entrance"]):
        p["tx"], p["ty"] = ch["entrance"]

    # Quais : tuile de quai la plus proche de la reference, dans la bbox.
    dock = tile_index.get("dock")
    if dock is not None:
        for name in QUAY_POIS:
            p = _poi(pois, name)
            if not p:
                continue
            rx, ry = p["ref"]
            best, best_key = None, None
            for y in range(max(0, p["y0"]), min(h - 1, p["y1"]) + 1):
                for x in range(max(0, p["x0"]), min(w - 1, p["x1"]) + 1):
                    if not ok(x, y, dock):
                        continue
                    key = ((x - rx) ** 2 + (y - ry) ** 2, y, x)
                    if best_key is None or key < best_key:
                        best_key, best = key, (x, y)
            if best and best_key[0] <= QUAY_MAX_DIST ** 2:
                p["tx"], p["ty"] = best

    # Fourriere : cases carrossables juste derriere (au nord de) le commissariat.
    com = _poi(pois, BACKLOT_OF)
    if com:
        cells = [(x, y)
                 for y in range(com["y0"] - BACKLOT_DEPTH, com["y0"])
                 for x in range(com["x0"] - 1, com["x1"] + 2) if ok(x, y)]
        lot = _poi(pois, BACKLOT_POI)
        if lot is None:
            lot = dict(name=BACKLOT_POI)
            pois.append(lot)
        if cells:
            ax, ay = (com["x0"] + com["x1"]) // 2, com["y0"] - 1
            tgt = min(cells, key=lambda c: ((c[0] - ax) ** 2 + (c[1] - ay) ** 2,
                                            c[1], c[0]))
            lot.update(x0=min(c[0] for c in cells), y0=min(c[1] for c in cells),
                       x1=max(c[0] for c in cells), y1=max(c[1] for c in cells),
                       tx=tgt[0], ty=tgt[1])
        else:                           # pas de cour : parvis du commissariat
            lot.update(x0=com["tx"], y0=com["ty"], x1=com["tx"], y1=com["ty"],
                       tx=com["tx"], ty=com["ty"])
        lot["ref"] = (lot["tx"], lot["ty"])


def finalize_access(city, solid_index, tile_index):
    """Passe d'accessibilite a appliquer sur une ville TERMINEE (apres les POI,
    et de nouveau apres les retouches manuelles de l'overlay).

    Ordre : reboucher les poches -> poser les ancres de lore -> recaler ce qui
    resterait inatteignable. Idempotent. Retourne un dict de diagnostic :
      sealed  : nb de cellules de poches rebouchees ;
      kept    : poches non rebouchables (contiennent route/porte/...) ;
      moved   : POI recales [(nom, ancienne cible, nouvelle cible)]."""
    w, h = city.w, city.h
    sealed, kept = seal_pockets(city.grid, w, h, solid_index, tile_index)
    place_anchors(city, solid_index, tile_index)
    moved = snap_pois(getattr(city, "pois", None) or [], city.grid, w, h,
                      solid_index, tile_index)
    return dict(sealed=sealed, kept=kept, moved=moved)
