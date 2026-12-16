"""Generateur de ville organique par value noise deterministe (pur, aucune I/O)."""
import math
import random


def _hash01(seed, ix, iy):
    """Float pseudo-aleatoire deterministe dans [0,1) depuis des coords entieres de lattice."""
    h = (ix * 374761393 + iy * 668265263 + seed * 2147483647) & 0xFFFFFFFF
    h = (h ^ (h >> 13)) * 1274126177 & 0xFFFFFFFF
    h ^= (h >> 16)
    return (h & 0xFFFFFFFF) / 4294967296.0


def _smooth(t):
    return t * t * (3.0 - 2.0 * t)


def _value_noise(seed, x, y):
    """Value noise bilineaire lisse en (x,y) flottants (espace lattice)."""
    x0, y0 = math.floor(x), math.floor(y)
    fx, fy = x - x0, y - y0
    v00 = _hash01(seed, x0, y0);     v10 = _hash01(seed, x0 + 1, y0)
    v01 = _hash01(seed, x0, y0 + 1); v11 = _hash01(seed, x0 + 1, y0 + 1)
    sx, sy = _smooth(fx), _smooth(fy)
    a = v00 + (v10 - v00) * sx
    b = v01 + (v11 - v01) * sx
    return a + (b - a) * sy


def noise_field(seed, w, h, scale, octaves=3, persistence=0.5):
    """Champ [h][w] de flottants dans [0,1], somme d'octaves de value noise."""
    field = [[0.0] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            amp, freq, total, norm = 1.0, 1.0 / scale, 0.0, 0.0
            for o in range(octaves):
                total += amp * _value_noise(seed + o * 101, x * freq, y * freq)
                norm += amp
                amp *= persistence
                freq *= 2.0
            field[y][x] = total / norm
    return field


def _quantile_threshold(field, frac):
    """Seuil tel qu'environ `frac` des cellules soient < seuil."""
    vals = sorted(v for row in field for v in row)
    if not vals:
        return 0.0
    i = max(0, min(len(vals) - 1, int(frac * len(vals))))
    return vals[i]


# --- couche ZONES ------------------------------------------------------------

Z_WATER = 0
Z_PARK = 1
Z_DOWNTOWN = 2
Z_RESIDENTIAL = 3
Z_SAND = 4               # plage : bande de terre marchable bordant la mer cotiere

# Bords possibles pour la mer cotiere forcee (choisi par la seed).
COAST_EDGES = ('N', 'E', 'S', 'W')


def coast_edge(seed):
    """Bord (N/E/S/O) ou la mer cotiere est forcee, derive de la seed."""
    return random.Random(seed + 6).choice(COAST_EDGES)


def _coast_columns(edge, w, h):
    """Pour chaque position t le long de `edge`, l'iterateur (k -> (x,y)) des
    cellules en s'enfoncant vers l'interieur (k=0 = bord de carte)."""
    if edge in ('N', 'S'):
        span = w
        def cell(t, k):
            return (t, k) if edge == 'N' else (t, h - 1 - k)
    else:
        span = h
        def cell(t, k):
            return (k, t) if edge == 'W' else (w - 1 - k, t)
    return span, cell


def force_coast(seed, w, h, zones, sea):
    """Force une mer le long d'un bord choisi par la seed (override le noise).

    Mute `zones` (cellules -> Z_WATER) et `sea` (masque booleen de la mer
    cotiere, distinct des lacs/fleuve). Trace de cote irregulier via un value
    noise 1D le long du bord, puis marque une fine bande de sable (Z_SAND) sur
    la terre juste a l'interieur. Pur/deterministe. Retourne le bord choisi."""
    edge = coast_edge(seed)
    span, cell = _coast_columns(edge, w, h)
    base = max(3, min(w, h) // 24)          # frange cotiere fine (96 -> 4)
    amp = max(1.0, base * 0.5)
    # la mer ne couvre qu'un segment du bord (~3/4), place par la seed : le reste
    # de la face reste de la ville jusqu'au bord.
    rng = random.Random(seed + 9)
    seg = int(span * (0.70 + rng.random() * 0.12))   # ~70-82 % du bord
    start = rng.randint(0, max(0, span - seg))
    taper = base                            # extremites adoucies (baie)
    for t in range(start, start + seg):
        end_dist = min(t - start, start + seg - 1 - t)
        local = base + (_value_noise(seed + 7, t * 0.18, 0.0) - 0.5) * 2 * amp
        if end_dist < taper:                # rampe vers 0 aux deux bouts
            local *= (end_dist + 1) / (taper + 1)
        depth = max(1, int(round(local)))
        for k in range(depth):
            x, y = cell(t, k)
            if 0 <= x < w and 0 <= y < h:
                i = y * w + x
                zones[i] = Z_WATER
                sea[i] = True
    # plage : terre a <= BEACH_W de la mer cotiere
    beach_w = 2
    for y in range(h):
        for x in range(w):
            i = y * w + x
            if zones[i] == Z_WATER:
                continue
            near = False
            for dy in range(-beach_w, beach_w + 1):
                for dx in range(-beach_w, beach_w + 1):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < w and 0 <= ny < h and sea[ny * w + nx]:
                        near = True
                        break
                if near:
                    break
            if near:
                zones[i] = Z_SAND
    return edge

# Theme "aucun" (defaut de la couche theme parallele aux zones). Les identifiants
# de themes concrets et leurs palettes sont definis dans tools/pois.py ; ici
# fill_blocks reste agnostique (il recoit un dict de palettes deja resolu).
THEME_NONE = 0


def voronoi_districts(seed, w, h, districts):
    """Affectation Voronoi des cellules aux districts + type par district.

    Pur et deterministe. Meme sequence RNG (seed+3) et meme logique que l'ancien
    inline de build_zones -> sortie de build_zones inchangee. Le district_id est
    calcule pour TOUTES les cellules (l'eau sera ignoree par build_zones).
    Retourne (district_id[w*h], seed_type[districts], order[districts])."""
    rng = random.Random(seed + 3)
    seeds = [(rng.randrange(w), rng.randrange(h)) for _ in range(districts)]
    ccx, ccy = w / 2.0, h / 2.0
    order = sorted(range(districts),
                   key=lambda i: (seeds[i][0] - ccx) ** 2 + (seeds[i][1] - ccy) ** 2)
    n_dt = math.ceil(districts * 0.4)
    seed_type = [Z_RESIDENTIAL] * districts
    for rank, i in enumerate(order):
        seed_type[i] = Z_DOWNTOWN if rank < n_dt else Z_RESIDENTIAL
    district_id = [0] * (w * h)
    for y in range(h):
        for x in range(w):
            best_i, best_d = 0, None
            for i, (gx, gy) in enumerate(seeds):
                d = (gx - x) ** 2 + (gy - y) ** 2
                if best_d is None or d < best_d:
                    best_d, best_i = d, i
            district_id[y * w + x] = best_i
    return district_id, seed_type, order


def build_zones(seed, w, h, water, parks, districts):
    """Carte de zones + masque mer cotiere -> (zones[w*h], sea[w*h]).

    Couches : blob d'eau (noise) + fleuve, quartiers Voronoi, parcs, puis mer
    cotiere forcee sur un bord (seed) avec plage. `sea` marque la seule mer
    cotiere (les lacs/fleuve en restent exclus)."""
    zones = [Z_RESIDENTIAL] * (w * h)

    # 1. blob d'eau (noise)
    nw = noise_field(seed + 1, w, h, scale=max(6.0, w / 8.0))
    thr = _quantile_threshold(nw, water)
    for y in range(h):
        for x in range(w):
            if nw[y][x] < thr:
                zones[y * w + x] = Z_WATER

    # 2. fleuve serpentant
    xf = w * 0.5
    rw = max(3, w // 28)
    for y in range(h):
        xf += (_value_noise(seed + 2, y * 0.15, 0.0) - 0.5) * 2.2
        cx = int(xf)
        for dx in range(-(rw // 2), rw - rw // 2):
            if 0 <= cx + dx < w:
                zones[y * w + (cx + dx)] = Z_WATER

    # 3. quartiers Voronoi (sur la terre)
    district_id, seed_type, _ = voronoi_districts(seed, w, h, districts)
    for i in range(w * h):
        if zones[i] != Z_WATER:
            zones[i] = seed_type[district_id[i]]

    # 4. parcs (taches)
    npf = noise_field(seed + 4, w, h, scale=max(5.0, w / 12.0))
    thr = _quantile_threshold(npf, parks)
    for y in range(h):
        for x in range(w):
            if zones[y * w + x] != Z_WATER and npf[y][x] < thr:
                zones[y * w + x] = Z_PARK

    # 5. mer cotiere forcee (override) + plage
    sea = [False] * (w * h)
    force_coast(seed, w, h, zones, sea)

    return zones, sea


# --- couche ROUTES -----------------------------------------------------------


def _major_lines(seed, w, h, margin=3):
    """Positions des grandes avenues (colonnes, lignes), grille jittee deterministe."""
    rng = random.Random(seed + 5)
    major_cols = set()
    pos = margin
    while pos < w - margin:
        for i in range(pos, pos + 2):
            if i < w - margin:
                major_cols.add(i)
        pos += max(6, 14 + rng.randint(-3, 4))
    major_rows = set()
    pos = margin
    while pos < h - margin:
        for i in range(pos, pos + 2):
            if i < h - margin:
                major_rows.add(i)
        pos += max(6, 14 + rng.randint(-3, 4))
    return major_cols, major_rows


def draw_roads(zone_grid, seed, w, h, margin=3):
    """Grille de routes hierarchique (avenues + rues fines en downtown) -> liste plate de codes."""
    rng = random.Random(seed + 5)
    # avenues majeures (memes positions que _major_lines, meme sequence rng)
    major_cols = set()
    pos = margin
    while pos < w - margin:
        for i in range(pos, pos + 2):
            if i < w - margin:
                major_cols.add(i)
        pos += max(6, 14 + rng.randint(-3, 4))
    major_rows = set()
    pos = margin
    while pos < h - margin:
        for i in range(pos, pos + 2):
            if i < h - margin:
                major_rows.add(i)
        pos += max(6, 14 + rng.randint(-3, 4))

    # rues mineures (downtown uniquement)
    minor_cols = set()
    pos = margin
    while pos < w - margin:
        minor_cols.add(pos)
        pos += max(4, 7 + rng.randint(-2, 2))
    minor_rows = set()
    pos = margin
    while pos < h - margin:
        minor_rows.add(pos)
        pos += max(4, 7 + rng.randint(-2, 2))

    result = ['.'] * (w * h)
    for y in range(margin, h - margin):
        for x in range(margin, w - margin):
            zone = zone_grid[y * w + x]
            if zone == Z_WATER or zone == Z_SAND:   # ni mer ni plage : pas de route
                continue
            on_col = (x in major_cols) or (x in minor_cols and zone == Z_DOWNTOWN)
            on_row = (y in major_rows) or (y in minor_rows and zone == Z_DOWNTOWN)
            if on_col and on_row:
                result[y * w + x] = 'x'
            elif on_col:
                result[y * w + x] = 'v'
            elif on_row:
                result[y * w + x] = 'h'
    return result


def add_bridges(zone_grid, road_grid, seed, w, h, max_span=14, margin=3):
    """Ponts: prolonge les avenues majeures sur l'eau si la portee <= max_span.

    Un pont n'est trace que sur une etendue d'eau bordee de terre des deux cotes
    et entierement dans l'interieur (>= margin, <= dim-margin) : pas de route en
    bordure ni de route qui "part nulle part" en touchant le bord de la carte.
    """
    out = list(road_grid)
    major_cols, major_rows = _major_lines(seed, w, h)

    for x in major_cols:
        y = 0
        while y < h:
            if zone_grid[y * w + x] == Z_WATER:
                start = y
                while y < h and zone_grid[y * w + x] == Z_WATER:
                    y += 1
                if (y - start) <= max_span and start >= margin and y <= h - margin:
                    for yy in range(start, y):
                        out[yy * w + x] = 'v'
            else:
                y += 1

    for y in major_rows:
        x = 0
        while x < w:
            if zone_grid[y * w + x] == Z_WATER:
                start = x
                while x < w and zone_grid[y * w + x] == Z_WATER:
                    x += 1
                if (x - start) <= max_span and start >= margin and x <= w - margin:
                    for xx in range(start, x):
                        out[y * w + xx] = 'h'
            else:
                x += 1

    return out


# --- couche BLOCS / TROTTOIRS / SPAWN ---------------------------------------


def fill_blocks(grid, zone_grid, road_grid, seed, w, h, density, idx,
                theme=None, palettes=None):
    """Remplit les blocs par zone (eau/parc/batiments/grass) en sautant les routes.

    `theme` (optionnel) : liste w*h de themes POI. `palettes` : dict
    {theme_id: {'a','b','sign' (index de tuiles), 'sign_p','build_p'}}. Une
    cellule dont le theme figure dans palettes recoit les tuiles du theme (facade
    'a'/'b' choisie par bruit, enseigne 'sign' eparse) avec sa propre densite.
    Sans theme/palettes, comportement strictement identique a l'origine."""
    rng = random.Random(seed + 6)
    palettes = palettes or {}
    for y in range(h):
        for x in range(w):
            i = y * w + x
            if road_grid[i] != '.':
                continue
            zone = zone_grid[i]
            if zone == Z_WATER:
                grid[i] = idx['water']
            elif zone == Z_SAND:
                grid[i] = idx.get('sand', idx['grass'])   # plage (repli grass)
            elif zone == Z_PARK:
                grid[i] = idx['grass']
            elif theme is not None and theme[i] in palettes:
                p = palettes[theme[i]]
                if rng.random() < p['build_p']:
                    if rng.random() < p['sign_p']:
                        grid[i] = p['sign']
                    else:
                        grid[i] = (p['a']
                                   if _value_noise(seed + 7, x * 0.2, y * 0.2) > 0.5
                                   else p['b'])
                else:
                    grid[i] = idx['grass']
            elif zone == Z_DOWNTOWN:
                pbuild = density
                b = idx['building_b'] if _value_noise(seed + 7, x * 0.2, y * 0.2) > 0.35 else idx['building_a']
                grid[i] = b if rng.random() < pbuild else idx['grass']
            elif zone == Z_RESIDENTIAL:
                pbuild = density * 0.5
                b = idx['building_a'] if _value_noise(seed + 7, x * 0.2, y * 0.2) > 0.4 else idx['building_b']
                grid[i] = b if rng.random() < pbuild else idx['grass']


def add_pavement(grid, w, h, idx):
    """Pose un trottoir d'un seul cote de chaque rue, epaisseur 1.

    Trottoir cote nord des rues horizontales (route juste au sud) et cote ouest
    des rues verticales (route juste a l'est). Pas de trottoir des deux cotes ni
    de double epaisseur : chaque tuile-trottoir est collee a sa chaussee. Les
    batiments de l'autre cote bordent directement la route. L'eau (bord de
    fleuve) n'est jamais convertie."""
    rh, rv, rx = idx['road_h'], idx['road_v'], idx['road_cross']
    road_ids = {rh, rv, rx}
    water = idx['water']
    targets = []
    for y in range(h):
        for x in range(w):
            i = y * w + x
            t = grid[i]
            if t in road_ids or t == water:
                continue
            south = grid[(y + 1) * w + x] if y + 1 < h else None
            east = grid[y * w + (x + 1)] if x + 1 < w else None
            if south in (rh, rx) or east in (rv, rx):
                targets.append(i)
    for i in targets:
        grid[i] = idx['pavement']


def pick_spawn(grid, w, h, solid_index, zone_grid, idx):
    """Spawn deterministe: spirale Chebyshev depuis le centre, tier de preference."""
    ox, oy = w // 2, h // 2
    pavement = idx['pavement']
    road_ids = {idx['road_h'], idx['road_v'], idx['road_cross']}
    grass = idx['grass']
    found = {}
    rmax = max(w, h)
    for r in range(rmax + 1):
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                if max(abs(dx), abs(dy)) != r:
                    continue
                sx, sy = ox + dx, oy + dy
                if not (0 <= sx < w and 0 <= sy < h):
                    continue
                t = grid[sy * w + sx]
                if t in solid_index:
                    continue
                if t == pavement:
                    tier = 0
                elif t in road_ids:
                    tier = 1
                elif t == grass:
                    tier = 2
                else:
                    tier = 3
                if tier not in found:
                    found[tier] = (sx, sy)
        if found:
            break
    for tier in (0, 1, 2, 3):
        if tier in found:
            sx, sy = found[tier]
            return (sx, sy, 2)
    return None


def resolve_tile_idx(tile_index):
    """Resout les tuiles de base requises (+ sand optionnelle). Leve si manquante."""
    names = ('grass', 'road_h', 'road_v', 'road_cross', 'pavement',
             'water', 'building_a', 'building_b')
    idx = {}
    for name in names:
        if name not in tile_index:
            raise ValueError("citygen: tuile manquante: '%s'" % name)
        idx[name] = tile_index[name]
    if 'sand' in tile_index:                    # plage : tuile optionnelle
        idx['sand'] = tile_index['sand']
    return idx


def assemble(city, seed, tile_index, solid_index, idx, z, sea, r,
             district_id, seed_type, density, exclude_themes=None,
             district_base_names=None):
    """Etapes communes APRES terrain+routes : themes -> blocs -> routes ->
    trottoirs -> tous les POI (stamps/services/casse/chantier) -> spawn.

    Partagee entre le generateur Perlin (generate_into) et les generateurs
    alternatifs (ex. citygen_marseille) : ils fournissent leur propre terrain
    (`z`, `sea`, `district_id`, `seed_type`) et leurs routes (`r`, codes
    '.'/'h'/'v'/'x'), tout le reste (POI, campagne) reste identique.
    `exclude_themes` : themes a ne pas placer (ex. Chinatown sur Marseille).
    `district_base_names` : {district_id: nom} pour les libelles ancres.
    Mute `city.grid` et renseigne city.pois/sprays/ammus/casse/crane/etc.
    Retourne le spawn."""
    w, h = city.w, city.h

    # POI : couche optionnelle, pilotee par les tuiles disponibles. Themes
    # (quartiers) et stamps (batiments-reperes) s'activent independamment selon
    # que leurs tuiles existent. Tileset minimal (8 tuiles) -> aucun POI ->
    # generation strictement identique a l'historique.
    from tools import pois
    palettes = pois.resolve_palettes(tile_index)        # {theme_id: palette resolue}
    if exclude_themes:
        palettes = {k: v for k, v in palettes.items() if k not in exclude_themes}
    stamps_avail = pois.has_any_stamp(tile_index)

    # 4b. affectation des themes de quartier (avant remplissage des blocs).
    # Le port est restreint a un district borde par la mer cotiere (masque sea).
    theme, assign = None, {}
    if palettes:
        theme, assign = pois.assign_themes(seed, z, district_id, seed_type,
                                           w, h, set(palettes), sea=sea)

    # 5. base grass
    city.grid = [idx['grass']] * (w * h)

    # 6. blocs par zone (saute les routes ; themes appliques via palettes)
    fill_blocks(city.grid, z, r, seed, w, h, density, idx, theme, palettes)

    # 7. routes par-dessus la grille
    for i in range(w * h):
        c = r[i]
        if c == 'h':
            city.grid[i] = idx['road_h']
        elif c == 'v':
            city.grid[i] = idx['road_v']
        elif c == 'x':
            city.grid[i] = idx['road_cross']

    # 8. trottoirs
    add_pavement(city.grid, w, h, idx)

    # 8b. stamps POI (APRES les trottoirs : sinon la passe trottoir ecrase les
    # tuiles du stamp bordant la route, dont la porte). Acces+orientation : une
    # route doit se trouver juste au sud de la porte.
    placed_stamps = {}
    if stamps_avail:
        placed_stamps = pois.place_stamps(city.grid, z, district_id, seed_type,
                                          seed, w, h, tile_index)

    # 8c. quais du port : tuile dock (optionnelle) sur la mer cotiere bordant le
    # district port (jetee marchable devant les facades).
    if 'dock' in tile_index:
        port_d = [d for d, t in assign.items() if t == pois.THEME_PORT]
        if port_d:
            pois.place_docks(city.grid, sea, district_id, port_d[0],
                             tile_index, w, h)

    # 8d. POI exportables (nom + bbox + point-cible) pour le HUD et les missions.
    # Chaque district recoit un nom (theme ou nom 'GTA') -> on est toujours dans
    # un quartier nomme cote HUD. city.districts sert au libelle sur le PNG.
    district_names = pois.assign_district_names(seed, assign, len(seed_type),
                                                base_names=district_base_names)
    city.pois = pois.collect_pois(city.grid, theme, assign, placed_stamps, sea,
                                  tile_index, solid_index, w, h,
                                  district_id=district_id, names=district_names)
    city.districts = pois.collect_district_labels(district_id, district_names,
                                                  city.grid, tile_index, w, h)

    # 8e. Pay'n'Spray = VRAIS garages (art du Garage de Marco) tamponnes dans la
    # grille. On en pose qq-uns de plus, disperses loin des stamps deja poses,
    # puis on exporte TOUTES les portes gar_door (Marco inclus) comme points de
    # repeinture carrossables. Les AMU Nation restent des reperes en bord de
    # route (sprites procuduraux, grille inchangee).
    avoid_centers = [(x + 1, y + 1)
                     for v in placed_stamps.values() if v for (x, y) in [v]]
    stamp_cells = set()
    for v in placed_stamps.values():
        if not v:
            continue
        sx, sy = v
        for ry in range(3):
            for rx in range(3):
                stamp_cells.add((sy + ry) * w + (sx + rx))
    pois.place_spray_garages(city.grid, w, h, tile_index, count=5,
                             avoid_centers=avoid_centers, occupied=stamp_cells)
    city.sprays = pois.collect_gar_doors(city.grid, tile_index, w, h)
    _unused_sprays, city.ammus = pois.place_services(city.grid, tile_index,
                                                     seed, w, h)

    # 8f. La Casse : on TAMPONNE une enceinte clôturee (grilles + epaves
    # statiques + base de grue + zone de depose) dans le district junkyard. La
    # zone de depose et la base de grue en sortent. Repli (tuiles ou fenetre
    # absentes) : ancien placement (zone sur une route + grue sur facade).
    yard = pois.place_junkyard(city.grid, district_id, assign, tile_index, w, h)
    if yard:
        city.casse = yard["zone"]      # zone de depose (sol de casse, carrossable)
        city.crane = yard["crane"]     # base de grue (pivot du bras / broyeur)
    else:
        city.casse = pois.place_casse(city.grid, district_id, assign,
                                      tile_index, solid_index, w, h)
        city.crane = pois.place_crane(city.grid, city.casse, tile_index, w, h)

    # 8g. Le Chantier : meme traitement que La Casse -> on TAMPONNE une enceinte
    # cloturee (palissade de danger + ossatures beton + base de grue) dans le
    # district construction, pour qu'il RESSEMBLE a un chantier. Sans effet si
    # tuiles/theme/fenetre absents (le quartier garde alors ses simples facades).
    city.chantier = pois.place_construction(city.grid, district_id, assign,
                                            tile_index, w, h)

    # 8h. accessibilite : rebouche les cours murees (pieges a PNJ/joueur) et
    # recale les POI dont le point-cible n'est pas atteignable en voiture.
    from tools import reach
    reach.finalize_access(city, solid_index, tile_index)

    # expose le decoupage interne (diagnostic / placement POI affine)
    city.district_id = district_id
    city.theme_assign = assign

    # 9. spawn : JW demarre a la Planque (sur la tuile porte, face au sud comme
    # s'il en sortait). Repli sur la spirale par defaut si elle n'a pas ete posee.
    plan = placed_stamps.get('planque') if placed_stamps else None
    if plan is not None:
        drow, dcol = pois._door_cell(pois.STAMP_BLUEPRINT)
        px, py = plan
        city.spawn = (px + dcol, py + drow, 2)
    else:
        city.spawn = pick_spawn(city.grid, w, h, solid_index, z, idx)
    return city.spawn


def generate_into(city, seed, tile_index, solid_index,
                  water=0.18, parks=0.10, density=0.85, districts=8):
    """Genere la ville en couches: zones -> routes -> ponts -> assemble (POI)."""
    idx = resolve_tile_idx(tile_index)
    w, h = city.w, city.h
    district_id, seed_type, _ = voronoi_districts(seed, w, h, districts)
    z, sea = build_zones(seed, w, h, water, parks, districts)
    r = draw_roads(z, seed, w, h)
    r = add_bridges(z, r, seed, w, h)
    return assemble(city, seed, tile_index, solid_index, idx, z, sea, r,
                    district_id, seed_type, density)
