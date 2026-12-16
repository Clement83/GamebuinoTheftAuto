// Test host de la logique de mission (mission.h, pur, sans Gamebuino).
// Compile en natif :
//   g++ -std=c++11 -I gta tools/host_test/test_mission_host.cpp -o /tmp/mission_host && /tmp/mission_host
#include <cstdio>
#include <stdint.h>
#include "mission.h"

static int failures = 0;
static void check(const char *what, bool ok) {
  if (!ok) { printf("FAIL %s\n", what); failures++; }
}

// Petite carte 8x8 tuiles. Par defaut tout en trottoir (4). On pose une colonne
// d'immeubles (6) pour bloquer la vue.
//   . = trottoir(4), # = immeuble(6), ~ = route_v(2)
static void buildGrid(uint8_t *g, int w, int h, uint8_t fill) {
  for (int i = 0; i < w * h; i++) g[i] = fill;
}

int main() {
  const int W = 12, H = 12;
  uint8_t g[W * H];

  // --- Ligne de vue degagee sur trottoirs, a portee ---
  {
    buildGrid(g, W, H, 4);
    // joueur tuile (1,1) -> centre (12,12) ; cible tuile (5,1) -> (44,12)
    check("LOS degagee courte", missionLineOfSight(g, W, H, 12, 12, 44, 12, 64));
  }
  // --- Ligne de vue coupee par un immeuble entre les deux ---
  {
    buildGrid(g, W, H, 4);
    for (int ty = 0; ty < H; ty++) g[ty * W + 3] = 6;  // mur d'immeubles col 3
    check("LOS bloquee par immeuble", !missionLineOfSight(g, W, H, 12, 12, 44, 12, 64));
  }
  // --- Ligne de vue degagee mais hors de portee ---
  {
    buildGrid(g, W, H, 4);
    // (8,8) a (8, 8+70) -> distance 70 > 64
    check("LOS hors portee", !missionLineOfSight(g, W, H, 8, 8, 8, 78, 64));
  }

  // --- Fuite : la cible choisit la sortie qui eloigne du joueur ---
  {
    buildGrid(g, W, H, 4);                  // tout franchissable
    // cible en (5,5), joueur a l'OUEST en (1,5)px -> doit fuir vers l'EST (dir 1).
    uint32_t rng = 0xABCDEF;
    int pcx = 1 * 8 + 4, pcy = 5 * 8 + 4;   // joueur ouest
    uint8_t d = missionFleeExit(g, W, H, 5, 5, DIR_E, pcx, pcy, rng);
    check("fuite vers l'est (loin du joueur ouest)", d == DIR_E);
    // joueur au SUD -> fuit vers le NORD (dir 0).
    int pcx2 = 5 * 8 + 4, pcy2 = 9 * 8 + 4;
    uint8_t d2 = missionFleeExit(g, W, H, 5, 5, DIR_N, pcx2, pcy2, rng);
    check("fuite vers le nord (loin du joueur sud)", d2 == DIR_N);
  }

  // --- Vecteur fleche HUD : bon quadrant ---
  {
    float nx, ny;
    missionArrowVec(100, 50, 50, 50, nx, ny);   // cible a l'est
    check("fleche -> est", nx > 0.9f && ny > -0.1f && ny < 0.1f);
    missionArrowVec(50, 0, 50, 50, nx, ny);      // cible au nord
    check("fleche -> nord", ny < -0.9f && nx > -0.1f && nx < 0.1f);
    missionArrowVec(50, 50, 50, 50, nx, ny);     // confondus -> (0,-1)
    check("fleche confondus -> nord par defaut", nx == 0.0f && ny == -1.0f);
  }

  // --- Poursuite : le chasseur choisit la sortie qui RAPPROCHE du joueur ---
  {
    buildGrid(g, W, H, 4);                  // tout franchissable
    uint32_t rng = 0xABCDEF;
    // chasseur en (5,5), joueur a l'OUEST en (1,5) -> doit aller vers l'OUEST.
    int pcx = 1 * 8 + 4, pcy = 5 * 8 + 4;
    uint8_t d = missionChaseExit(g, W, H, 5, 5, DIR_E, pcx, pcy, rng);
    check("poursuite vers l'ouest (vers le joueur ouest)", d == DIR_W);
    // joueur au SUD -> chasse vers le SUD (dir 2).
    int pcx2 = 5 * 8 + 4, pcy2 = 9 * 8 + 4;
    uint8_t d2 = missionChaseExit(g, W, H, 5, 5, DIR_N, pcx2, pcy2, rng);
    check("poursuite vers le sud (vers le joueur sud)", d2 == DIR_S);
  }

  // --- Objectif GOTO : valide dans le rayon, pas hors rayon ---
  {
    Objective o = { OBJ_GOTO, 100, 100, 8, false, EV_NONE, nullptr, "go" };
    MissionState s = {};
    s.actorCx = 104; s.actorCy = 100;        // 4 px -> dans rayon 8
    check("GOTO dans rayon", missionObjectiveDone(o, s));
    s.actorCx = 120; s.actorCy = 100;        // 20 px -> hors rayon
    check("GOTO hors rayon", !missionObjectiveDone(o, s));
  }
  // --- Objectif GOTO requireCar : seulement si au volant ---
  {
    Objective o = { OBJ_GOTO, 100, 100, 8, true, EV_NONE, nullptr, "drive" };
    MissionState s = {};
    s.actorCx = 100; s.actorCy = 100; s.driving = false;
    check("GOTO requireCar a pied -> non", !missionObjectiveDone(o, s));
    s.driving = true;
    check("GOTO requireCar au volant -> oui", missionObjectiveDone(o, s));
  }
  // --- Objectif ENTER_CAR : valide quand au volant de la voiture de mission ---
  {
    Objective o = { OBJ_ENTER_CAR, 0, 0, 0, false, EV_NONE, nullptr, "enter" };
    MissionState s = {};
    s.inMissionCar = false;
    check("ENTER_CAR pas dans la voiture -> non", !missionObjectiveDone(o, s));
    s.inMissionCar = true;
    check("ENTER_CAR dans la voiture -> oui", missionObjectiveDone(o, s));
  }
  // --- Objectif KILL : valide quand la cible est morte ET les gardes a terre ---
  {
    Objective o = { OBJ_KILL, 0, 0, 0, false, EV_NONE, nullptr, "kill" };
    MissionState s = {};
    s.targetAlive = true;
    check("KILL cible vivante -> non", !missionObjectiveDone(o, s));
    s.targetAlive = false;
    check("KILL cible morte -> oui", missionObjectiveDone(o, s));
  }
  // --- Objectif KILL a GARDES scenarises : fini quand TOUS sont a terre ---
  // (les passants ne comptent pas : seul enemiesAlive est lu, pas beatCount).
  {
    Objective o = { OBJ_KILL, 0, 0, 0, false, EV_NONE, nullptr, "gardes",
                    nullptr, 0, 0, 3, EK_THUG, SP_PRESENT };
    MissionState s = {};
    s.targetAlive = false; s.enemiesAlive = 3; s.beatCount = 9;  // 9 passants tues : ignore
    check("KILL gardes 3 debout -> non", !missionObjectiveDone(o, s));
    s.enemiesAlive = 1;
    check("KILL gardes 1 debout -> non", !missionObjectiveDone(o, s));
    s.enemiesAlive = 0;
    check("KILL gardes tous a terre -> oui", missionObjectiveDone(o, s));
  }
  // --- Objectif BEAT a ENNEMIS scenarises : fini quand tous a terre (pas le compteur) ---
  {
    Objective o = { OBJ_BEAT, 0, 0, 0, false, EV_NONE, nullptr, "assaut",
                    nullptr, 0, 0, 4, EK_THUG, SP_AMBUSH };
    MissionState s = {};
    s.enemiesAlive = 2; s.beatCount = 99;   // compteur de passants : ignore
    check("BEAT ennemis 2 debout -> non", !missionObjectiveDone(o, s));
    s.enemiesAlive = 0;
    check("BEAT ennemis tous a terre -> oui", missionObjectiveDone(o, s));
  }
  // --- Objectif CRUSH : valide quand la voiture de mission est broyee ---
  {
    Objective o = { OBJ_CRUSH, 0, 0, 0, true, EV_NONE, "La Casse", "broie" };
    MissionState s = {};
    s.crushDone = false;
    check("CRUSH pas broyee -> non", !missionObjectiveDone(o, s));
    s.crushDone = true;
    check("CRUSH broyee -> oui", missionObjectiveDone(o, s));
  }
  // --- Objectif BEAT : valide quand le compteur de KO atteint count ---
  {
    Objective o = { OBJ_BEAT, 0, 0, 0, false, EV_NONE, nullptr, "beat", nullptr, 3, 0 };
    MissionState s = {};
    s.beatCount = 2;
    check("BEAT 2/3 -> non", !missionObjectiveDone(o, s));
    s.beatCount = 3;
    check("BEAT 3/3 -> oui", missionObjectiveDone(o, s));
  }
  // --- Objectif SURVIVE : valide quand le temps ecoule atteint limit ---
  {
    Objective o = { OBJ_SURVIVE, 0, 0, 0, false, EV_NONE, nullptr, "surv", nullptr, 0, 100 };
    MissionState s = {};
    s.elapsed = 99;
    check("SURVIVE 99/100 -> non", !missionObjectiveDone(o, s));
    s.elapsed = 100;
    check("SURVIVE 100/100 -> oui", missionObjectiveDone(o, s));
    check("SURVIVE jamais timeout", !missionTimedOut(o, 200));
  }
  // --- Objectif TALK : valide a pied dans le petit rayon (comme GOTO sans voiture) ---
  {
    Objective o = { OBJ_TALK, 100, 100, 6, false, EV_NONE, nullptr, "parle" };
    MissionState s = {};
    s.actorCx = 103; s.actorCy = 100;        // 3 px -> dans rayon 6
    check("TALK dans rayon", missionObjectiveDone(o, s));
    s.actorCx = 130; s.actorCy = 100;        // 30 px -> hors rayon
    check("TALK hors rayon", !missionObjectiveDone(o, s));
  }
  // --- Objectif SUBDUE : valide quand la cible nommee a pris `count` coups ---
  {
    Objective o = { OBJ_SUBDUE, 0, 0, 0, false, EV_NONE, nullptr, "mate", nullptr, 3, 0 };
    MissionState s = {};
    s.subdueCount = 2;
    check("SUBDUE 2/3 -> non", !missionObjectiveDone(o, s));
    s.subdueCount = 3;
    check("SUBDUE 3/3 -> oui", missionObjectiveDone(o, s));
  }
  // --- Limite de temps : GOTO chronometré echoue une fois depassee ---
  {
    Objective o = { OBJ_GOTO, 0, 0, 8, false, EV_NONE, nullptr, "timed", nullptr, 0, 50 };
    check("GOTO dans les temps", !missionTimedOut(o, 50));
    check("GOTO hors temps -> timeout", missionTimedOut(o, 51));
  }

  // --- Enchainement : missionAdvance renvoie l'evenement et termine au bout ---
  {
    static const Objective objs[] = {
      { OBJ_ENTER_CAR, 0, 0, 0, false, EV_NONE,      nullptr, "o0" },
      { OBJ_GOTO,    50, 50, 8, true,  EV_MARCO_JOIN, nullptr, "o1" },
      { OBJ_GOTO,    90, 90, 8, true,  EV_MARCO_DIE,  nullptr, "o2" },
      { OBJ_KILL,      0, 0, 0, false, EV_NONE,       nullptr, "o3" },
    };
    MissionDef def = { "test", objs, 4 };
    MissionRun run = { 0, 0, true };
    check("advance0 sans event", missionAdvance(run, def) == EV_NONE && run.step == 1 && run.active);
    check("advance1 -> MARCO_JOIN", missionAdvance(run, def) == EV_MARCO_JOIN && run.step == 2 && run.active);
    check("advance2 -> MARCO_DIE", missionAdvance(run, def) == EV_MARCO_DIE && run.step == 3 && run.active);
    check("advance3 -> fin mission", missionAdvance(run, def) == EV_NONE && run.step == 4 && !run.active);
  }

  // --- Enchainement type M1 : GOTO->TALK(JOIN)->GOTO(car)->GOTO(car), isStory ---
  {
    static const Objective objs[] = {
      { OBJ_GOTO, 10, 10, 8, false, EV_NONE,       nullptr, "va au garage" },
      { OBJ_TALK, 10, 10, 6, false, EV_MARCO_JOIN, nullptr, "parle a Marco" },
      { OBJ_GOTO, 90, 90, 12, true, EV_NONE,       nullptr, "roule aux quais" },
      { OBJ_GOTO, 95, 95, 12, true, EV_NONE,       nullptr, "livre" },
    };
    MissionDef def = { "M1", objs, 4, 120, true };   // reward 120, isStory true
    check("isStory lu", def.isStory);
    MissionRun run = { 0, 0, true };
    check("M1 a0 GOTO", missionAdvance(run, def) == EV_NONE && run.step == 1);
    check("M1 a1 TALK->JOIN", missionAdvance(run, def) == EV_MARCO_JOIN && run.step == 2);
    check("M1 a2 GOTO car", missionAdvance(run, def) == EV_NONE && run.step == 3 && run.active);
    check("M1 a3 fin", missionAdvance(run, def) == EV_NONE && run.step == 4 && !run.active);
  }

  // --- Lint d'authoring : deux DEPLACEMENTS consecutifs au meme POI = redondant ---
  {
    // Aller au point A puis au MEME point A en voiture : a proscrire.
    static const Objective bad[] = {
      { OBJ_GOTO,      0, 0, 12, false, EV_NONE, "La Casse", "va" },
      { OBJ_ENTER_CAR, 0, 0,  0, false, EV_NONE, "La Casse", "embarque" },
    };
    MissionDef defBad = { "bad", bad, 2 };
    check("lint detecte deplacement redondant (meme POI)", missionHasRedundantTravel(defBad));

    // Caisse au point A puis PNJ au point B : lieux differents -> OK.
    static const Objective good[] = {
      { OBJ_ENTER_CAR, 0, 0,  0, false, EV_NONE, "La Casse",  "embarque" },
      { OBJ_GOTO,      0, 0, 16, true,  EV_NONE, "Les Quais", "livre" },
    };
    MissionDef defGood = { "good", good, 2 };
    check("lint OK lieux differents", !missionHasRedundantTravel(defGood));

    // Arriver puis combattre au meme endroit (GOTO X -> BEAT X) : autorise.
    static const Objective arrive[] = {
      { OBJ_GOTO, 0, 0, 16, false, EV_NONE, "Chantier", "va" },
      { OBJ_BEAT, 0, 0,  0, false, EV_NONE, "Chantier", "tabasse", nullptr, 0, 0, 3 },
    };
    MissionDef defArrive = { "arrive", arrive, 2 };
    check("lint autorise arriver-puis-agir", !missionHasRedundantTravel(defArrive));
  }

  // --- Echec selectif : vehicule SPECIFIQUE detruit (missionCarLossFail) ---
  {
    static const Objective objs[] = {
      { OBJ_GOTO, 0, 0, 16, true, EV_NONE, "Quais", "livre" },
    };
    MissionDef def   = { "M7", objs, 1, 350, true, true };   // failOnCarLoss = true
    MissionDef defNo = { "X",  objs, 1, 100, false, false }; // failOnCarLoss = false
    MissionState s = {}; s.missionCarLost = true;            // detruite, pas (encore) broyee
    check("car loss -> fail (flag on)",        missionCarLossFail(def,   s));
    check("car loss -> pas de fail (flag off)", !missionCarLossFail(defNo, s));
    MissionState s2 = {}; s2.missionCarLost = false;
    check("car intacte -> pas de fail",        !missionCarLossFail(def, s2));
    MissionState s3 = {}; s3.missionCarLost = true; s3.crushDone = true;  // broyage VOLONTAIRE (M16)
    check("broyage volontaire -> pas de fail", !missionCarLossFail(def, s3));
  }

  // --- Echec selectif : PNJ allie REQUIS tue (missionAllyDeathFail) ---
  {
    static const Objective objs[] = {
      { OBJ_BEAT, 0, 0, 0, false, EV_NONE, "Garage", "defends" },
    };
    MissionDef def   = { "M8", objs, 1, 350, true, false, true };  // failOnAllyDeath = true
    MissionDef defNo = { "X",  objs, 1, 100, false, false, false };
    MissionState s = {}; s.allyDead = true;
    check("ally mort -> fail (flag on)",        missionAllyDeathFail(def,   s));
    check("ally mort -> pas de fail (flag off)", !missionAllyDeathFail(defNo, s));
    MissionState s2 = {}; s2.allyDead = false;
    check("ally vivant -> pas de fail",         !missionAllyDeathFail(def, s2));
  }

  // --- Sols des PNJ de mission : fuite/poursuite vs pose ---
  {
    uint8_t one[1];
    struct { uint8_t id; bool walk, stand; const char *what; } T[] = {
      { 0,  true,  true,  "herbe" },       { 1,  true,  false, "route_h" },
      { 2,  true,  false, "route_v" },     { 3,  true,  false, "carrefour" },
      { 4,  true,  true,  "trottoir" },    { 5,  false, false, "eau" },
      { 6,  false, false, "immeuble" },    { 13, false, false, "porte" },
      { 20, false, false, "conteneur" },   { 29, true,  true,  "sable" },
      { 30, true,  true,  "quai" },        { 31, true,  true,  "sol de casse" },
      { 32, false, false, "cloture" },     { 35, true,  true,  "sol de chantier" },
    };
    for (unsigned i = 0; i < sizeof(T) / sizeof(T[0]); i++) {
      one[0] = T[i].id;
      if (missionFleeWalkable(one, 1, 1, 0, 0) != T[i].walk) { printf("FAIL franchissable PNJ : %s\n", T[i].what); failures++; }
      if (missionStandable(one, 1, 1, 0, 0) != T[i].stand) { printf("FAIL sol de pose PNJ : %s\n", T[i].what); failures++; }
    }
    check("hors carte : ni franchissable ni tenable",
          !missionFleeWalkable(one, 1, 1, 1, 0) && !missionStandable(one, 1, 1, 0, -1));
    // Un garde pose sur un quai (30) rejoint le joueur en restant sur le quai.
    uint8_t q[5] = { 30, 30, 30, 30, 5 };          // quai x4 puis eau
    float x = 4, y = 4; uint8_t dir = DIR_E; int tgx = 4, tgy = 4; uint32_t rng = 99;
    for (int i = 0; i < 60; i++) missionChaseStep(q, 5, 1, x, y, dir, tgx, tgy, 1.0f, 28, 4, rng);
    check("poursuite sur le quai : avance vers le joueur", x > 16.0f);
    check("poursuite sur le quai : n'entre pas dans l'eau", x < 32.0f);
  }

  if (failures == 0) { printf("OK : LOS, fuite, poursuite, objectifs, enchainement, fleche HUD, sols PNJ valides\n"); return 0; }
  printf("%d echec(s)\n", failures);
  return 1;
}
