// Couche mission pure : ligne de vue, fuite de la cible, vecteur de fleche HUD.
// Aucune dependance Gamebuino : compilable et testable en natif (host).
// Reutilise les tables de direction et les voies de ai.h (ordre N E S W).
// Codes de tuiles : 0 herbe, 1 road_h, 2 road_v, 3 road_cross, 4 trottoir,
// 5 eau, 6 building_a, 7 building_b (voir assets/tileset.csv).
#pragma once
#include <stdint.h>
#include <math.h>
#include <string.h>
#include "ai.h"

// Une tuile bloque la vue si c'est de l'eau ou un immeuble (hors carte = bloque).
inline bool missionBlocksSight(const uint8_t *grid, int w, int h, int tx, int ty) {
  if (tx < 0 || tx >= w || ty < 0 || ty >= h) return true;
  uint8_t t = grid[ty * w + tx];
  return t == 5 || t == 6 || t == 7;
}

// Sols "speciaux" non solides (ids de assets/tileset.csv, verrouilles par
// test_engine_host) : 29 sable, 30 quai, 31 sol de casse, 35 sol de chantier.
// Les lieux que les missions nomment (les quais, la casse, le chantier) en sont
// faits : un PNJ de mission doit pouvoir s'y tenir et s'y battre.
inline bool missionSpecialGround(uint8_t t) {
  return t == 29 || t == 30 || t == 31 || t == 35;
}

// Tout sol non solide est franchissable par un PNJ de mission en fuite/poursuite
// (herbe, trottoir, routes, sable, quai, casse, chantier) -- jamais l'eau, un
// batiment ni une porte. En fuite il emprunte naturellement les voies.
inline bool missionFleeWalkable(const uint8_t *grid, int w, int h, int tx, int ty) {
  if (!aiInBounds(w, h, tx, ty)) return false;
  uint8_t t = grid[ty * w + tx];
  return t <= 4 || missionSpecialGround(t);
}

// Sols ou POSER un PNJ de mission (contact, garde, cible, allie) : les memes,
// sans la chaussee (personne n'attend au milieu de la route).
inline bool missionStandable(const uint8_t *grid, int w, int h, int tx, int ty) {
  if (!aiInBounds(w, h, tx, ty)) return false;
  uint8_t t = grid[ty * w + tx];
  return t == 0 || t == 4 || missionSpecialGround(t);
}

// Ligne de vue entre deux points px monde : vrai si la distance <= maxRange ET
// aucune tuile traversee ne bloque la vue. Echantillonnage ~1 point / 2 px.
inline bool missionLineOfSight(const uint8_t *grid, int w, int h,
                               int x0, int y0, int x1, int y1, int maxRange) {
  int dx = x1 - x0, dy = y1 - y0;
  long d2 = (long)dx * dx + (long)dy * dy;
  if (d2 > (long)maxRange * maxRange) return false;
  int steps = (int)(sqrtf((float)d2) / 2.0f) + 1;
  for (int i = 0; i <= steps; i++) {
    int x = x0 + dx * i / steps;
    int y = y0 + dy * i / steps;
    if (missionBlocksSight(grid, w, h, x >> 3, y >> 3)) return false;
  }
  return true;
}

// Direction de fuite depuis la tuile (tx,ty) : parmi les sorties franchissables,
// celle dont la tuile suivante MAXIMISE la distance au joueur (depart aleatoire
// en cas d'egalite). AI_STUCK si aucune sortie. rng mis a jour.
inline uint8_t missionFleeExit(const uint8_t *grid, int w, int h, int tx, int ty,
                               uint8_t curDir, int playerCx, int playerCy,
                               uint32_t &rng) {
  (void)curDir;
  long best = -1; uint8_t bestDir = AI_STUCK; int ties = 0;
  for (uint8_t d = 0; d < 4; d++) {
    int nx = tx + AI_DX[d], ny = ty + AI_DY[d];
    if (!missionFleeWalkable(grid, w, h, nx, ny)) continue;
    int cx = nx * AI_TILE + AI_TILE / 2, cy = ny * AI_TILE + AI_TILE / 2;
    long dd = (long)(cx - playerCx) * (cx - playerCx)
            + (long)(cy - playerCy) * (cy - playerCy);
    if (dd > best) { best = dd; bestDir = d; ties = 1; }
    else if (dd == best) { ties++; if (aiRngNext(rng) % (uint32_t)ties == 0) bestDir = d; }
  }
  return bestDir;
}

// (Re)calage de la cible en fuite : choisit une sortie d'eloignement et fixe le
// point-cible (lane point de la tuile suivante). Sans effet si tuile isolee.
inline void missionFleeRetarget(const uint8_t *grid, int w, int h, float x, float y,
                                uint8_t &dir, int &tgtx, int &tgty,
                                int playerCx, int playerCy, uint32_t &rng) {
  int tx = (int)x >> 3, ty = (int)y >> 3;
  uint8_t nd = missionFleeExit(grid, w, h, tx, ty, dir, playerCx, playerCy, rng);
  if (nd == AI_STUCK) return;
  dir = nd;
  int ntx = tx + AI_DX[dir], nty = ty + AI_DY[dir];
  aiLanePoint(ntx, nty, dir, tgtx, tgty);
}

// Un pas de fuite : avance vers le point-cible ; au point, choisit la prochaine
// sortie d'eloignement. Meme structure que aiStep mais avec missionFleeExit.
inline void missionFleeStep(const uint8_t *grid, int w, int h, float &x, float &y,
                            uint8_t &dir, int &tgtx, int &tgty, float speed,
                            int playerCx, int playerCy, uint32_t &rng) {
  float dx = (float)tgtx - x, dy = (float)tgty - y;
  float d2 = dx * dx + dy * dy;
  if (d2 <= speed * speed) {
    x = (float)tgtx; y = (float)tgty;
    int tx = (int)x >> 3, ty = (int)y >> 3;
    uint8_t nd = missionFleeExit(grid, w, h, tx, ty, dir, playerCx, playerCy, rng);
    if (nd != AI_STUCK) {
      dir = nd;
      int ntx = tx + AI_DX[dir], nty = ty + AI_DY[dir];
      aiLanePoint(ntx, nty, dir, tgtx, tgty);
    }
  } else {
    float inv = speed / sqrtf(d2);
    x += dx * inv; y += dy * inv;
  }
}

// Poursuite : miroir de la fuite. Parmi les sorties franchissables, celle dont
// la tuile suivante MINIMISE la distance au joueur (depart aleatoire en cas
// d'egalite). AI_STUCK si aucune sortie. rng mis a jour.
inline uint8_t missionChaseExit(const uint8_t *grid, int w, int h, int tx, int ty,
                                uint8_t curDir, int playerCx, int playerCy,
                                uint32_t &rng) {
  (void)curDir;
  long best = -1; uint8_t bestDir = AI_STUCK; int ties = 0;
  for (uint8_t d = 0; d < 4; d++) {
    int nx = tx + AI_DX[d], ny = ty + AI_DY[d];
    if (!missionFleeWalkable(grid, w, h, nx, ny)) continue;
    int cx = nx * AI_TILE + AI_TILE / 2, cy = ny * AI_TILE + AI_TILE / 2;
    long dd = (long)(cx - playerCx) * (cx - playerCx)
            + (long)(cy - playerCy) * (cy - playerCy);
    if (best < 0 || dd < best) { best = dd; bestDir = d; ties = 1; }
    else if (dd == best) { ties++; if (aiRngNext(rng) % (uint32_t)ties == 0) bestDir = d; }
  }
  return bestDir;
}

// Un pas de poursuite : avance vers le point-cible ; au point, choisit la
// prochaine sortie de rapprochement. Meme structure que missionFleeStep.
inline void missionChaseStep(const uint8_t *grid, int w, int h, float &x, float &y,
                             uint8_t &dir, int &tgtx, int &tgty, float speed,
                             int playerCx, int playerCy, uint32_t &rng) {
  float dx = (float)tgtx - x, dy = (float)tgty - y;
  float d2 = dx * dx + dy * dy;
  if (d2 <= speed * speed) {
    x = (float)tgtx; y = (float)tgty;
    int tx = (int)x >> 3, ty = (int)y >> 3;
    uint8_t nd = missionChaseExit(grid, w, h, tx, ty, dir, playerCx, playerCy, rng);
    if (nd != AI_STUCK) {
      dir = nd;
      int ntx = tx + AI_DX[dir], nty = ty + AI_DY[dir];
      aiLanePoint(ntx, nty, dir, tgtx, tgty);
    }
  } else {
    float inv = speed / sqrtf(d2);
    x += dx * inv; y += dy * inv;
  }
}

// ----------------------------------------------------------------------------
//  Systeme de mission modulaire (pur, host-testable). Une mission = un tableau
//  d'objectifs enchaines. Le moteur teste la completion de l'objectif courant a
//  partir d'un instantane d'etat du jeu, et avance en renvoyant un evenement
//  scripte eventuel (Marco monte, Marco meurt...). La glue (gta.ino) fournit
//  l'etat, place les entites et affiche la narration.
// ----------------------------------------------------------------------------
enum ObjType {
  OBJ_GOTO      = 0,  // atteindre un point monde dans un rayon
  OBJ_ENTER_CAR = 1,  // etre au volant de la voiture de mission
  OBJ_KILL      = 2,  // la cible de mission est morte
  OBJ_BEAT      = 3,  // mettre KO `count` pietons (compteur cumule)
  OBJ_SURVIVE   = 4,  // tenir `limit` frames (le temps qui s'ecoule remplit l'objectif)
  OBJ_TALK      = 5,  // s'approcher d'un PNJ nomme (a pied, petit rayon) : auto-dialogue
  OBJ_SUBDUE    = 6,  // frapper une cible nommee `count` fois : elle cede (ne meurt pas)
  OBJ_CRUSH      = 7,  // amener la voiture de mission au broyeur : fini quand l'epave est broyee
  OBJ_EXTINGUISH = 8,  // conduire le camion pompier pres d'un feu au sol et l'eteindre
};

// Type d'ennemi scenarise (pool d'ennemis de gta.ino). Donnee de mission.
enum EnemyKind {
  EK_THUG   = 0,  // gros bras au corps-a-corps (fonce et frappe)
  EK_GUNNER = 1,  // tireur (fonce a distance moyenne puis tire)
};

// Mode d'apparition d'un groupe d'ennemis scenarises.
enum SpawnMode {
  SP_PRESENT = 0,  // poses et VISIBLES des l'activation de l'objectif
  SP_AMBUSH  = 1,  // poses mais passifs jusqu'a ce que le joueur approche (embuscade)
};

enum MissionEvent {
  EV_NONE        = 0,
  EV_MARCO_JOIN  = 1,  // Marco monte dans la voiture (passager + message)
  EV_MARCO_DIE   = 2,  // Marco meurt, le tueur (chasseur) apparait
  EV_MARCO_LEAVE = 3,  // Marco descend, remercie le joueur et rentre chez lui (fin amicale)
  EV_DELIVERY    = 4,  // scene scriptee a destination : un contact attend, le compagnon
                       //   descend, lui parle/livre, puis remonte (CUT_DELIVERY). Non letal.
  EV_CLIENT      = 5,  // un CLIENT cooperatif (racket) attend au stop, SANS cinematique.
                       //   Le tuer (poing/balle/voiture) echoue la mission (regle racket).
};

struct Objective {
  uint8_t type;        // ObjType
  int16_t x, y;        // point monde (centre px) : GOTO -> destination ;
                       //   ENTER_CAR/KILL -> ou spawner la voiture/cible.
                       //   Resolu au lancement depuis le POI `poi` s'il existe.
  uint8_t radius;      // GOTO : rayon de validation (px)
  bool    requireCar;  // GOTO : exige d'etre au volant ("conduis jusqu'a")
  uint8_t event;       // MissionEvent declenche a la completion, ou EV_NONE
  const char *poi;     // nom de POI cible (resolu en x,y au lancement), ou nullptr
  const char *text;    // narration affichee quand l'objectif devient ACTIF
  const char *doneText;// narration affichee quand l'objectif est ATTEINT (ou nullptr)
  // Champs ajoutes en fin de struct : les anciennes initialisations restent
  // valides (membres absents -> 0 en initialisation aggregat C++).
  uint8_t  count;      // OBJ_BEAT (sans ennemis) : pietons a mettre KO ;
                       //   OBJ_SUBDUE : coups a porter ; OBJ_KILL : PV du boss (1 = ordinaire)
  uint16_t limit;      // frames : OBJ_SURVIVE = duree a tenir ; sinon limite de
                       //   temps (0 = aucune ; depassee -> mission echouee)
  // --- Ennemis scenarises (ajoutes en fin de struct : init aggregat -> 0). ---
  uint8_t enemyCount;  // >0 : spawn ce nombre d'ennemis AGRESSIFS pour l'objectif.
                       //   OBJ_KILL/OBJ_BEAT : l'objectif est rempli quand TOUS sont a terre
                       //   (les passants ne comptent JAMAIS). 0 = ancien comportement.
  uint8_t enemyKind;   // EnemyKind du groupe (EK_THUG par defaut)
  uint8_t spawnMode;   // SpawnMode : SP_PRESENT (defaut) ou SP_AMBUSH
  // Face-a-face scenarise : si !=0, l'activation de cet objectif joue un bref
  // taunt (deux repliques, joueur fige) avant la baston (cf. ambushTauntLines,
  // keye par titre de mission). Permet de ne taunter QU'UNE rencontre par mission
  // (les vagues suivantes n'en rejouent pas). Init agregat -> 0 = pas de taunt.
  uint8_t taunt;
};

struct MissionDef {
  const char *title;
  const Objective *objectives;
  uint8_t count;
  // Champ ajoute en fin de struct : les anciennes initialisations restent
  // valides (membre absent -> 0 en initialisation aggregat C++).
  int16_t reward;  // $ credites a la completion de la mission (0 = aucune prime)
  bool isStory;    // mission de trame principale (telephone rouge) ? (false = secondaire)
  bool failOnCarLoss; // vehicule SPECIFIQUE requis : sa destruction echoue la mission
                      //   (ex. caisse des Loups en M7). Hors objectif OBJ_CRUSH (broyage voulu).
  bool failOnAllyDeath; // PNJ allie REQUIS : sa mort echoue la mission (ex. Tony M8, Sarah M14).
  // Champ ajoute en fin de struct : les anciennes initialisations restent
  // valides (membre absent -> 0 en initialisation agregat C++).
  bool mCarIsFireTruck; // la voiture de mission est un camion pompier (TRUCK_FIRE)
};

struct MissionRun {
  uint8_t def;     // index de la mission active
  uint8_t step;    // index de l'objectif courant
  bool    active;
};

// Instantane d'etat du jeu pour tester la completion d'un objectif.
struct MissionState {
  int  actorCx, actorCy;  // point suivi (voiture si driving, sinon joueur)
  bool driving;           // au volant d'une voiture quelconque
  bool inMissionCar;      // au volant de la voiture de mission precisement
  bool targetAlive;       // cible de mission encore vivante
  int      beatCount;     // pietons mis KO depuis le debut de l'objectif
  uint16_t elapsed;       // frames ecoulees sur l'objectif courant
  int      subdueCount;   // coups portes a la cible de SUBDUE depuis le debut de l'objectif
  int      enemiesAlive;  // ennemis scenarises encore debout (objectif a ennemis)
  bool     crushDone;        // la voiture de mission vient d'etre broyee (OBJ_CRUSH)
  bool     missionCarLost;   // le vehicule SPECIFIQUE de la mission a ete detruit (hors broyage)
  bool     allyDead;         // le PNJ allie REQUIS est tombe
  bool     fireExtinguished; // OBJ_EXTINGUISH : le feu au sol de la mission est eteint
};

// L'objectif o est-il rempli compte tenu de l'etat s ?
inline bool missionObjectiveDone(const Objective &o, const MissionState &s) {
  switch (o.type) {
    case OBJ_GOTO: {
      if (o.requireCar && !s.driving) return false;
      long dx = s.actorCx - o.x, dy = s.actorCy - o.y;
      return dx * dx + dy * dy <= (long)o.radius * o.radius;
    }
    case OBJ_ENTER_CAR: return s.inMissionCar;
    case OBJ_KILL:      // boss/cible morte ET tous les gardes scenarises a terre
      return !s.targetAlive && s.enemiesAlive == 0;
    case OBJ_BEAT:      // a ennemis scenarises -> tous a terre ; sinon compteur de KO
      return o.enemyCount > 0 ? s.enemiesAlive == 0 : s.beatCount >= (int)o.count;
    case OBJ_CRUSH:     return s.crushDone;
    case OBJ_SURVIVE:   return s.elapsed >= o.limit;
    case OBJ_TALK: {                        // proximite a pied (jamais requireCar)
      long dx = s.actorCx - o.x, dy = s.actorCy - o.y;
      return dx * dx + dy * dy <= (long)o.radius * o.radius;
    }
    case OBJ_SUBDUE:      return s.subdueCount >= (int)o.count;
    case OBJ_EXTINGUISH:  return s.fireExtinguished;
  }
  return false;
}

// Objectif a-t-il depasse sa limite de temps ? (SURVIVE n'echoue jamais : le
// temps qui passe le REMPLIT, cf. missionObjectiveDone.)
inline bool missionTimedOut(const Objective &o, uint16_t elapsed) {
  return o.limit > 0 && o.type != OBJ_SURVIVE && elapsed > o.limit;
}

// Invariant d'echec selectif : la mission exige un vehicule SPECIFIQUE et celui-ci
// a ete DETRUIT -> mission ratee. Le broyage VOLONTAIRE ne compte pas : il pose
// crushDone (et efface carIsMission), donc missionCarLost reste faux dans ce cas ;
// le garde !crushDone est une ceinture-bretelles. Couvre aussi M16 (caisse de luxe
// a amener entiere au broyeur : explosion en route avant le broyage = echec).
inline bool missionCarLossFail(const MissionDef &def, const MissionState &s) {
  return def.failOnCarLoss && s.missionCarLost && !s.crushDone;
}

// Invariant d'echec selectif : la mission exige qu'un PNJ allie reste en vie et
// celui-ci est tombe -> mission ratee.
inline bool missionAllyDeathFail(const MissionDef &def, const MissionState &s) {
  return def.failOnAllyDeath && s.allyDead;
}

// Passe a l'objectif suivant. Renvoie l'evenement scripte de l'objectif qui
// vient d'etre accompli (EV_NONE si aucun). Termine la mission au dernier.
inline uint8_t missionAdvance(MissionRun &run, const MissionDef &def) {
  uint8_t ev = def.objectives[run.step].event;
  run.step++;
  if (run.step >= def.count) run.active = false;
  return ev;
}

// Lint d'authoring (host-test) : un objectif est-il un DEPLACEMENT vers un lieu
// (on s'y rend, puis on agit) ? GOTO et ENTER_CAR amenent le joueur quelque part.
inline bool missionIsTravel(const Objective &o) {
  return o.type == OBJ_GOTO || o.type == OBJ_ENTER_CAR;
}

// Lint : deux DEPLACEMENTS consecutifs visent-ils le MEME POI ? C'est le cas
// "deux objectifs au meme endroit" a proscrire (aller chercher la caisse au point
// A puis un PNJ au point B doivent etre des lieux differents). On compare les noms
// de POI (les coords sont resolues au lancement). Arriver-puis-agir au meme endroit
// (GOTO X -> BEAT X) reste autorise : seul le DEPLACEMENT redondant est signale.
inline bool missionHasRedundantTravel(const MissionDef &def) {
  for (uint8_t i = 1; i < def.count; i++) {
    const Objective &a = def.objectives[i - 1], &b = def.objectives[i];
    if (!missionIsTravel(a) || !missionIsTravel(b)) continue;
    if (a.poi && b.poi && strcmp(a.poi, b.poi) == 0) return true;
  }
  return false;
}

// Vecteur unitaire focus -> cible (pour orienter la fleche HUD). (0,-1) si
// confondus. nx,ny en sortie.
inline void missionArrowVec(int targetCx, int targetCy, int focusCx, int focusCy,
                            float &nx, float &ny) {
  float dx = (float)(targetCx - focusCx), dy = (float)(targetCy - focusCy);
  float len = sqrtf(dx * dx + dy * dy);
  if (len < 1e-3f) { nx = 0.0f; ny = -1.0f; return; }
  nx = dx / len; ny = dy / len;
}
