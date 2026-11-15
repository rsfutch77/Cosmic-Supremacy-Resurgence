# Fast Simulator for AI Training

A standalone turn simulator that runs many times faster than the original client. Training
runs in the simulator; a few games per policy are evaluated on the real client.

The simulator does not need to be byte-exact. It needs the rules that decide who dominates
to be close enough that a policy trained on it still wins on the real client.

---

## 1. Shape

- **Headless core**, Python first. Fidelity is the hard part, and the existing parsers,
  stat tables and `merge_orders.market_total` are already Python. Hot loops move to NumPy or
  a compiled module once a profile says where the time goes.
- **Starts from a blob.** Every client capture and every archived tick is a starting
  state, so the simulator never needs its own galaxy generator.
- **One observation and action interface for both backends.** The policy reads the same
  observation from simulator state and from a client blob, and emits the same orders. The
  client backend turns those orders into what `duel.py` or the referee already applies.
- **Optional viewer**, a small local page that draws the map, planets and fleets from
  simulator state, for checking a run by eye. Not needed for training.

## 1a. Reward: indestructible dominance

**Dominance is a stronger army now and an economy that grows it faster than anyone else's,
both at once.** A civ of farmers with a large share of planets or population falls to one
bomber fleet. A huge fleet its economy cannot maintain falls to a civ that can build a
winning fleet quickly. In-game score is no guide: the engine's rebuild counts what a civ
holds (planets, people, facilities, ships, research) and battles add to it, but it does not
weigh whether any of it could be taken.

Two measures per civ, each as a share of the galaxy's total:

- **Fleet strength `S`.** Effective firepower times effective hitpoints, the manual's terms:
  firepower raised by rank and split light/heavy against the rest of the galaxy's mix,
  hitpoints raised by shields and lowered by condition. In the manual's combat each side
  takes the other's hitpoints off at its own firepower per round, so the side with the
  larger product destroys the other first. Better parts raise both factors, so a high-tech
  fleet outscores a larger low-tech one. Only the part of the fleet the civ's income can
  keep paying upkeep for counts.
- **Surge capacity `G`.** The strength the civ could add in `K` turns: its production after
  corruption, spent on the best design its research allows (most strength per production
  point), limited by the ship resources it mines or can buy, and by the upkeep its income
  can carry. `K` is about how long a rival fleet takes to arrive, so it counts only ships
  that would be ready in time.

**Dominance `D`: the civ's share of the galaxy's citizens times its security, the chance
no rival takes its people** (§5b, "D is pairwise now"). A rival must win both the orbit,
its `S` and `G` against the civ's `S` and the planet's turrets, and the ground, its soldiers
against the garrison. Being the biggest and being impenetrable both count, so a fleetless
civ behind a garrison no one can break can still be the most dominant. The first form, the
geometric mean of shares of `S` and `G`, rated such a civ near zero.

- **Terminal reward:** `D` at the horizon. An eliminated civ has `D = 0`.
- **Per-turn shaping:** potential-based on `D` (the next turn's `D` less this turn's), which
  speeds learning without changing which policy is best.
- **Reward sees everything; observation does not.** `D` is computed from full state during
  training. The policy only sees what fog allows.
- **Reported, not trained:** population share, planet share, game score, fame.

`D` is a proxy. Self-play in the simulator is the real test: a civ with a high `D` has to
actually win the wars it gets into, and a civ that reads high but loses means `D` is wrong.

## 2. Tick order

The manual's `tick` page gives the order, which the simulator follows:

1. Governors, then admirals (skipped: the policy replaces both)
2. Research
3. Planets: production, population growth, food, income
4. Ship movement
5. Combat
6. Transport admirals unload, then governors and admirals again (skipped)

The market's per-tick decay sits beside the score rebuild at `0x56D24A`.

## 3. Rules, by module

| Module | Source | Status |
|---|---|---|
| Facilities, ship parts, upkeep | Stat Tables §3 to §6, read from the client | Known |
| Production, income, food | Stat Tables, manual (`production-and-queuing`, `food-storage-size-calculation`) | Formulas in the manual; check against the oracle |
| Population growth, max population | Memory report (`Planet:104`, `Planet:144`), measured series | Max population known; growth rate to fit from the oracle |
| Corruption | Manual `corruption`: empire-wide from planet count and reputation, scaled per planet by population | Formula in the manual |
| Loyalty | Manual `loyalty-corruption`: military and Propaganda Offices raise it, conquest lowers it, rebellion below 30% | Derived from the conqueror list in `PLPR` and each citizen's origin and arrival (Memory report, `Planet:384`) |
| Reputation | Manual `combat-preconditions`, `score-reputation-and-rank` | Not an objective, but it feeds corruption (below) |
| Research | `ai_player/research.py`, manual `science-wastage` | Cost model open: re-dump the table on a released-version client |
| Market | `v0.5-market-sales`: `RSMA`, quote formula, 1,000-unit decay per tick | Solved, in `main` |
| Movement | Speed from thrust over mass (`ShipDesign:36/40`), ETA derived (`Ship:48`) | Mass term to fit |
| Colonisation | `ROUT`; the target planet changes hands two ticks after the order | Known |
| Combat | Manual `combat-overview`, `ship-vs.-ship-combat`, `planetary-defense`, `conquering-planet` | See §4 |
| Score | Stat Tables §7, battle score from the score list | Known |
| Diplomacy | War only (`Treaty` kind 3). Alliances and other treaties skipped | Enough for v1 |
| Scanning and fog | Enemy firepower, HP and troops need a scan or battle report | Needed so the policy does not train on information it lacks on the client |

**Reputation still has to be modelled, minimally.** It is not part of the reward, but
empire-wide corruption depends on it, and corruption cuts food, production, mining, research
and income on every planet. A civ that declares war and attacks first loses reputation, so a
simulator without it would overvalue aggression. The manual's rule is small: a civ loses
reputation only if it declared the war and is the aggressor, and only for the first battle.

## 4. Combat

Most of the game is not combat, so combat must not hold up the rest. Three options:

| Option | Speed in training | Fidelity | Cost |
|---|---|---|---|
| Manual formulas (firepower vs hitpoints, light/heavy split, shields, rank, condition) | Fast | Good if the manual matches the binary | Low: the manual spells out the calculation with worked examples |
| Client's Battle Calculator (`BattleCalculatorPage`) as the resolver | Unusable in the training loop: one client per machine | Exact for one round | Driving a UI page |
| Real client battles, results fed back | Same limit | Exact, including targeting order and side effects | Highest |

Proposed: implement the manual formulas, and use the Battle Calculator as the oracle for
them. It resolves a single round with no turn to tick, so it gives many cheap, exact checks.
Real-client battles check what the calculator does not cover: targeting order (unarmed ships
untouched in the July battle), reaping at condition 0, and the side effects in news, score
and population.

## 5. Validation against the client

The engine is deterministic when it loads a blob and ticks once, which is what the referee
does. Ticking many turns in one session (`duel.py`) is not reproducible after a battle, so
the oracle always uses load, tick once, capture.

- **Harness:** blob plus orders, through the client and through the simulator, compared field
  by field per module, with a tolerance on each.
- **Inputs:** the tick archive first, then targeted fixtures for each rule.
- **Scoreboard:** per module, the share of fields within tolerance, so it is clear which rule
  is wrong and when a module is good enough.
- Only one client runs per machine, so oracle runs are batched overnight.
- **Content version:** the tick archive and the test fixtures carry 99999, which selects
  the unreleased stat tables. The oracle stamps 565 into a blob before the client ticks
  it, so both sides use the released tables the simulator carries.

## 5a. Code

`sim/` at the repository root. Tests are standalone scripts in `sim/tests`, collected by
`conftest.py` like `server/tests`.

- `sim/tables.py`: the component and facility tables for the released content version,
  as data. `test_tables.py` checks them against the stat tables document.
- `sim/state.py`: the galaxy state. A design derives units, hitpoints, firepower, thrust,
  space, cost, upkeep and resources from its parts.
- `sim/load.py`: a blob into that state, through the `server/dev_tools` readers.
  `python -m sim.load <blob>` prints a summary. Every one of the 263 blobs on disk loads
  with nothing unread, at about 0.1 s for a two-civ galaxy and 0.5 s for 547 planets.
- `sim/tick.py`: one turn: planets, research, movement, combat, then the activity flag.
  `copy_first=False` ticks in place for the training loop.
- `sim/economy.py`: the planet step: food, corruption and loyalty, births, recruitment and
  training, production and builds, mining, science, income and upkeep (§5b).
- `sim/research.py`: completion, costs and the walk toward a goal, with the technology table.
- `sim/movement.py`: routes, arrival, scouting and colonisation.
- `sim/combat.py`: battles at hostile planets and repair at shipyards.
- `sim/traits.py`: a civ's engine traits, its custom-civ values plus research grants.
- `sim/orders.py`: the actions a civ may take, refused where the client's screens refuse
  them: jobs, facility, ship, Wealth, hurry, research, recruit, crew, move, colonise, scout,
  trade, war and design.
- `sim/reward.py`: dominance `D` (§1a).
- `sim/env.py`: `reset` and `step` for training, with a fog-limited observation.
- `sim/baseline.py`: a scripted civ to train against and to smoke-test with.
- `sim/warlike.py`: the baseline plus a fleet and an invasion on a chosen turn, for
  checking the reward against who actually wins.
- `sim/viewer.py`: `python -m sim.viewer <blob> --turns N -o run.html` writes a replay page.
- `sim/traits.py`: all 46 engine traits by name, from `client/dev_tools/ejbo_annotations.json`.
- `sim/renown.py`: score, reputation and crew experience from battles.
- `sim/fog.py`: what each civ has seen, refreshed as the client refreshes `EXSY`.
- `sim/scans.py`: scans built at a Central Defense Agency and spent for reports.
- `sim/oracle.py`: the harness of §5. `archive` pairs referee inputs one turn apart,
  `capture` ticks a blob on the client, chained with `--chain`, and `score` compares the
  simulator's tick with the engine's per module. The corpus is `sim/corpus/`, kept out of
  git. A capture takes about 10 s, and ticking the same blob twice gave byte-identical
  output.

**What a tick changes**, from 29 archive pairs (`score --null`, November 2026): the share
of fields an unchanged galaxy still matches after one engine tick.

| Module | Fields | Unchanged | Most moved |
|---|---|---|---|
| economy | 968 | 80.6% | food 89, credits 58, metal 21, progress 10 |
| growth | 352 | 68.8% | population history 85, citizens 19, crew 3, military 3 |
| research | 102 | 100% | |
| market | 145 | 100% | |
| movement | 340 | 86.2% | position 25, route progress 14, orbit 5, order 3 |
| colonisation | 4870 | 99.9% | owner 6 |
| combat | 170 | 96.5% | ship gone 3 |
| orders | 657 | 94.5% | jobs 20, builds 7 (players' orders between the pair) |

Food, credits and population are where the first rules pay. No research completed and no
market trade happened across these pairs, so they cannot test those modules; captured pairs
from a longer game will.

A design's `SDPR` holds six part lists, each a `u32` count then `u32` part ids: chassis,
scanners, engines, weapons, modules, shields. The sixth has been empty in all 1,081
designs on disk.

## 5b. Rules measured

**Food, corruption and births** match every owned planet in the 29 archive pairs exactly,
26 distinct planet-turns (November 2026). `R` rounds half away from zero.

```
farmer yield  y = b + R(25 × farms × b / 100), then y + R(food trait × y / 100)
                  b the planet's base food rate, PLPR+4; food trait CVTR index 2
gross         farmers × y
corruption    empire = 100 × atan(planets × 0.025) / (π/2) × (1.5^((rep − 25) / 25) − 1)
              planet = empire × min(1, pop / (0.75 × max pop)), a negative percent
              max pop = (space + R(space × space bonus / 100) − lost space) // 10
after corr    c = gross − R(gross × −planet / 100)
inactivity    p = (turn + 1 − 72 − last active turn) / 2 percent, from SERV
food made     c − R(c × p / 100)
store         + food made − 10 × pop
birth         a full store makes a farmer and carries the excess
store size    40 + 40 × floor((n − 1)^1.5), n the average of the population history
              entries since the last birth, rounded up (Reconstruction Report, the
              settled block)
recruitment   share = trunc(surplus × rate / 100) leaves the civilian store; the military
              store gets share less the inactivity cut at the full rate, 2p, and makes a
              soldier each time it reaches PLPR+28 (300)
```

Reputation reads as 0 for these civs, none of which has fought. The formula is the manual's
corruption page, with planets counted per civ.

Inactivity in food runs at half the tooltip's point a turn. It was fitted on the turn-42
chain, where nobody plays and the penalty starts at turn 72: 36 planet-turns from 68 to 85
match exactly. At about 20%, on the war blobs, one planet comes out 1 food high in 33 of 60
turns, a rounding step not yet found. A civ the policy plays is active every turn and never
reaches it.

Recruitment matches. The civilian store's 1 to 3 food shortfall on the turn-110 recruiting
planet was the loyalty bonus from its stationed soldiers (below). With that in, both stores
match on 67 of 72 recruiting planet-turns, and the other 5 are 1 food off on an idle civ.

**Score on the 214 captured pairs**, simulator tick against the null tick:

| Field | Null misses | Simulator misses |
|---|---|---|
| food | 704 | 89 |
| citizens | 103 | 3 |
| population history | 595 | 64 |
| military | 4 | 0 |
| jobs, a new farmer | 103 | 3 |
| credits | 427 | 75 |
| production progress | 155 | 0 |
| ship resources | 105 | 0 |
| ship positions | 164 | 6 |

The 89 food misses are the two planets above. The 6 position misses are two ships the
engine destroyed in battle at turn 110, which the simulator, having no combat yet, moves.

**Production, mining and income** match every active civ exactly, and idle civs to within a
credit or two (November 2026). They run before food, on the citizens the turn began with.

```
worker yield  y = b + R(20 × factories × b / 100) + R(50 × automated × b / 100),
                  then y + R(production trait × y / 100); b at PLPR+5, trait CVTR 3
miner yield   the same shape on the planet's ore rate, mines +40%, robo mines +100%,
                  mining trait CVTR 5; the ore type and rate sit just before ENLI
made          workers × y, less corruption, less the idle cut i = 0.9% a turn
mined         miners × yield the same way, into the civ's store of that ore
progress      + made; a facility costs (4 + (3 + k) × k) × base / 4 with k already
              built, the excess carries, and an empty queue falls to Wealth
Wealth        R(made / 4) credits instead of progress
income        10 a citizen + 50 a banker, banking centres +40% each, less corruption,
              then less 0.7 of the owner's idle percent on what is left, each rounded
credits       + income + Wealth − upkeep of the facilities held at the start of the turn,
              − each ship's design upkeep − 3 a crew member
```

The idle cuts start where food's does, 72 turns after the civ was last active. Mining pins
production's rate: one miner at rate 10 falls to 9 at 6 idle turns and to 7 at 28, and 0.9%
reproduces all 34 production steps of the idle war-blob civ where 1/110 and 1/111 do not.
Income's cut is the engine's (`0x004F0CE0`): corruption first, then 0.7 of the owner's idle
percent at `Owner+0x2C8`, which rises 1 a turn; with both rounded the credits misses fell from
386 to 47 on the corpus, where the earlier fitted 1/144 a turn in one rounding left idle civs 1
or 2 credits off. A civ the policy plays never meets either. Stationed soldiers cost nothing in any capture.

Not covered yet: ship and scan completion, queues past their first item, hurrying, and
science, none of which a chained capture exercises.

**Movement** matches every ship the engine kept, on every pair (November 2026).

```
speed         thrust / hull units, the design screen's figure; ship-speed trait CVTR 6
              as a percent, untested
route         straight legs in ROUT; each leg ends 1.02 radii off its body's centre,
              the radius at SUN and PLNT payload +20
progress      + speed each tick; the position is that far along the legs, wherever the
              ship stood before
arrival       when progress reaches the route's length the ship sits at the body's
              centre and orbits it
scout         on arrival it enters the system (EXSY) and sets out for the nearest
              system its civ has not entered, starting at progress 0 from the centre
```

A scout carries its `ROUT` with the has-orders byte at 0, which is why the loader missed it
before. The three scouts in the corpus chose four systems inside captures, and each was the
nearest one their civ had not entered. The Single Player scout's first target was set before
turn 0 and is not the nearest.

A finished move leaves the ship in orbit of its target with no order. A finished colonise
order founds the colony in the same tick (below). A ship's `ROUT` holds two leg lists: the
route still to fly, which progress runs along, and the path already flown. A fleet's ships
share one order and move at the slowest member's speed.

Speed is thrust over units, raised by the civ's ship-speed trait as a percent: engine trait
18, the custom trait at `CVTR` 6 plus research grants. A +13 trait moved ships 1.13 times as
far, and +9 with Doctrine: Mobility's +20 moved them 1.29 times.

**Order-driven captures** (November 2026): 168 more engine ticks with no failures. 55 turns
of the referee archive's join galaxy, with two colonisations and a finished move. 20 turns
of the live Beta galaxy, with six civs, governors, shared production queues, ship builds
and hurries. Fixtures with ship and scan builds. Four research probes, in which each civ
held 5,000,000 research points and a deep goal, so every tick paid for one technology.

**Colonisation.** The ship lands its crew as farmers and is gone. The planet takes the
civ, an empty store sized for the crew, no facilities, Wealth, one history slot, and the
next turn as its founding.

**Research.** The research store sits 4 bytes after credits in the civ's record and grows
by the turn's science: scientists times the planet's science rate, universities +25% and
science labs +60% each, engine trait 4, corruption, and inactivity at food's half rate.
Science is banked before the topic is checked: a store of 4,706 with 407 coming in paid a
4,800 topic in the same tick. A civ finishes at most one technology a tick. The cost is
`round(800 x factor) x technologies done`, and the probes confirmed the factor of every
technology they reached, 31 of them. With a goal deeper in the tree, the topic walks the
goal's missing prerequisites, cheapest available first and the lower id on a tie, and topic
and goal both clear when the goal is done. A doctrine needs one doctrine from each tier
its list names: the probe went Mobility, then Knowledge, then Stealth. A civ whose last
`OWNR` word (`Owner:4`) is 0 gains no research at all.

**Ship builds.** A ship costs its design's production, plus, for a design with a colony
module, 100 for every planet and colony ship the civ has, less one. That fits four builds
exactly and one at 100 over. Resources are charged when the build is ordered, not when it
finishes. A finished ship appears in orbit with no crew, full condition and no order, under
the next object id, and the planet falls to Wealth with the excess. Its upkeep starts the
next tick. A ship build's design is the payload of the `SHIP` section that ends `PROD`,
whose length varies with its queue links. Hurrying costs 4 credits per point left and fixes
progress at the cost, so the item finishes the next tick with that tick's production carried
over: the Beta governor's three hurries charged exactly 1,660, 852 and 1,228.

**Facilities a planet finishes work from the next tick**: food, mining and upkeep use the
facilities the turn began with.

**Stationed soldiers.** Each costs 3 credits a turn, as a crew member does. A soldier's
experience is the 16-bit float in bytes 1 and 2 of its record. It grows 0.1 a turn, doubled
by a Military Camp and again by an Academy, up to 2^4 or 2^6. Rank is 1 at 2 experience and
doubles from there. Soldiers raise a loyal planet's output by the manual's formula: with `n`
soldiers, each counting 1 + 0.2 x rank, the effective number is
`n x (0.2 + 0.8 / (1 + 0.0005 n^2)) / 2`. That gives a bonus of 10% x effective /
population, added to the planet's corruption. Four soldiers on 24 farmers gave the 20 food
the engine made beyond the simulator's earlier figure, and the war blobs' recruitment
mismatch was this bonus.

**Combat.** The manual's mechanics, checked against the one battle in the corpus. Each side
fires a hundredth of its firepower in each of 100 sub-rounds. Light fire hits light ships
first and heavy ships at half effect, and heavy fire the reverse. A planet's turrets fire
with the defenders. Unarmed ships, which includes bombers and ships short of crew, are hit
last. Bombs wear down the planet's defence hitpoints. The defenders killed the armed
fighter in its 8th sub-round, and its 0.4 a sub-round took 3.2 off a 42-unit defender,
leaving 0.9238, as the engine had it. The simulator aims at one target at a time, weakest
first, where the engine spreads fire at random. A light ship at its own shipyard mends 15%
a turn, from the tick after the battle. Rank adds 10% firepower per rank of the crew's
mean experience.

**Governors** move jobs and set builds at the end of a tick, after production. They are
policy, which the agent replaces, so their choices show up as `orders` misses.

**Score on all 411 pairs**, simulator against no change at all:

| Module | Fields | No change | Simulator |
|---|---|---|---|
| economy | 15,482 | 77.4% | 98.6% |
| growth | 9,708 | 76.9% | 96.1% |
| research | 5,164 | 83.1% | 98.4% |
| movement | 7,888 | 83.2% | 99.8% |
| colonisation | 100,179 | 100.0% | 100.0% |
| combat | 3,944 | 98.7% | 99.8% |
| orders | 11,394 | 95.6% | 99.1% |

What remains, by cause:
- **Population history:** none since 14 November 2026 (497 before). The history's counter
  spans the entries since the birth before last, the current window and the one before, not
  the filled slots. Each tick's push drops the entry just past the counter, or in a birth's
  tick the previous window's last when there is one, and leaves the slots beyond as they
  were; a birth restarts the counter at the closing window's length plus 1. Fitted on all 494
  misses, which the simulator's drop of the last slot made (`economy.push_history`).
- **Credits:** 144 misses, all idle civs, 1 to 3 credits each.
- **Research points:** 84 misses, idle-civ rounding and doctrine science effects.
- **Food:** 55 misses, idle-civ rounding.
- **Jobs and builds:** governor choices.

A simulated tick takes about 11 ms on a 547-planet galaxy and 3 ms on the Single Player
galaxy when it copies the galaxy first, and about 0.3 ms on the Single Player galaxy in
place, as the training loop runs it. The engine's tick through the client takes about 10 s.

**Conquest**, from the manual, with no capture to check it. A planet whose defence
hitpoints are bombed to nothing loses its turrets and shield generators. Once no defending
ship is left in orbit (an unmanned one still counts), the soldiers aboard ships with a Troop
Bay land, everyone beyond the crew the ship needs to fly. Pilots of other ships never land:
the ship components page says a Troop Bay "allows you to conquer hostile planets" and seats
5 troopers, and a Large Pilot Cabin seats 4 more crew, who only raise the ship's rank. Each soldier has 1 health and 2 firepower, and each rank adds 10% health and 20%
firepower. Bunkers and fortresses add 100% and 200% for the best-ranked soldiers. The
defenders shoot first in each of five sub-rounds, and the winning troops stay as the
planet's soldiers.

**First check of the reward** (`sim/warlike.py` against the baseline on the Single Player
galaxy, 16 games of 400 turns, about 5 s in all). An eight-ship fleet bombed out a colony's
turret and landed 8 troopers. Against the 21 soldiers the baseline's 10% recruitment had
stationed there, the landing failed. With no garrison, the same attack took the planet at
turn 213. In both games D rated the attacker far above the defender, 0.698 against 0.003.
So **D as defined ignores troops and garrisons, which decide conquests**: a civ with
soldiers on every planet is harder to destroy than its fleet suggests, and a fleet without
troop capacity cannot take anything. The baseline also builds warships it never crews, and
those count for nothing in `S` although they must be destroyed before a landing.

**Ground strength in D** (November 2026). D is now the geometric mean of three shares:
fleet strength `S`, ground strength `T` (soldiers' firepower times health, on planets and
aboard troop ships, by the ground combat rules) and surge `G`. Ten games with troop ships:
landings took ungarrisoned colonies three times in four and failed against 10% recruitment
every time, and an attacker without troopers took nothing. **D still rated the attacker near
0.78 and the defender near 0.008 in every game**, because a defender with no crewed fleet
has a share of `S` near zero, and a geometric mean multiplies that into everything. D
measures standing across the galaxy; whether a given attack succeeds is a pairwise question
of troops against garrison that shares do not answer.

**D is pairwise now** (14 November 2026, Robert's choice). Dominance can be being the
biggest civ and being impenetrable, so a civ with no fleet and no shipyard behind a huge
garrison can still be the best civ. Each civ's D is its share of the galaxy's citizens
times its security, normalised so the civs' D sum to 1. Security is the chance no rival
takes its people: for each rival and each of the civ's planets, weighted by citizens, the
rival's `S` plus `G` against the civ's `S` plus the planet's turrets and shields (firepower
times hitpoints) for the orbit, times the rival's `T` against the planet's garrison for the
ground, each as the attacker's share of the two. `T` attacks only for a civ with a Troop
Bay design. Planetary defence counts in the defence, not in `S`. On the Single Player
galaxy at turn 200, an armed attacker against a fleetless civ with turrets and 200 soldiers
on each planet reads 0.41 to the fortress's 0.59, and against the same civ stripped of
soldiers and turrets 1.0 to 0. The M2 sweep's 2,380 games (RL Training Plan) agree with it
far more often than with the geometric mean: the civ with the higher D at the midgame ends
ahead in 89% of games (63% before), 89% of peaceful ones (52%), 90% with a war (81%) and 97%
where a homeworld fell (95%), and the rank correlation with the margin is +0.79 (+0.31).
Part of the peaceful agreement is built in, since D now counts citizens and a peaceful
game's margin is the citizens' share.

**Traits.** The client's trait list named all 46 engine traits by offset
(`client/dev_tools/ejbo_annotations.json`), and `sim/traits.py` applies each where its name
says. The custom-civ traits are engine traits 0 to 9 in order, so ship speed is engine 6 for
every ship, and engine 18 is light ships only. Measured: science wastage is trait 39, and
Doctrine: Knowledge's -7 turned the probe's 40 science into 43. A golden age adds 50 to the
food, production, science and mining traits, and the probe's 40 science became 64 (40 x 1.5
x 1.07). The golden age's turns left are the `u32` at `CVTR` payload `+12`, which read 99,
98, 97 on the turns after the doctrine.

**Doctrine probes** (November 2026, `sim/probes.py`). There were 29 engine ticks in three
galaxies, eight civs, and every one of the 23 doctrines was taken at least once, one a tick,
each paid from a 5,000,000-point store. Two captures advanced two turns in one tick and are
skipped by the oracle. Findings:

- **A doctrine shapes the tick it is bought in.** Doctrine: Trade's +4 a citizen paid 32
  credits that tick, its +5% food added 10, Stronghold's +2 a citizen paid 16, Habitat's +7%
  food added 10, and Metallurgy's +50 metal arrived at once. Science, though, is banked
  before the topic is paid. So the tick runs science, then research, then the rest of the
  planet step.
- **Trait 32 is a flat amount**: Doctrine: Elite's +1 makes a stationed soldier cost 4 credits
  a turn instead of 3. A civ with 2 soldiers paid exactly 2 more.
- **Training speed is trait 31 as a percent**, nothing else: Elite's +70 trained at 0.34 a
  turn with a Military Camp (0.2 x 1.7) and Police State's +50 more at 0.44. Trait 9 left
  training alone: the client's trait list names it ground-combat strength (below).
- **Ship units (trait 11) set speed**: Lightweight's -25 units moved a Colony Ship a third
  faster, exactly the engine's 5.085 more a turn.
- With those, the ten doctrines of the Single Player probe and the six of the Beta probe's
  cleanest civ match the engine on every field on every tick. In the governor-free q7 probe
  only the idle civ's known 1 to 5 credits of rounding remains. One Beta civ holding Elite,
  Juggernaut and Lightweight stays 1 to 3 credits high, which fits Elite's +1 also reaching
  its 3 crew members. The other Beta civ that holds Elite has a crewed ship too and does not
  fit that. It is small enough to leave.
- **No dark age follows a golden age.** A golden age staged at 2 turns left counted 2, 1, 0
  and stayed at 0; science fell from 635 a turn to 430, and the simulator with no penalty
  matched the engine for the four turns after. No technology grants trait 44.

**Every doctrine trait is applied.** The client's string table holds the trait list in
trait order, each with its tooltip, which names the traits the offsets left unclear: 9 is
the ground-combat strength of troops and stationed soldiers, 33 the food to recruit a
soldier, 16 and 20 hull space, 45 anonymous scanning. Each is applied as its tooltip says:

| trait | doctrines | applied |
|---|---|---|
| 9 ground strength % | Stronghold -5, Elite +20, Bio-Armor +10 | health and fire of every soldier in `combat.ground_side` |
| 16 hull space %, 20 battleship hull space % | Versatility +5, Invisibility +25 and -50, Titan +25 | `orders.hull_space`, added like the speed traits |
| 33 recruitment food % | Colonization -15 | a soldier costs 300 food, 255 at -15, which every corpus planet shows |
| 38 planet space % | Stronghold +10, Habitat +20 | already in the facility rules' space bonus |
| 42 market price % | Trade +50 | already in the server's market quote |
| 45 anonymous scanning | Intelligence | a spotted scan never names the scanner |

The reward uses the same trait-adjusted firepower, hitpoints, ship cost and upkeep as
combat and the economy, so a doctrine that strengthens a fleet raises D as well.

The probes did not exercise, because no battle, build or loyalty change happened while a
doctrine was held: firepower, hitpoints, shields, cloaking, scanner range, hull space,
ground strength, building, scan and ship cost modifiers, repair and the loyalty traits.
These follow their tooltips.

**Loyalty of conquered planets**, from the manual. A conquered planet's people stay loyal
to their old ruler in proportion to how long it held them, up to 100 turns. Loyalty grows 1
point a turn plus 10% of the planet's effective soldiers per citizen, and a citizen born
there is wholly loyal. A resisting planet loses its shortfall below 100% from its output,
and below 30% for more than three turns it may rebel back. Propaganda offices raise a loyal
planet's output 10% for 10 citizens each.

**Loyalty is derived, and loaded.** The client keeps a list of each planet's rulers with an
influence apiece, carried in `PLPR` between `PROD` and `ENLI` and read by
`merge_orders.influence_of`; the ruler's own grows by the gain above each tick and every other
loses it. A citizen's loyalty is 100 less every other ruler's influence, in full on a citizen
there before that rule, by the share of the rule it lived through on one born during it, and
halved on a citizen of another origin; a planet's is the mean
(`economy.planet_loyalty`). `sim/load.py` sets each planet's loyalty, rulers and rebellion
counter from the save; `capture_live_invade` moves all three (Memory Reconstruction Report,
"Loyalty is derived from the conqueror list"). The simulator still steps one loyalty figure
per planet, which matches the client when every citizen predates the old ruler, and starts a
conquest from the turns the old ruler held it rather than its influence.

**Score, reputation and crew experience**, from the manual. Crew experience is measured:
the turn-110 battle's defending fighters gained 1.847 each, 2 x 545 / 590, which is every kind
of firepower the enemy had over every kind its own side had, its turret included, and the
unarmed colony ship's crew gained nothing. Score and reputation follow the manual's page.

**Reputation raises or lowers corruption**, the manual's formula, in the engine and the
simulator alike. The engine's corruption function (`0x0053A0D0`, content version 150 and
up) reads an empire reputation float at `Owner:32`, then scales the result by
`corruption_multiplier` / 100 and caps a bonus at 50%. The tick's score rebuild adds a
pending float at `Owner:36` into `Owner:32` and clears it. The client computes battle
reputation (`0x00518480`): a defender that destroyed an attacking ship gained exactly the
manual's 5 x log2 of the attacker's score over 80% of its own (12.759, 13.522), the ratio
clamped to 0.1..10; an attacker loses 0.48 of that figure and gains it in full, which three
probes at other score ratios confirmed (`capture_rep3*`). Only battle captures move it, which is
why every corruption fit so far matches reputation 0. The earlier probe (`capture_rep*`) moved the per-relation records through `0x534D50`, which is
the bio-bomb loyalty penalty (`KNPL` +26, 99 both ways in `capture_rep+100`), and so changed
nothing on planets with no citizen of the other civ's origin. A live probe wrote GoodGuy's
`Owner:32` as +100 and -100 before two ticks (`capture_rep2*`): the save carries it in
`OWPR`, 27 bytes past the second research field, a reload reads it back, and the simulator,
which now loads it, matches the engine's research to 2 points and its food and production
exactly. Credits seemed to move only 0.62 times as far as the simulator's; that civ was idle,
and with income's idle step as the engine takes it the simulator matches its credits exactly at
+100 and -100 over the two ticks (+456 and +254). The
simulator loads score and reputation from the save and matches every reputation the
engine produced. The score ratio divides by 80% of one's own score, so attacking a civ of
one's own size gains about 1.6 reputation (5 x log2 1.25), and only attacking a civ under
80% of one's own score loses it, at 0.48 of the manual's rate. The reward
counts income and surge production after corruption, so a reputation gain shows up in `D`
through the economy rather than as a term of its own.

**Bio-bombing**, from the manual, with no capture to check it. A ship with Bio Bombs takes
a bio-bomb order for a number of runs and sets a turn, inferred as order kind 6 (the order
injector lists 1 to 5 and 7). Each set kills 20 a turn, soldiers first, and soldiers in
bunkers and fortresses are killed 1 in 2 and 1 in 3 as often. Each set blights 5 space, which
recovers 1 a turn, and costs the bomber 0.1 reputation. It also turns the victim's former
people on the bomber's planets 1 loyalty point against it. Bio-bombing comes after
conventional bombing, and invasions wait while any bio-bombing ship is in orbit.

**Fog** (measured on `EXSY`). A civ's row for a system is refreshed every turn it owns a
planet there, and every turn a planet of the system is within the scanner range of one of
its ships: the scout's 30-unit scanner refreshed a system from a planet 19.3 away and not
from 32.6 away. Otherwise the row keeps the turn and the owners and populations it last
saw. A civ whose `Owner:4` is 0 keeps its rows frozen unless it is the civ the client plays
as, read from `GLOB`; its research freezes either way. Scored as the `fog` module on all
pairs, 99.6%. Ships are seen within scanner range, cloaked ones at 40% of it, from the
manual.

**Scans**, from the manual. They're built at a Central Defense Agency for 3,500 to 20,000
production and kept in stock. A planetary scan shows facilities, production, jobs and
soldiers. A technology scan shows research. Military, route and fleet scans show ships. A
system scan gives 8 turns of sight. A scan is spotted half the time, and half of those the
target learns who sent it. Which research unlocks which scan id is the technology table's;
which id is which scan is inferred beyond route (2) and fleet (3).

**Pre-training checks** (November 2026). Four checks before training, each with pairs in the
corpus:

- **Exploit sweep** (`sim/tests/test_exploits.py`, 37 checks). Random legal orders for every
  civ for 100 to 120 turns in three galaxies, and targeted round trips, look for anything an
  agent could gain for nothing. Market round trips, Wealth against hurry, switching work,
  boarding and landing, and orders on other civs' assets are all clean. It found and the
  simulator now closes: growth past a planet's space, debt written off while a remote
  fleet stays, ships flying without their minimum crew, a hurried facility locking its
  planet, a re-ordered ship charged twice, hurry ignoring cost traits, and one Military Camp
  counted where each adds 20%.
- **Unpaid upkeep** (8 staged ticks of the q7 galaxy, `capture_upkeep*`). The engine never
  lets credits go negative. A civ that would end the turn in debt loses a ship orbiting its
  own planet, whose crew lands as soldiers, its costliest facility, which returns about a
  twentieth of its cost (70 for a Military Camp, 29 for a Light Turret), and soldiers. The
  engine sometimes retires about 20 more soldiers than the debt needs; the simulator
  retires only what it must. Credits land within a few of the engine's otherwise.
- **Free-running drift** (51 turns of the q7 galaxy, `capture_rollout_q7*`). The simulator
  ran from turn 112 to 163 without being reset to the engine. One civ stayed exact on
  population, food, science, facilities and research and 18 credits off over the run. The
  other matched population, planets, facilities, soldiers and research completion turn for
  turn, science 31 off in 6,400; its credits drift 7 a turn because the engine kept
  building Colony Ships from a repeating production queue, which the simulator skips.
- **Battles** (10 staged ticks, `capture_battle_*`, then 56 live ticks, `capture_live_*`).
  The first staging gave its destroyers 3 crew, the manual's minimum, and they neither
  fired nor moved, which first read as "idle attackers hold fire". The live probes load a
  staged save into the client and give orders through the engine's own ShipCommand and
  Ship::SetCommand, the AI player's `set_command`, the path the UI takes. What they showed:
  - The probed Destroyer needs 4 crew. With 3 it did nothing under any order, shield or
    none, and the defending corvettes did not engage it; with 4, 5, 6 and 7 it fought. The
    engine's design getter (`0x005490E0`) gives the rule: the chassis's least crew plus the
    crew range times 0.8 times the share of hull space the parts fill, truncated, with a
    Colony Module or Troop Bay needing 2 at least. The Destroyer's parts fill 43% of 650,
    so 3 + trunc(4 x 0.8 x 0.43) = 4.
  - A planet's defence and its owner's ships always fire at hostile ships in orbit, and
    bombs always fall.
  - An attacking ship fires when it holds an Attack or Conquer order, arrived this tick, or
    faces an armed defending ship. Idle frigates and a destroyer placed in orbit killed both
    armed corvettes and the colony ship in one tick. Once nothing armed was left, idle
    destroyers sat under turret fire for three ticks and never touched the colony ship. A
    trooper's Conquer order did not make its escorts fire.
  - Arriving alone shoots armed ships only. Under an order, or against armed defenders,
    unarmed ships are shot too.
  - In open space there is no battle without an Attack order, as the manual says. With one,
    aimed at a gunboat, two frigates destroyed four gunboats in two ticks.
  - An Attack or Conquer order given to a ship already in that orbit is gone after one tick.
  - Troops land only from a ship that arrives under a Conquer order, with the defence at
    nothing and no hostile ship in orbit. Troopers sitting in a cleared orbit with a Conquer
    order never landed. Two arriving troopers with 6 and 4 aboard landed 6 and kept 2 each,
    the design's minimum crew, 2 for a Troop Bay. 6 soldiers at rank 0 against 3 at rank 1 left 5, which
    fits both sides firing at once, not defenders first (that leaves 4). The 5 gained 0.5
    experience, the defenders' count over their own. The Military Camp was lost with the
    planet, and so was a staged Military Academy (`capture_live_academy_*`).
  - The turret passed over troopers holding a Conquer order to shoot an idle armed frigate:
    unarmed ships taking no part are shot last.
  - A ship inside a planet's radius but not in orbit is shot by the planet's defence alone
    and does not fire: an idle Destroyer 0.8 from a planet of radius 1.6 lost 0.435 a tick,
    the turret's fire to the unit, while the armed corvettes in orbit took and gave nothing,
    and Destroyers at 2.4 and 4.8 were left alone (`capture_live_radius_*`).
  - Shields: corvettes with a Magneto Shield in the sixth part list (`list6`) fought in
    every probe; their losses fit within the engine's random spread.
  Experience counts only the ships taking part, bombs included, which matched 5.73 and 0.70
  exactly in the first staging. Bombing kills about one citizen per 250 of defence damage;
  the live probes land within one citizen of that, 3 killed where the simulator kills 2 or
  4. Scored on the live pairs, 53 of 64 match every ship, crew and planet field; the rest
  differ by the engine's random spread of fire, by that one citizen or one soldier, and in
  which of two inert Destroyers the defence shot first.

The scripted warlike opponent stalls in the Single Player galaxy, both before and after
these changes: the baseline's job choice starves its homeworld from turn 195, and with no
soldiers to crew them its ships never fill. It is a probe, not a training opponent.

## 6. Open items

- [ ] Stamp a content version below 639 into served blobs (Stat Tables §8.1), so the
      simulator and the client use the same released tables. A server task, not the
      simulator's: the shipped `SinglePlayerGalaxy.dat` reads 565 and every client capture in
      `sim/corpus` reads 565, but the 29 pairs archived from served multiplayer turns in
      September read 99999, and nothing in `server/` or `release/` stamps a blob. Handed to
      the v0.7 release work on 14 November 2026; not the simulator's to fix
- [x] Settle the research cost model: the probes confirmed `round(800 x factor) x done`
      for every one of 31 technologies, so the AI player's table holds at 565
- [x] Add ground strength to D (§5b, "Ground strength in D")
- [x] Decide how D combines its parts: pairwise attack and defence against each rival,
      citizens' share times security (§5b, "D is pairwise now")
- [ ] Repeat the D check with a learned policy
- [x] Choose `K` from measured fleet travel times between rival homeworlds: 35 turns, the
      median trip of the scripted roles' warships from a home to the nearest rival home at
      turns 150 and 250 (quartiles 22 and 57; 17 and 37 on the Single Player galaxy)
- [x] Decide whether planetary defence counts toward `S`, and at what weight: not in `S`,
      which measures what can attack; turrets and shields count in full in the defence
      every rival's orbit attack faces (§5b, "D is pairwise now")
- [x] Find what the engine does when a civ cannot pay upkeep (§5b, "Pre-training checks")
- [x] Set a speed target: a 300-turn training game in 2 s at the median on one core, roles
      included, and a tick within 5 ms on galaxies of up to 250 planets (`sim/bench.py`).
      Measured 1.4 s and 4.2 ms, from 3.3 s and 21.5 ms, once designs cache their sums,
      research traits are cached by the completed list, scanners stacked in one orbit count
      once, and training games skip the observation and D the environment would build each
      turn. The scripted roles now take twice the tick's time
- [x] Build the blob loader for the simulator's state subset: `GLOB`, owners, planets,
      ships and fleets, designs, treaties
- [x] Confirm the `SHPR` tail `f32` is condition: a ship damaged at turn 110 read 0.9238
- [x] Confirm the sixth `SDPR` part list is shields: `list6` carried the live probes'
      Magneto Shields
- [x] Locate the research store: 4 bytes after credits in the civ's record
- [x] Locate score and the +10-a-planet-a-turn accumulator in the blob: score is `Owner:28`,
      in `OWPR` 11 bytes past the second research field, and the loader reads it; it is
      itself the accumulator, with `Owner:24` moving by the same amount each turn
      (Memory Reconstruction Report, "`Owner:24` is not TurnX10")
- [x] Step score's growth each turn, from the tick's score rebuild (`0x52DFE0`): decoded
      from `Owner::ComputeScore` (`0x53E890`) and stepped by `renown.score_rebuild`. Score
      is three stored accumulators, one gaining 10 a turn for each planet held, plus terms
      read from the state at the rebuild: 1000 a planet, 10 a citizen, 10 a soldier on a
      planet or aboard a ship, a tenth of each facility's and ship part's cost, and half a
      tenth of each completed technology's cost. A civ whose `Owner:4` is 0 is skipped.
      The decoded terms give 1,326 of 1,471 civ-turns in the corpus exactly, and the
      simulator's tick 92% of score fields, the rest battles and the next item
- [x] 54 civ-turns of the archived multiplayer galaxy, re-ticked at content version 565, gain
      20 more than the decoded terms, while the same turns served at 99999 do not: the
      other two stored accumulators (`Owner+0x44`, `+0x48`) have writers not yet traced.
      Not pursued (Robert, 14 November 2026): one galaxy's captures, and score feeds only
      the battle-reputation ratio
- [x] Build the oracle harness and scoreboard (§5)
- [x] Capture clean pairs on the client: 214 pairs, from the 35 distinct referee inputs, an
      80-turn chain, four war blobs and the Single Player start, none failed
- [x] Capture a game with research completing: the four probes and the Beta galaxy
- [x] Market trades as an order, priced by `merge_orders.market_total`; the referee settles
      them between ticks, so the engine tick has no market rule to capture
- [x] Find the inactivity rounding step: the engine's planet outputs (food `0x004F0800`,
      production `0x004F0960`, income `0x004F0CE0`) each take the owner's idle percent
      (`Owner+0x2C8`, 1 a turn) times their own share, 0.5 for food, a 32-bit 0.9 for
      production and mining, 0.7 for income, the whole of it for recruitment, keep the percent
      and its share of the amount as 32-bit floats, and round half away from zero, after
      corruption taken the same way. `economy.percent_cut` does so
- [x] The idle recruiting planets still 1 food short come from corruption, not the idle step:
      in two worked cases the engine's corruption must be under 1.69% and 1.16% where the
      simulator has 1.70% and 1.18%, on idle civs. The rest of the 42 food misses are the
      conquered planet's store size (population history) and doctrine captures. Not pursued
      (Robert, 14 November 2026): accurate enough, and a played civ is never idle
- [x] Food, corruption, inactivity, births, the store size and recruitment (§5b)
- [x] Production, mining, income and upkeep (§5b)
- [x] Science, ship completion and hurrying (§5b)
- [x] Scans (§5b), with the scan ids beyond route and fleet inferred
- [x] Queues past their first item: not modelled (Robert, 14 November 2026). The agent sets
      builds each turn in the simulator and will on the client too
- [x] Doctrine and golden-age effects on science (§5b, "Traits")
- [x] Probe every doctrine (§5b, "Doctrine probes")
- [x] Probe the doctrine traits a quiet galaxy does not exercise: battles for firepower,
      hitpoints, shields and cloaking, builds for the cost modifiers, a conquest for loyalty.
      `python -m sim.probes sim/corpus --traits --run-game` ticked five probes on 14 November
      2026 (11 pairs, `capture_traits_*`): the staged battle, invasion and rollout captures
      with doctrine paths written in as completed (`probes.grant`). A referee tick runs these
      galaxies two turns; `sim/trait_check.py` scores them, 97 to 99.8% of fields matching.
      - **Battle traits agree within the engine's random targeting.** The undoctrined battle
        already misses a ship's condition by 0.024. Against it, Stealth (+40% fire, -15%
        heavy, +10% hitpoints) moved the engine's damaged ship by -0.325 and the simulator's
        by -0.318, Lightweight (-25% units, +25% hitpoints, +25% fire) -0.225 and -0.214;
        Dreadnought +0.047 and +0.017, which one random battle cannot attribute
      - **Colonization halves the colony surcharge, not the module.** The cost function
        (`0x00548245`) applies trait 14 to the parts, and `0x00516470` applies trait 23 to the
        stored surcharge alone; `economy.ship_cost` now does both, and both colony builds
        land to the point (76 and 115 carried)
      - Score misses are the probe's own: writing techs in leaves the saved score stale
  - [x] Ground strength: with Elite (+20) and Stronghold (-5) the engine kept 6 of 6 landed
        troops against 3 soldiers and the simulator 5. The engine applies trait 9 as the
        simulator does (`0x00530DB0`), so the likelier cause is the engine's random fire in
        ground rounds where the simulator strikes the weakest first; one sample. Close enough
        for the simulator, not probed further (Robert, 15 November 2026)
  - [x] Crew experience in a battle's second tick runs about twice the engine's, with no
        doctrine too (`capture_battle_heavy_t0124`). Three rules, from the corpus's 23 crew
        experience misses (15 November 2026):
      - A side gains experience only when it destroyed something, a ship or the planet's
        whole defence: under Dreadnought the bomber lived through the first tick and the
        defenders gained nothing, where undoctrined it died and they gained 5.73
      - Bombs take part only while the planet has a defence left to bomb: the second tick's
        bomber, killed with nothing to bomb, gave its killers nothing
      - A ship's rank is its crew's mean experience, not the total over the crew it needs:
        heavy ships of 4 to 7 crew at 8 each fired at rank 3 (`capture_live_mix*`), so a
        Large Pilot Cabin's extra crew do not raise it as the manual says
      - Each crew member's experience is stored as a half float rounded toward zero
      - None of 2,934 crewed ships in 597 pairs now misses by more than 0.01, from 23; the
        oracle's crew experience misses fall from 17 to 7 and condition from 27 to 26. Left:
        Lightweight's defenders count about 1 firepower more in the engine than the
        simulator's 123.75 a ship, 0.2% of their gain
- [x] Find what trait 9 does: ground-combat strength, from the client's trait list
- [x] Apply every doctrine trait (§5b, "Every doctrine trait is applied")
- [x] Colony ship surcharge: the manual gives the fitted formula,
      `(planets + colony ships - 1) x 100`; one build of five came out 100 over
- [x] Find income's exact idle step: the engine's planet income (`0x004F0CE0`) takes corruption,
      then 0.7 of the owner's idle percent (`Owner+0x2C8`, 1 a turn) on what is left, each
      rounded; credits misses on the corpus fell from 386 to 47 (§5b)
- [x] Read reputation from the relation records (`KNPL` +0x10) into the loader: the reputation
      corruption reads is `Owner:32`, which the loader reads; the relation record's word is the
      bio-bomb loyalty penalty, `KNPL` +26, and the loader applies it to loyalty
- [x] Research module (§5b)
- [x] Movement: speed, routes, arrival and the scout's next system (§5b)
- [x] Finished move and colonise orders, and colonisation (§5b)
- [x] Combat from the manual, checked against the corpus's one battle (§5b)
- [x] Battles with heavy ships, ranked crews, bombing, open space and a conquest force
      (§5b, "Pre-training checks")
- [x] A ground battle on the client (§5b, "Pre-training checks", Battles)
- [x] Shields in a captured battle, through `list6`
- [x] The attacker's reputation rule: 0.48 of the manual's loss, a gain in full
      (Memory Reconstruction Report, "Find the attacker's reputation rule")
- [x] A loaded galaxy does not say which pairs have had their first scoring battle: it does,
      in each civ's `KNPL` record of the other. The byte at `+19` is set in the tick of the
      civ's first battle against it, on the side that scored, and stays set; the loader fills
      `fought` from it and `declared` from `+16`. Reputation misses on the corpus fell from 11
      to 4, now that the oracle scores reputation. `+17` counts up and `+24` starts at 149 and
      falls a turn at a time; neither is named yet
- [x] A set `Owner:32` moves corruption and survives a save (§5b, reputation)
- [x] Find how the engine's income takes corruption: as everything else does. The 0.62 came
      from the idle step, since the civ in `capture_rep2*` is idle; with the engine's step the
      simulator matches its credits exactly at reputation +100 and -100
- [x] The min-crew rule on Cruiser and Battleship designs: the engine's getter gave 4, 5, 7
      and 5, 7, 10 for empty, half and full hulls, as the simulator does
- [x] A ship inside a planet's radius but not in orbit is shot by the defence alone
- [x] Conquest destroys the Military Academy, as it does the Camp
- [x] Fix the warlike opponent's starving homeworld, if it is kept as a probe: not kept. The
      fixed war strategies of `sim/sweep.py` replaced it as an opponent (RL Training Plan,
      M2), and it scores the same as the baseline there
- [x] Loyalty from stationed soldiers, their training and upkeep (§5b)
- [x] Reputation, score and crew experience (§5b)
- [x] Conquered planets' loyalty and rebellion (§5b), with the rebellion chance invented
- [x] Find a planet's loyalty in the save, on a conquered planet: derived from the conqueror
      list in `PLPR`, loaded (§5b, "Loyalty is derived, and loaded")
- [x] Step the conqueror list in the simulator instead of one loyalty figure: a conquest
      appends the new ruler at 0 and the old keeps its influence, and citizens born during a
      rule feel only their share of it. Each citizen is now (job, origin, turn arrived),
      kept through births, colonisation, job changes, drafting and conquest, which no
      longer rewrites the origin. Each tick the ruler's influence grows by the gain (1 plus
      10% of the effective soldiers per citizen), to 100, and every other ruler's falls by
      it, to 0 (`economy.step_rulers`); a conquest or rebellion closes the ruler's span and
      opens the next (`hand_over`); loyalty is the mean over the citizens, the ruler's
      bio-bomb penalty taken off a citizen of the victim's origin (`refresh_loyalty`). The
      oracle now scores loyalty, and it matches across the corpus, the eight conquest ticks
      included. The rebellion chance stays invented
- [x] Fog to the client's rules (§5b)
- [x] Bio-bombs (§5b), from the manual
- [x] Facilities lost to blighted space, read off the client. Bio-bombing adds its blight to
      the planet's lost space (one word, `PlanetProperties+0x14`, capped at the planet's
      space), and usable space is the planet's space plus the space bonus less that word
      (`0x004F1140`). After a bombing (`0x004F6DE0`) and when a planet changes hands (from
      the rebellion code `0x004F9970` and one other), `0x004F5DF0` destroys one facility at a
      time, of a type drawn with `rand()` from all the types the planet holds, bunkers and
      fortresses included (`0x004F5C40`), while the facilities need more space than is
      usable. `economy.lose_facilities` does so after bio-bombing, conquest and rebellion,
      with a repeatable draw rather than the client's, and `orders.free_space` counts blight
- [x] Observation and action interface on the simulator (`sim/env.py`, `sim/orders.py`)
- [ ] The client backend of the same interface: actions to `merge_orders` submissions.
      Deferred until training is done and proven (Robert, 14 November 2026)
- [x] Viewer page for checking a run by eye (`sim/viewer.py`)
- [x] Recruitment cap: 20% plus 20% for each Military Camp, the client's tooltip
- [x] Retiring soldiers and cease-fire and peace treaties (`orders.retire`, `propose`,
      `accept`, `decline`): a cease-fire only at war, binding 20 turns, a peace 50, both
      setting the pair's stance, and war refused while either binds, as the referee refuses it
      (`merge_orders`); the client warns of a reputation penalty instead. Which soldiers
      retire is not documented, so the least experienced go
- [x] Drafting citizens into soldiers for credits (`orders.draft`), read off the client: the
      cost (`0x00516060`) is 105 a soldier plus 5 for every soldier the civ then holds, on its
      planets and as crew aboard its ships, counting those drafted before it, so drafting n
      with M held costs the sum of 105 + 5 x (M + i) for i below n; no trait enters. The
      draft dialog (`0x00425120`) refuses when the civ's credits fall short
- [ ] First real-client evaluation of a sim-trained policy
