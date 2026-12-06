# Training a Cosmic Supremacy Player

How a learned player is trained in the fast simulator (`sim/`) and judged on the real client.
Section 6 carries over what the General Staff AI project (gsbp; its `REPORT.md` and
`RESULTS.md`) learned training its general.

---

## 1. Shape: a learned strategist over scripted roles

Robert chose the hybrid on 14 November 2026. A learned **strategist** sets goals every few
turns. Scripted **roles** turn those goals into orders each turn. Roles are replaced by learned
ones one at a time, once the strategist trains well over the scripted ones.

The alternatives, and why not first:

- **One policy for every order** (gsbp's learned general, scaled up). It can learn trade-offs
  across the economy and the fleet with nothing designed in between, but CS games run 200 turns
  or more against Antietam's 20 to 30, and gsbp's policy already drifted on the smaller problem.
- **A learned role for every job from the start.** Several levels learning at once each chase a
  moving target, and every role needs its own reward. gsbp's "share" credit showed how a wrong
  one teaches the wrong thing.

The hybrid's cost: the scripted roles cap how well the player can do until they are replaced,
and the goals set the limit of what the strategist can express.

## 2. Fairness

- The strategist and every role read only what the client shows the civ: its own empire, the
  systems it has looked at as they were then, contacts in scanner range, and its scan reports
  (`sim/env.py` `observe`, `sim/fog.py`).
- **A coach may see everything; the player may not** (gsbp's rule 4). The coach values a turn
  from the full state, for training only. Nothing it reads reaches the strategist or a role.
- Orders go through `sim/orders.py`, which checks them the way the client's screens do.

## 3. The strategist's goals

The strategist chooses every `STRATEGY_EVERY` turns. Each choice is a head that scores its
options, gsbp's way: one small network scores each option's feature row, and the option is
drawn from the softmax while training and taken greedily in play.

| Head | Options |
|---|---|
| Posture | expand, grow, arm, defend, balanced |
| Research line | economy, weapons, hulls, defence, intel |
| War | stay at peace, or declare war on one known rival |
| Fleet mission | guard home, or attack one known enemy planet |

- **Posture** sets what planets build and how citizens work. Expand builds colony ships, grow
  builds farms, factories and science, arm builds warships, defend builds turrets and soldiers.
- **Research line** picks the cheapest technology in that line that unlocks something, and the
  research step walks its prerequisites.
- **War** can end in a cease-fire or a peace (`orders.propose`, `accept`), but no head offers
  one yet, so a war the strategist declares lasts the game.
- **Fleet mission** targets come from the planets the civ has seen, with what it saw then.

Doctrines are left out of the first goal set: each excludes others, so the choice needs a head
of its own.

## 4. The scripted roles

| Role | Orders |
|---|---|
| Steward | citizens' jobs, recruitment, facility builds |
| Settler | colony ships: build, crew, pick a target, colonise |
| Scientist | the research goal in the chosen line |
| Shipwright | designs from researched parts: a warship, a bomber, a trooper and a colony ship |
| Admiral | warship, bomber and trooper builds, crews, a picket scout at the target, the wave's launch, and the landing |

The admiral learns about a target the way a player does: a scout parked in the target's system
counts the ships in orbit, and the battle reports in the civ's news (`combat._report`, the
client's News tab fields) give each side's firepower and hitpoints, its losses, and what is left
of the planet's defence. It pulls back from an orbit it is losing to a stronger fleet or to
turrets it cannot bomb, and keeps troopers in the target's system until a report shows the
defence down.

Both the wave and the landing weigh a quick, risky attack against waiting for numbers that may
never come:

- **The wave** leaves at 1.5 times the ships last seen at the target (and the square root of
  its firepower times hitpoints over the most a report has shown there). It leaves at 1.2 times
  when the last 20 turns' trend would not reach 1.5 within another 20.
- **The garrison** is estimated for the turn the troops land: from a planetary scan's count,
  growing at the rate seen between two scans, or with one scan at its average since first seen
  owned, no faster than its farmers could feed at full recruitment. With no scan it grows 0.1
  soldiers a turn of the game, and a failed landing raises it to the fewest soldiers that would
  have beaten the troops sent. `combat.invade`'s rules turn it into troops needed, bunkers and
  fortresses included.
- **The landing** goes in with 1.5 times the troops needed, or 0.8 times when the troopers on
  the way would leave worse odds by the time they arrive.
- **Scans:** once Advanced Scanning is researched, the admiral builds a Central Defense Agency on
  its biggest planet without a shipyard and keeps a planetary scan in stock. It scans the target
  once, again 10 turns later to measure the growth, and every 10 turns while it holds the orbit.

`sim/baseline.py` and `sim/warlike.py` were the starting points. Unlike the baseline, every role
works from what the civ can see. The baseline is a weak opponent: it never builds colony ships,
so it holds 2 or 3 planets for the whole game.

What the roles found about the game:

- **Births and soldiers both come from surplus food.** The store a birth needs grows with the
  population, so the farmers' margin over what the planet eats is the main growth lever, and an
  army needs farms as much as a growing empire does.
- **Soldiers board only at the planet they stand on**, so warships rally at the main shipyard.
- **Troops land only while the planet's defence is at nothing and no defending ship survives**
  (`combat.fight`). Only bomb weapons hurt the defence, and it repairs at once when the
  attackers leave, but once it falls to nothing its turrets and shield generators are gone, so
  troopers can follow the bombers in as long as the orbit is held.
- **Waves used to go in blind.** Without a picket the admiral saw a median of 1 ship at the
  target and sent 6 to 14 against 16 to 29 defenders; without bombers its warships died to
  turrets in an empty orbit, and troopers that arrived without bombers could not land even on
  a planet with no soldiers.
- **A conquered planet starts at 100 loyalty less the turns its old owner held it**, so a
  homeworld starts at 0. Below 30 for more than 3 turns it may rebel back each turn, and only
  soldiers raise it quickly: 8 on 20 citizens lost BadGuy's homeworld again within 40 turns.
- **Parts that need a resource the civ holds none of make ships it cannot build.** Quantum
  Fields brought crystal parts to a civ with no crystal and stopped every shipyard, so the
  shipwright uses only parts the civ holds twice the resources for.
- [x] **Debt throws away ships, facilities and soldiers.** A civ below 0 credits loses a ship
  orbiting its own planet, then its costliest facility, then soldiers, then ships anywhere
  (`economy.pay_debt`, the client's rule from the upkeep probes). `planet_builds` starts ships
  and recruits soldiers with no check on the upkeep they add. Per game on the held-out suites,
  client and drawn:

  | Player | Games in debt | Ships lost to debt | Facilities | Soldiers | Citizens starved | Citizens lost to rivals |
  |---|---|---|---|---|---|---|
  | `m7_s0` best | 24 and 58 of 100 | 2.4 and 2.6 | 1.7 and 2.4 | 25 and 67 | 0.4 and 0.7 | 2.1 and 6.0 |
  | `m7_s1` best | 59 and 92 | 8.5 and 24.9 | 6.5 and 12.3 | 91 and 260 | 0.5 and 0.3 | 4.5 and 2.6 |
  | Yardstick | 39 and 80 | 10.3 and 40.2 | 3.8 and 15.7 | 45 and 185 | 0.3 and 0.3 | 20.2 and 14.5 |

  Soldiers lost to debt include the crews of ships scrapped at home, which land first. The
  reward sees debt only through a weaker fleet and economy, and a loss term every decision
  shares cannot point at the build that caused it, so the fix belongs in `planet_builds`:
  start no ship or soldier whose upkeep the income cannot carry. Starvation costs under a
  citizen a game and needs nothing.
  On debt turns `m7_s1` best spends a median 3,004 credits a turn on facilities and 755 on its
  fleet, mostly in the grow posture; the yardstick 360 and 2,483, all in arm. So the check
  covers both: `Player.spare_credits` is the income less the upkeep of facilities, soldiers,
  fleet and whatever is being built, plus the credits in hand over `DEBT_HORIZON` (50) turns,
  as the empire screen shows them. Warships, bombers, troopers and facilities whose upkeep
  is more than that are not started (a planet makes wealth instead), and no planet recruits
  while it is below 0 (`upkeep_check`). The income part matches the credits' real change to
  a median 0, within 10 on 90% of turns. A/B, one civ with the check against the same game
  without, 100 client-built and 100 drawn games of 600 turns:

  | A civ against | Margin difference, client | Drawn | Debt turns a game without, client and drawn |
  |---|---|---|---|
  | Yardstick, itself | -0.020 (se 0.022) | +0.043 (0.017) | 7.6 and 24.9 |
  | Yardstick, mixed field | +0.009 (0.020) | +0.032 (0.010) | 6.5 and 17.4 |
  | `m7_s1` best, mixed field | +0.009 (0.014) | +0.001 (0.009) | 15.0 and 17.9 |

  With the check no civ goes into debt in any of the 600 games, where without it `m7_s1`
  loses 18 and 31 ships, 14 and 17 facilities and 185 and 278 soldiers a game. The margin
  holds or rises; the yardstick ends with 3 to 5% more citizens on drawn galaxies

## 5. Learning

- **Reward:** the final margin (`sweep.outcome`) at the end of the game, with dominance D
  (`sim/reward.py`) as potential-based shaping each strategist step. An eliminated civ has
  D = 0. The margin is the civ's share of the citizens against an even split: -1 with none,
  0 even, +1 with all. Robert, 18 November 2026: a lost homeworld matters less than the
  quality of every planet lost, and population is the simple measure. So a homeworld counts
  only by its citizens, and citizens lost to war, starvation or rebellion all lower the
  margin alike. Until then a lost homeworld scored -1 outright and each rival homeworld held
  moved the margin toward +1; margins from earlier runs and assessments used that rule.
  No term charges for ships lost: a fight is paid by what it wins (Rewards that went wrong).
  Threat in D is the chance a rival at war takes citizens within 100 turns, calibrated on
  played games (section 8). `--reward` trains on an aggressor or survival reward instead
- **The coach:** a critic over full-state numbers per civ (shares of S, T and G, planets,
  population, research, the turn's share of the horizon), fitted to TD(lambda) returns.
  Advantages are GAE on its values.
- **Updates:** PPO with a clipped ratio and an entropy bonus, numpy only, as gsbp's trainer.
- **Opponents:** the baseline, the warlike bot and a league of the strategist's past copies.
- **Galaxies:** drawn by `sim/galaxies.py` from the Single Player galaxy: 2 to 4 civs in 10
  to 48 systems, each system resampled with its planets as the client generated them, laid
  out at the source's density, and homes in random systems at least 250 apart. Every civ
  starts with a copy of the source's homeworld, ships and design. Training plays drawn
  galaxies only, from the m7 runs on (a tenth were the Single Player galaxy before). Robert:
  galaxies will mostly be random, and even a Single Player bot should not be fit to that
  galaxy. Its assessment suites now test a map training never played. Judging uses 60 drawn galaxies whose seeds
  training never draws. The client's own generator (`release/launcher.py`
  `generate_galaxy`) needs the shared game client and builds one default-size galaxy at a
  time, so it is not used here.
- **Judging:** many seeds per match. gsbp's 4-seed evaluations moved by 0.15 between
  checkpoints and could not pick a model.
- **Curriculum (staged training):** asked by the Chain of Command session, 15 November 2026.
  Staging the task, easy skills first, answers exploration under sparse reward. Here the
  scripted roles already carry the low-level skills (movement, crewing, waves, landings),
  the reward is shaped each strategist step by dominance, and a 300-turn game costs about 2
  seconds on a core. So a task ladder would mostly add hand-authored stages and promotion
  suites for little gain. Where staging does fit:
  - the opponents, not the task: training wins pass 95% against the fixed field by iteration
    100, so the league of past copies and harder field types (M4) is the curriculum this
    plan needs
  - narrow skills the strategist must choose many decisions before they pay, such as the
    scan techs in section 8: give them early in training, then take them away
  - galaxy size, 2 civs before 4, if 4-civ games learn slowly

  If stages are used, the Chain of Command session's rules apply: promote on a frozen
  per-stage suite (`sim/assess.py`'s, not training reward), mix earlier stages back in from
  the midpoint against forgetting, and keep shaping small

Python 3.14 has numpy (2.3.5); the server venv the tests use does not. Training runs on 3.14
once the simulator is checked on it.

## 6. What gsbp taught

gsbp trained a general for a Civil War battle game by PPO in its own simulator, over 23
milestones. Its learned general beat every scripted opponent across ten scenarios. These are
the lessons that carry to a 300-turn strategy game.

### A ladder of player types

gsbp measured every general against the same fixed set of types, each answering a different
question. The CS equivalents:

| gsbp type | What it showed | CS equivalent |
|---|---|---|
| passive side | the control: does acting beat doing nothing | the turtle, `defend/defence`: turrets, bunkers and soldiers, never a fleet or a war |
| rush | the dumbest aggression; a learner must beat it from both seats | `arm/weapons war`: warships from turn 0, war on the first rival seen |
| heuristic general | the hand-written yardstick | the 35 fixed strategies and `YARDSTICK` (`expand/hulls > war@120`) |
| league of past copies | keeps self-play from forgetting | `LEAGUE_*` in `sim/learn.py` |
| Claude playing from a briefing | a strong, costly hint, about $90 a seed across 8 maps | not built; only worth it for a few seats once a model is good |
| MATE, the game's own AI | the real-client opponent | the client's AI player (`client/dev_tools/ai_player`), if it can play a whole game |

- **Every type stays in training.** gsbp dropped the rush from training to save games and its
  next model lost its win against the rush. A type left out is a type the learner stops beating.
- **Judge on the hard matches, chosen before the run.** gsbp's "hard" score was Red against the
  general and Blue against the passive side, the two seats a learner found hardest. The CS
  equivalent would be BadGuy's seat against the yardstick, and both seats against a turtling
  civ.
- **A passive defender was the learner's blind spot.** It attacked into units that only stood
  and fired, and lost 9 of 10. The CS learner should be judged against a civ that never
  attacks and simply turtles behind turrets and garrisons, which pairwise D can rate highly.

### Tools worth building first

gsbp's tools did more for its results than any network change. Each has a CS counterpart to
build or extend:

- **A matrix:** every type against every type, both seats, many galaxies, one table
  (`sim/sweep.py` is most of this).
- **A judge with fresh seeds:** a fixed set of seeds training never draws, scoring margin, wins
  and losses separately (`learn.judge`). gsbp picked checkpoints on a 4-seed in-run evaluation
  that moved by 0.15 between checkpoints. Its fix was to judge each run's best and final model
  afterwards on 10 to 20 fresh seeds a match, and pick on that.
- **A sweep that knows its own noise:** two runs of the base settings on different training
  seeds, whose gap is the bar any setting must clear. In gsbp the two base runs landed 0.06
  apart on the hard score, wider than most settings moved anything.
- **A live watch:** a progress bar while training and a chart that redraws as iterations land,
  with evaluation margin, training margin, wins, entropy, coach error, and KL per update.
  Entropy and KL showed gsbp's policy had stopped moving (KL 0.0002, clip never binding) long
  before the margins did.
- **A feature range check:** run the encoder over every galaxy size and flag features whose
  range differs from the training galaxies'. gsbp's victory-points and elevation features read
  4 to 5 times larger on some maps until they were made shares and capped. CS galaxies of 10 to
  48 systems and 2 to 4 civs need the same check: counts must be shares.
- **A replay check:** a model carries a version stamp of the code it plays, and its matrix
  cells are replayed after any change to that code and must match game for game. That is how
  gsbp found two simulator bugs where a game depended on what its worker process had played
  before (caches kept across scenarios, and a sight cache answering from the first point asked).
- **A report whose numbers are checked:** each stated number has a hidden check line that the
  report command verifies against the results, so the write-up cannot drift from the data.

### Sharing the machine

- **Leave a logical core free.** Three gsbp runs at 6 workers each pegged all 20 logical cores
  while Robert was working: each worker's numpy started an OpenBLAS thread per core. gsbp's fix
  was three rules. Every worker and trainer runs at below-normal priority with 1 BLAS thread
  (`background()`). A run's workers are `(cores - 1) // runs - 1` (`spare_workers`). Runs side
  by side split that budget, rather than each taking a fixed share.
- `sim/pool.py` does the same for `sim/learn.py`, `sim/assess.py`, `sim/checks.py` and
  `sim/sweep.py`.

### GPU only where it measures faster

- gsbp plays games in numpy on CPU workers, one game per process, and only the update moves.
- **The small MLP stays on the CPU** in numpy: no transfer, no framework.
- **Attention over the army** (30,000 weights) updated in 1.1 s on the GPU against 33.5 s on the
  CPU, so it trained there.
- **The LSTM's update** was faster on the CPU (0.2 to 0.5 s) than the GPU (0.5 to 1.0 s): 90
  short steps in order do not fill a GPU.
- The rule: a `DEVICE` setting of cpu, cuda or auto per network. Time one update both ways on the
  first run of any new network and keep the faster one. This machine has an RTX 4070 Ti (12 GB);
  Python 3.14 here has no PyTorch yet.

### Other machines

- **Whole runs, not shared games.** A run's games need Python 3.14, numpy and the code, and its
  results are a few hundred KB, so another machine can train whole seeds and send them back over
  the home network or the internet alike. One run's games stay on one machine: a slow link or a
  sleeping laptop holds up only its own runs, and no code is needed to deal games out.
- **Two home machines with new Core i5s.** The RTX 3060 beside one of them does nothing for the
  strategist's 32 hidden units; it suits a net the size of the Carcassonne CNN.
- **Setup.** On the main machine, `py -3.14 -m sim.machines.check --pack DIR` zips the
  committed code with m13_s0's best model and its assessment, which git leaves out. On the other
  machine: Python 3.14 with the `py` launcher, `py -3.14 -m pip install numpy==2.3.5` (the main
  machine's), unzip, and `py -3.14 -m sim.machines.check` in the unzipped folder. It replays
  m13_s0's best assessment, trains one iteration as `m14c_s0` began, compares both with
  `sim/machines/reference.json`, and writes `machine_check_<host>.json` to send back. Here
  the check takes 12 minutes: 414 s replaying, 82 s for the iteration with the machine to
  itself, 204 s judging it.
- **A machine that differs** still trains valid runs, only not the games the main machine would
  play from the same seed. Every run's checkpoints are judged again on the main machine, so the
  scores compared come from one place.
- **LAPTOP2** (Core Ultra 7 258V, 8 threads, 6 workers) passed by hand on 3 December: no
  replayed game changed, its iteration's row matched, at 0.61 times the main machine's speed.
- **Crucible** (`Working\crucible_workspace\crucible`) hands out jobs through
  `My Drive\crucible` on Google Drive, so no session has to pass messages: each worker bids
  for jobs, runs them and writes results back. The machine check waits there as
  `check-f2fb9a6`, a job each new worker runs once before it trains. Through it LAPTOP2
  passed again at 0.62 on Crucible's own Python 3.14.0, and the RTX machine
  (DESKTOP-KTID2I2, i5-13400F, 16 threads, 15.8 GB) passed at 0.80, both with no game
  changed and the iteration's row matching.
  - [x] Check the second i5 and split the next round's seeds by the measured speeds. It is
        DDT-CO-D007, an i5-9500 (6 threads, 23.8 GB), a Delta work computer: it passes at
        0.29 and runs no jobs from 6 to 18 (Crucible's `schedule.json`). `m15` went to the
        RTX machine (two seeds) and LAPTOP2 (one), 7 cores each

### Rewards that went wrong

- **Credit per unit trained out attacking.** "Share" credit judged each unit on its own losses
  against what it cost the enemy. Units that attacked and were cut up got the worst credit, so
  the army stopped fighting. Its wins fell from 25% to 0 by iteration 25, and only 26 of its
  600 judged games were decided. The CS warning: a role or reward that charges for losses
  without paying for what they bought teaches turtling. The admiral's odds rules and the
  final-margin reward exist so that fights the strategist chooses are paid for what they win.
- **A counterfactual coach collapsed exploration.** A second coach scoring each unit's options
  let entropy fall from 1.5 to 0.2. Once a unit always takes one option, there is nothing to
  compare it against. Watch entropy whenever the credit changes.
- **Paying losses each turn did not change the habit it targeted.** With team credit every
  choice in a turn shares one advantage, so the timing of a loss term cannot point at the
  order that lost the men. A reward change only helps if the credit can tell which choice caused
  it.
- **The learner exploits the simulator's generosity.** Untrained, randomly sampled play already
  beat the heuristic general on one side of Antietam, and the learned general took ground far
  faster than history did. Wherever the CS simulator is easier than the client (the open
  fidelity items in `sim/`), expect the learner to find it; M6's client games are where that
  shows.
- **The judge must count what the reward ignores.** gsbp's judge counted only victory criteria
  until a check added each match's loss margin. The verdicts held, but a judge that cannot see
  losses cannot catch a model that throws its army away. The CS judge reports citizens taken
  and lost, then homeworlds, beside the margin for the same reason.

### Noise, breadth and structure

- **Train two seeds of everything.** The spread between two training runs of the same settings
  was larger than most changes gsbp tried. One run per setting decides nothing.
- **More game seeds do not help a greedy model; more training seeds and more maps do.** In 226
  of 288 judged gsbp matches all 20 seeds ended alike. The CS simulator is deterministic, so a
  greedy strategist on one galaxy plays one game; drawn galaxies are the variety.
- **The best checkpoint beats the final one.** Every gsbp run drifted after its peak, at every
  learning rate. Keep the best on the fresh-seed judge, not the last.
- **The learning rate was too low until KL said so.** At 0.003 the policy hardly moved (KL
  0.0002 an update); 0.01 moved it (KL about 0.002, 1% clipped) and won more. A KL of 0.001 to
  0.002 and a clip share near 1% marked a policy that was still learning without thrashing.
- **Breadth paid, structure did not.** Training on seven scenarios instead of one was the step
  that won: it beat the single-scenario model on the training maps and on three held out. Memory
  features, attention and an LSTM each scored within the seed gap or below it. The larger
  networks fit the maps they trained on and did worse on held-out ones. For CS: widen the
  galaxies and opponents before growing the network, and keep held-out galaxies as the test.
- **A commander hierarchy did not pay either.** gsbp's Milestone 24 gave each division (a
  headquarters and its units) an objective for one game hour: hold, the nearest enemy, take one
  of the 3 best places, or keep the nearest held one. A division chose again when the hour ran
  out, the place it was sent to take was held, or all its units routed. Each unit's options
  also read its division's objective, which guided and did not order. Both levels trained
  together from scratch on team credit. The pair's best models averaged +0.169 hard against
  +0.142 without it, inside the seeds' gap of 0.061. The divisions chose hold 78% of the time
  (17% of the options offered), units moved toward their objective less often than the options
  allowed (10.7% against 19.4%), and on one seed the division level barely moved (KL 0.0001 an
  update).
  - [ ] Try a command structure here. A CS game runs 300 turns against Antietam's 20 to 30, so
        an objective that outlives one decision has more to carry, and the mission head
        dropping held orbits every 5 turns (section 8) is the failure it targets. The CS form:
        the mission head gives each fleet a target that holds until its turns run out, the
        planet falls or the fleet is gone, and the admiral reads it, scripted first and learned
        in M5. Judge it as gsbp did, two seeds against the flat strategist's pair, and report
        how often fleets act toward their objective. Watch the upper level's entropy and KL
        from the first iterations, since gsbp's collapsed onto hold
- **The coach paid.** A critic that sees both sides, for training only, beat the control by 0.2
  in mean margin. CS's coach already reads the full state.

### Before the next training run

- [x] Workers at below-normal priority with 1 BLAS thread, sized by gsbp's `spare_workers`
      (`sim/pool.py`; `sim/learn.py` and `sim/sweep.py` use it, `--workers` and `--runs` set it)
- [x] A training seed per run (`train RUN N --seed S`), saved with the run's settings
- [x] Two seeds of every setting compared, from the first run on. In runs `m4_*` the two
      seeds of one setting sit 0.09 to 0.14 apart on the hard score, more than the learning
      rate moved it (M3)
- [x] Judge each run's best and final model on fresh galaxies and pick on that, reporting the
      two base seeds' gap as the bar (`py -3.14 -m sim.assess RUN ... --base RUN RUN`). The
      in-run evaluation plays 60 galaxies from `JUDGE_SEED`; assessment plays 100 others
      from `ASSESS_SEED`, the Single Player galaxy from both seats, and the hard matches
- [x] A live watch: a progress bar in a terminal, and `py -3.14 -m sim.watch RUN ...` charting
      evaluation and training margin, wins, entropy, coach error, KL and the clipped share
      (`--png` for a picture)
- [x] Log KL and the clipped share per update (`curve.jsonl`). Two smoke iterations at
      `--lr 0.01` read KL 0.002 to 0.004 and 1.7% clipped, gsbp's learning range
- [x] Try a learning rate of 0.01 beside 0.003 in the first real runs. At 0.01 KL runs 0.004
      to 0.005 with 3% clipped, at 0.003 about 0.002 with 1%; entropy falls slower at 0.01.
      Its two seeds score +0.178 and +0.090 against 0.003's +0.134 and -0.005, within the
      noise bar of 0.14
- [x] The hard score (`sim/assess.py`): BadGuy's seat of the Single Player galaxy against the
      yardstick, both seats there against the turtle, and 20 drawn galaxies with every rival
      the yardstick and 20 with every rival the turtle; 43 games. The yardstick scores +0.098,
      an untrained strategist -0.124
- [x] A turtling opponent and a rush opponent in the training field: `defend/defence` and
      `arm/weapons war` were in it from M2
- [x] Feature range check across galaxy sizes and civ counts (`py -3.14 -m sim.checks
      features`). Rivals' planets, citizens and ships summed over every rival seen read up to
      3.4 in 4-civ galaxies; they now read per rival seen. Own citizens read 1.7 untrained and
      would grow past that, so they read on a log scale (400 citizens read 1). Target age stays
      flagged: rivals are seen longer ago in large galaxies, a real difference that stays in
      range
- [x] Model version stamp and a replay check (`sim.assess --replay`). A model's `.json` and its
      `.assess.json` carry a hash of the simulator code its games depend on; replaying the
      yardstick's 333 assessment games changed none
- [x] A determinism check (`py -3.14 -m sim.checks determinism`): a 300-turn game played in a
      fresh worker, after other galaxies in a reused one, and again, ends the same
- [ ] A `DEVICE` setting, used only once a network is large enough that the GPU measures faster.
      The strategist's MLP (32 hidden) updates in numpy on the CPU; nothing to move yet

## 7. Milestones

- [x] **M1. Goals and roles.** `sim/strategy.py`: the goal set, the five roles, and a check that
      each posture and research line changes play the way it says (`sim/tests/test_strategy.py`,
      12 checks). Against the baseline over 150 turns: expand settles 8 to 10 planets where arm and
      defend hold 3, arm with weapons research fields the strongest fleet, defend with defence
      research builds 13 turrets and 6 bunkers. Expanding to turn 90 and then arming at war
      destroys BadGuy's fleet and takes his homeworld at turn 293, and holds it
  - [x] Waves were sized on the ships last seen at the target, which went stale: a wave of 12
        left for 8 seen and met 19. Waves now wait for twice the most ships ever seen there
  - [x] Conquest. A wave of warships, 4 bombers and 4 troopers arrives on one turn; troops land
        the turn the defence falls; emptied troopers refill wherever soldiers stand and land
        again in fours; a taken planet below 60 loyalty gets every full trooper's soldiers
  - [x] The second landing takes 43 turns to gather while the garrison regrows from 6 to 13:
        a Shuttle trooper lands 5, and the warships' crews compete for the same soldiers.
        Robert asked for the scripted-role fixes before the m7 runs, 17 November 2026. Each
        was judged by an A/B: one civ with the change, its rivals without, all on the
        yardstick's schedule, against the same game with none (100 two-civ client-built games
        and 100 drawn ones of 2 to 4 civs, 600 turns). In 100 yardstick games, 7 of 142 landings
        failed and the next try at that planet came a median 1 turn later: the failed-landing
        estimate (section 8) fixed this. A landing margin of 1.2 for 1.5 changed 3 of the 100
        two-civ games, so the margin is not what keeps troops waiting
  - [x] An orbit held with the defence down waits a median 29 turns for its landing, with a
        median 40 troops landed and 95% of landings won. Of those waiting turns, 81% had troops
        mustered but short of the margin over the garrison estimate, which was a median 44
        where 5 stood (yardstick against yardstick, no scans). Now an orbit held
        `LANDING_PATIENCE` (10) turns lands what it has once `LANDING_FLOOR` (10) troops are
        mustered: a failed landing shows more than waiting does. A/B margin +0.104 and +0.052
        against yardstick rivals (standard errors 0.044 and 0.031), +0.052 and -0.013 against
        mixed field rivals (0.025 and 0.021); homeworlds taken 51 to 37 and 36 to 28, none
        more lost
  - [x] No scan counts the garrison, so landings are sized by attrition, not by intel. A
        planetary scan needs Advanced Scanning and a Central Defense Agency. The admiral now
        builds the agency, scans and estimates the garrison (section 4); that scans come late
        is its own item there
  - [x] Credits pile up once production runs out of things to build (40,000 by turn 150 on
        some goals): a market role could turn them into the ship resources the shipwright lacks.
        No longer: the yardstick's median credits are 1,900 to 2,800 to turn 300 and 200 by
        turn 600, and the market holds none of any resource, so a market role has nothing to buy
  - [ ] No civ ever holds the fourth or fifth ship resource, so parts that need them are never
        built: not yet traced
  - [x] Ships built at a second shipyard wait for crew there, since soldiers board only where
        they stand; recruitment does not follow the shipyards. Ships built away from the
        capital waited a median 6 turns for crew, 89 at the 90th percentile, and 15% never got
        one. Sending them to the planet with most soldiers barely helped (2,382 never crewed to
        2,295): no planet had soldiers to spare. Now no warship or bomber is started while
        `UNCREWED_MAX` (2) of that kind wait for crew: never crewed 403, the 90th percentile 14
        turns, a fifth fewer warships, the production going to facilities. A/B margin +0.042
        two-civ and -0.002 drawn (standard error 0.05); homeworlds taken 37 to 25 and 26 to 14,
        lost 30 to 25 and 13 to 8
  - [x] The first scout leaves around turn 30: the capital builds a colony ship first. It
        starts at turn 31 and flies at turn 52, since the scout design is drawn up on turn 1.
        Three openings were tried, over 40 galaxies to turn 150, and none kept:

        | Opening | Explored by 150 | First scout | First colony ship | Planets at 150 | A/B margin |
        |---|---|---|---|---|---|
        | As is | 29 | 52 | 30 | 9.06 | |
        | Scout first, full speed | 27 | 43 | 54 | 10.12 | +0.030, -0.042 |
        | Scout first, costing at most 10 turns | 25 | 18 | 43 | 8.73 | -0.015, -0.012 |
        | The same, 15 turns | 26 | 25 | 46 | 8.78 | |
        | The same, 20 turns | 26 | 35 | 49 | 9.41 | |

        The A/B margins (two-civ, drawn) are within one standard error (0.05) of none. A cheap
        first scout is slow, and on the Single Player galaxy explores 14 systems by turn 150
        against 27
- [x] **M2. Fixed-goal sweep.** `sim/sweep.py`, results in `docs/M2_Sweep.md`: 35 strategies
      (every posture and line held all game, and nine that switch to war at turn 60, 90 or 120)
      against both bots and each other, from both seats, 2,590 games of 300 turns in 4 minutes
  - **The goal set holds winners.** Expanding with hulls research and going to war at turn
        120 is best, +0.41 against the field and a rival homeworld taken in 30 of 70 games.
        No strategy that never goes to war takes a homeworld, and arm or defend held all game
        never loses one but falls behind on population
  - **The seats are not equal.** DemoPlayer (191) averages +0.31 and BadGuy (195) -0.31;
        the best strategy takes the homeworld in 19 of 34 games as 191 and 10 of 34 as 195
  - **D tracked wars, not peace.** When either side went to war, the civ with the higher D
        ended ahead in 81% of games, and 95% when a homeworld fell. When both stayed at peace
        it was a coin flip: 52% at the midgame, 43% at the end, because the margin then is the
        citizens' share and D counted no citizens. The pairwise D that replaced it
        (`sim/reward.py`: citizens' share times security against each rival) agrees in 89% of
        games at the midgame, 89% of peaceful ones and 90% with a war
  - [x] Repeat the D check with a learned policy, whose games are not the fixed strategies'.
        In 220 held-out games each of `m6_lock_s3` best and `m6_lock_s0` last, the civ with the
        higher pairwise D at turn 300 ends ahead in 65% and 71%, against 89% for the fixed
        strategies. All but 8 are at war by then. D still points the right way but is a
        weaker guide midgame in a learner's wars
  - **The warlike bot adds nothing:** every peaceful strategy scores the same against it as
        against the baseline, since it starves its own homeworld
  - [x] Decide the reward. D alone tells M3 nothing about growth in peace. Robert chose the
        final margin as the terminal reward with D as potential-based shaping
  - [x] Train from both seats, or the strategist learns the seat
  - [x] M3's opponents are the field of fixed strategies, not the two bots
- [x] **M3. A learned strategist.** `sim/learn.py` (numpy, Python 3.14): one network scores
      every option of the four goal heads every 5 turns; the coach values the full state of
      both civs; PPO with GAE, the final margin as reward and D as shaping; opponents are the
      35 fixed strategies and a league of past copies, from both seats. Run `m3a`, 150
      iterations of 72 games, 45 minutes
  - **It learns.** Judged against the 35 fixed strategies from both seats, an untrained
        strategist scores -0.05 and the best checkpoint +0.53 (iteration 139), against the
        best fixed strategy's +0.41 on the same 70 games: 60 wins to 56, rival homeworlds
        taken 39 to 30, its own lost 5 to 7
  - **Against ten opponents it never trained with, the lead shrinks:** +0.33 against the
        yardstick's +0.26 over 20 games, the same 13 wins and 10 homeworlds taken, one fewer
        lost. The gain is all in BadGuy's seat, -0.25 against -0.41; both play DemoPlayer's
        seat at +0.90
  - **What it does:** expands briefly, arms early, declares war near turn 120 from
        DemoPlayer's seat, and switches between arm and expand at nearly every decision
  - [x] The judged score swings by up to 0.25 between checkpoints, as gsbp's did, and the
        final model (+0.37, held out +0.25) is only level with the yardstick. Pick models on
        the held-out set. Runs now pick against validation opponents (section 8, m6)
  - [x] Try a falling learning rate, so late checkpoints differ less. The m7 runs fall to a
        tenth: on every suite m7's last checkpoints average within 0.08 of its picks, where
        m6's differ by up to 0.15 (section 8, m7)
  - [x] The best checkpoint was picked on the same 70 games it is reported on; the held-out
        numbers are the fair ones. Evaluation and assessment now play separate galaxies
  - [x] **The simulator is deterministic**, so the only variety is the opponent, the seat and
        the learner's own sampling: 70 distinct matchups in all. `sim/galaxies.py` now draws
        galaxies of 2 to 4 civs in 10 to 48 systems (section 5)
  - **m3a learned the Single Player galaxy by heart.** On 60 drawn galaxies it scores +0.17
        against the field to the yardstick's +0.175, and +0.03 to +0.11 against the held-out
        strategies
  - **Run `m3b`, trained on drawn galaxies,** 150 iterations, 60 minutes. Its best checkpoint
        (iteration 139) is level with the yardstick on drawn galaxies, +0.16 to +0.175 against
        the field and +0.105 to +0.113 held out, and wins more of them (59 of 60 to 52), but it
        never takes a homeworld (0 of 120 games, against the yardstick's 14). It wins on
        population share instead, and on the Single Player galaxy falls to +0.14 from m3a's
        +0.54. Its last checkpoint is worse (+0.04, held out -0.01)
  - [x] War does not pay the learner on drawn galaxies. The yardstick took a rival homeworld
        in 11 of 60 drawn games against 31 of 70 on the Single Player galaxy, and the distance
        between homes did not explain it. The scripted admiral lost fights it could not see
        coming (section 4); with the picket and battle reports it takes 15 of 60 and loses its
        own home in 1 of 60 drawn games (was 3), and 3 of 70 on the Single Player galaxy (was
        8). Against the training strategies the yardstick now scores +0.24 on drawn galaxies
        (was +0.175) and +0.46 on the Single Player galaxy (was +0.425)
  - [x] Most drawn wars still never hold the orbit (24 of 60) or hold it for under 8 turns
        (14). The yardstick goes to war at turn 120 with an expanding economy; whether an
        earlier or later war wins those is the strategist's question, not the admiral's.
        No longer: of the yardstick's 268 mission targets in 100 games of 600 turns against
        field rivals, 65% are taken, 20% held and not yet taken, 6% sent a wave that never
        held, and 9% sent none, half of them named in the last 100 turns
  - [x] Garrisons grow all game and landings were sized without knowing them. The admiral now
        estimates the garrison and lands on the estimate (section 4). With both scanning techs
        given at the start, two scans tracked BadGuy's garrison within 20% to turn 330 (25
        estimated, 31 there). Against the field the yardstick takes 13 of 60 drawn homeworlds and
        30 of 70 on the Single Player galaxy, and scores +0.22 and +0.42; against the held-out
        strategies +0.13 and +0.39 (were +0.08 and +0.22), the opponents running this admiral too
  - [ ] Scans arrive too late to matter. After 120 turns of the intel line a civ has Basic
        Scanning but not Advanced Scanning (cost 10), so no measured game used one. Researching
        intel first and going to war at 120 still does best of the variants tried (17 of 60
        drawn homeworlds, 36 of 70, +0.24 and +0.48), through Basic Scanning's scanner parts
        reaching further from the picket. Whether scans pay is now a research choice the
        strategist can learn
  - [x] Without a scan the 0.1-a-turn prior is wrong both ways: a landing waited on 30 troops
        for an estimated 29 soldiers where 44 stood, and drawn garrisons often hold under 12.
        In 13 of 60 drawn wars the defence was down and no landing went in before turn 300.
        Measured on turns a held orbit had its defence down: against the yardstick the
        estimate was a median 44 where 5 stood, over the real count 95% of the time, since its
        soldiers leave as crews; against the field's rivals a homeworld held a median 27 (90th
        percentile 64) and the estimate was under it 67% of the time. No one prior or cap fits
        both, and the admiral cannot see which it faces, so landing patience (above) stops
        trusting it after 10 turns
  - [x] The risk settings (1.5 and 1.2 for a wave, 1.5 and 0.8 for a landing) are fixed. A
        strategist head for how much risk to take would let it learn when a quick attack pays.
        Tried first as fixed levels for the yardstick against mixed field rivals: bold (1.1,
        0.9, 1.1) A/B margin -0.036 and -0.036, cautious (2.0, 1.6, 2.0) -0.010 and -0.074.
        Neither beats the present settings anywhere, so no head was added
  - [ ] What the client's battle report says of a ground battle has not been read, so the sim
        tells the attacker only how many troops it landed and whether the planet fell
  - [x] Retrain on drawn galaxies with this admiral, so the strategist learns from wars that
        go the way the forces say
  - **Runs `m4_base_s0`, `m4_base_s1` (learning rate 0.003) and `m4_lr01_s0`, `m4_lr01_s1`
        (0.01),** 150 iterations each, side by side in 2 hours 20 minutes. On the hard score
        three of the four best checkpoints beat the yardstick's +0.098: `m4_lr01_s1` +0.178,
        `m4_base_s0` +0.144 (last), `m4_lr01_s0` +0.090. `m4_base_s1` scores -0.005 and loses
        its homeworld in 28 of 100 held-out drawn games
  - [x] The learner still almost never takes a homeworld: 0 to 3 in each suite, where the
        yardstick takes 26 of 100 drawn and 30 of 70 on the Single Player galaxy. The three good
        runs win 94 to 99 of 100 drawn games on population share, so the reward pays holding on more than conquest.
        The m6 runs take 41 to 80 of 100 on the field's drawn galaxies (section 8, scouting)
  - [x] Training wins pass 95% by iteration 100 and training margin flattens at 0.17 to 0.20:
        the fixed field stops teaching. Carried by the m6 overfitting item below
  - [x] The best checkpoint, picked on the 60 evaluation galaxies, is not the best on fresh
        ones: `m4_base_s1` best scores -0.178 held out and its last -0.021. Pick on a larger
        evaluation set or average the last few checkpoints. Fixed by picking against
        validation opponents (section 8, m6)
  - [x] One setting's seeds differ by up to 0.14, so a setting needs three or more seeds, or
        more assessment games, before its effect can be read. From the m5 and m6 runs, each
        run's validation pick: seeds spread by a standard deviation of 0.10 on both held out,
        client and the hard score. At 80% power, 4 seeds a side read a difference of 0.19, 8
        read 0.14, and a difference of 0.10 needs about 15 a side. More assessment games do
        not help: the spread is between seeds. m6's lead over m5 held out (+0.41 to +0.30) is
        under that bar
  - **The films of `m4_lr01_s1` (`py -3.14 -m sim.film`) show the war going wrong late.** In its
        median drawn game it declares war on two rivals at turns 171 and 176,
        one of them holding 4 times its fleet strength, and at turns 275 and 276 sends 14 ships
        against that rival's 19 and loses all 14 for 2. In its median hard game it declares war
        on all three turtles and at turns 278 and 279 loses 14 ships to a turtle planet's
        defence with no ship there, and takes nothing
  - [x] Waves attack into stronger forces. Until a battle report from the target,
        `Player.wave_odds` counts only the ships last seen in its orbit, so a planet held by its
        defence alone reads as easy. After the turn-275 report (3 ships against 19) the next wave
        of 11 still went in; why the report did not stop it is not yet traced. The odds should
        count the planet's defence and the defender's fleet within reach.
        `Player.odds_against` replaced it: turrets, the most a report showed and the newest
        scan, with a probe before the first wave (section 8, scouting)
  - [ ] The strategist declares war on rivals it cannot beat, the strongest one or turtles
        whose planets it cannot crack, and has no way back: the war head's other option is
        declaring nothing, not peace. The war and mission heads now read `target_known` and
        `target_odds`; a peace option is still missing. The sim has cease-fire and peace
        treaties (`orders.propose`, `orders.accept`), but no scripted player answers a
        proposal, so a peace option first needs a rule for when opponents accept one
  - [x] Late attacks cost the fleet and gain nothing before turn 300: a war begun after
        turn 170 had no time to take a planet. Games are now 600 turns (section 8)
  - [x] The war strategies (`sim/sweep.py` `foe`) now wait to see a rival before declaring and
        fight the nearest one, and `outcome` scores a lost homeworld -1 outright; `docs/M2_Sweep.md`
        predated both. Regenerated with them, the admiral's battle reports and the pairwise D:
        the yardstick scores +0.42 against the field and takes 30 of 70 rival homeworlds
  - [x] It flips posture every 5 turns. That may be a real blend or noise near a tie; a cost
        for switching or a longer decision interval would tell. `m6_lock_s3` best changes
        posture at 28% of its decisions and line at 43% (`m6_lock_s2` last 37% and 54%), holding
        a posture a median 1 decision. Played stickier, keeping its posture and line unless
        another option is likelier by 0.1, it falls from +0.470 to +0.343 held out on client
        galaxies and +0.298 to +0.244 on drawn ones; by 0.3, to -0.267 and -0.081. The flips
        are a blend it uses, and it already reads its current posture and line, so no
        switching cost was added
  - [x] From BadGuy's seat it still loses on balance, and against the yardstick it declared
        war at turn 21 and lost its homeworld. The seat, not the learner: the yardstick against
        itself wins 48 of 51 client-built and Single Player games from DemoPlayer's seat
        (+0.79), 47 of 50 with BadGuy's seeded designs removed, and 27 of 50 on drawn 2-civ
        galaxies, where every civ starts as a copy of DemoPlayer. The client's generator puts
        DemoPlayer's home a mean 144 from the galaxy's centre with 30 planets within 150, and
        BadGuy's 314 out with 25. In those galaxies m6 scores +0.75 and +0.65 from DemoPlayer's
        seat and +0.19 and -0.14 from BadGuy's, against held-out rivals. Suites play both seats
- [ ] **M4. Self-play.** A league of past copies, and the 3 and 6-civ galaxies
- [ ] **M5. Learned roles.** Replace one role at a time, each with its own coach. Once the
      strategist's training stops paying, the roles stop being scripted by one of two routes
      (Robert, 22 November 2026): a curriculum that hands a role from its script to a learner
      in stages, or multi-agent training with the strategist and the roles learning together
- [ ] **M6. The real client.** The client backend of the order interface (`sim/env.py` and
      `sim/orders.py` are the simulator's side; actions become `merge_orders` submissions),
      deferred until training is done and proven (Robert, 14 November 2026); then a trained
      player's first games on the client, overnight only, as gsbp's live games were

## 8. Open questions

- [ ] How often the strategist chooses: every 5 turns to start
- [x] Whether the simulator has enough randomness for many distinct games from one galaxy:
      it has none, so `sim/galaxies.py` draws varied ones
- [ ] What the simulator's open items cost a trained player on the client: income under
      reputation, and the 11 battle pairs of 64 that do not match
  - [ ] Wormholes are not simulated, and the sim plan's checklist never listed them. The
        techs (Wormhole Controller, Artificial Wormholes) and parts (Wormhole Generator,
        Wormhole Infiltrator) are in the tables, but `sim/movement.py` has no wormhole travel
        and `sim/orders.py` no create-wormhole order (`Ship:52` type 8, the client's `CNWH`
        connects two). A strategist trained without them never learns their late-game reach
- [x] How long a game runs: 600 turns (`learn.TURNS`), 300 until the m5 runs. Robert: run
      games until most planets are occupied, far enough to see who is about to run away with
      dominance, not to the end. In 17 games of 1,200 turns (the yardstick against three strategies of the field,
      16 drawn galaxies and the Single Player galaxy), the share of planets owned:

      | Turn | 100 | 200 | 300 | 500 | 700 | 1000 | 1200 |
      |---|---|---|---|---|---|---|---|
      | Median | 10% | 16% | 20% | 27% | 27% | 36% | 41% |
      | Range | 5-18% | 8-34% | 8-52% | 8-82% | 8-100% | 8-100% | 8-100% |

      Only 6 of 17 games reach half the planets by turn 1,200, and 2 reach 80%. How full a
      galaxy gets depends on who plays: arm and defend held all game stop at about 3 planets,
      so a galaxy with such players never fills. The civ with the most citizens at turn 300
      still leads at turn 1,200 in 12 of 17 games, at turn 600 in 14, at turn 1,000 in 16;
      the leader's share of citizens grows from 0.51 at turn 300 to 0.69. A 1,200-turn game
      takes 22 seconds on one core (median), about four times a 300-turn one. The ways to end a game:
      - a fixed longer game, say 600 turns: twice the training time, and the leader then is
        the final leader in 14 of 17
      - the first of most planets owned (80%), a settled leader (its share of citizens or D
        ahead by a margin for some turns) and a cap of 800 to 1,000 turns: games end as soon as
        the outcome is plain, but a galaxy of passive players always runs to the cap
      - 300 turns with the expansion question settled first: whether the simulator's settling
        is slower than the client's has not been measured

      Robert: smaller galaxies instead, which may also make wormholes less useful late. The
      simulator does not model wormholes; the techs and parts are in its tables but nothing
      moves through one. 24 games of 600 turns at each size, the yardstick against three of
      the field on the same draws, share of planets owned (median):

      | Systems a civ | Turn 100 | 300 | 600 | Reach 50% by 600 | Turn-300 leader leads at 600 |
      |---|---|---|---|---|---|
      | 3 to 6 | 20% | 36% | 39% | 11 of 24 | 19 |
      | 4 to 8 | 16% | 28% | 31% | 5 of 24 | 15 |
      | 6 to 12 (now) | 11% | 20% | 25% | 1 of 24 | 19 |

      Smaller galaxies fill faster, but no size fills: ownership barely grows after turn 300
      at any size, because the field stops settling (arm and defend build no colony ships,
      and the war strategies switch to arm). Game time is the same at every size, 6 to 7
      seconds for 600 turns. So the size of a galaxy moves how full it gets less than who
      plays it, and the leader at turn 300 is the leader at 600 in 15 to 19 of 24 at every
      size. Training only on small galaxies would also leave the strategist unused to the
      Single Player galaxy's 16 systems a civ

      With the mission lock and the admiral's conquest fixes, the same 100 games of each
      suite at three lengths (margin; planets captured; homeworlds taken):

      | Player, suite | 300 turns | 450 | 600 |
      |---|---|---|---|
      | Yardstick, field drawn | +0.248; 34; 27 | +0.325; 95; 45 | +0.296; 119; 48 |
      | Yardstick, held out drawn | +0.070; 14; 11 | +0.091; 51; 26 | +0.029; 67; 31 |
      | Yardstick, hard | +0.066; 0; 0 | +0.047; 1; 1 | +0.018; 7; 3 |
      | `m5_probe_s0` best, field drawn | +0.250; 44; 11 | +0.355; 123; 28 | +0.440; 176; 42 |
      | `m5_probe_s0` best, held out drawn | +0.179; 48; 2 | +0.170; 119; 5 | +0.225; 162; 13 |
      | `m5_probe_s0` best, hard | +0.184; 11; 0 | +0.195; 33; 0 | +0.263; 50; 5 |

      The learner, trained on 300 turns, keeps capturing to 600; the yardstick peaks at 450
      and loses more homeworlds after (17 held out by 600). A 600-turn game takes about three
      times a 300-turn one, so a run of 150 iterations takes about 6 to 7 hours four at a
      time. 600 turns it is: the first-of rule would mostly run to its cap, since 80% of planets
      is rarely owned, and the learner's advantage shows only past 450
- [ ] How the strategist learns to scout before it attacks. Robert: a smart agent scans
      planets for turrets, or assumes there will be turrets, but it may need an incentive to
      learn that early, or it will take a long time to find. A scan needs Advanced Scanning and
      a Central Defense Agency, research that pays only many decisions later, in a war. The
      ways in, not exclusive:
      - the admiral assumes a defence where none is known, from what planets of that age
        usually hold, so waves stop going blind; scripted, and right from the first game, but
        not learned
      - the war and mission heads read a target's known defence and whether it is known, so
        the value of scans can show up in results; learned, but slow, for the reason Robert
        gives
      - a curriculum: early training gives both scanning techs at the start, as the garrison
        check did, so the strategist sees scanned wars succeed, then takes them away
      - a reward for intel, such as the first scan of each rival's planets while at war;
        fastest, but gsbp's learners exploited every generous reward, so it would need a cap
        and a schedule that removes it
      - a cost for ships lost in attacks, so blind attacks cost something at once rather than
        only in the final margin
      - Robert: the heuristic commander was taught to probe, sending an unarmed ship for a
        battle report instead of scanning (`exterminate.py` R-XTM-09); the strategist may not
        find that unled either

      The first three are built, on fast-sim:
      - The admiral counted turrets nowhere. A battle report's strength was firepower times
        the enemy ships' hitpoints, so a planet held by turrets alone read as 0 and the next
        wave went in, which is the turn-278 loss in the hard film. Every homeworld starts with
        a light turret. `Player.odds_against` now sets the turns the target's defence takes to
        kill the wave against the turns the wave takes to clear it, guns on ships and bombs on
        the defence; warships without bombers score 0 against any turret. The defence is the
        most a report there showed, the turrets of the newest planetary scan, and the ships
        last seen in orbit
      - A target with no report and no scan is handled by `UNKNOWN_DEFENCE`: `probe` (the
        default) sends the picket scout into its orbit and holds the wave until the report
        comes, `assume` takes two light turrets, `blind` takes none. After PROBE_PATIENCE turns
        without a report the probe admiral assumes the turrets. One probe a target: a report
        of any age counts as known, since the wave's own report shows what was added
      - The war and mission heads read `target_known` (the share of the target's planets
        whose defence is known) and `target_odds` (the fleet's best odds against one). Models
        from before are padded with zero weights for them and play as they did

      Measured before training, on the assessment suites (hard score; homeworlds taken on
      the field's drawn galaxies):

      | Admiral | Yardstick | m4_lr01_s1 best | m4_base_s0 last |
      |---|---|---|---|
      | Old | +0.098; 26 | +0.178; 0 | +0.144; 0 |
      | Blind | +0.116; 25 | +0.179; 0 | +0.144; 0 |
      | Assume | +0.087; 25 | +0.179; 0 | +0.144; 0 |
      | Probe, once a target | +0.066; 24 | +0.203; 1 | +0.144; 0 |

      The m4 learners barely fight, so the admiral hardly moves them. The yardstick loses some
      margin on held-out galaxies under the probe (+0.121 to +0.056), with its opponents
      using the same admiral and no longer throwing fleets at turrets.

      **Runs `m5_probe_s0` to `s3`** (four seeds, learning rate 0.01, 150 iterations, side by
      side in 2 hours 30 minutes) train with the probe admiral and the new inputs. Hard score,
      best and last checkpoints: s0 +0.204 and +0.184, s1 +0.066 and +0.094, s2 +0.061 and
      +0.150, s3 +0.111 and +0.011, against the yardstick's +0.066 under the same code. The
      best four checkpoints average +0.111, about m4's, and the seeds again spread 0.14. s3's
      last loses 25 homeworlds in 100 held-out drawn games. They take 0 to 3 homeworlds a suite,
      as m4 did. On the field's drawn galaxies they are at war in every game (s0 best from a
      median turn 131), probe in every game, know the target's defence on 80% of the turns a
      mission is live and schedule a wave in 81 to 94 of 100, yet take 0 to 2 homeworlds. The
      scouting works; turning waves into captured homeworlds does not. The curriculum and the
      intel reward are not tried, since knowing the defence is no longer what is missing
  - [x] What the learner's waves do, traced on the field's 100 drawn galaxies (`m5_probe_s0`
        best against the yardstick). Robert: any planet taken from another player tilts
        dominance, not only a homeworld, so captures count every planet:

        | | Yardstick | m5_probe_s0 best |
        |---|---|---|
        | Missions (at homeworlds) | 135 (103) | 468 (139) |
        | Turns a mission stays live, median | 180 | 15 |
        | Waves, median launch turn | 122, turn 199 | 101, turn 228 |
        | Waves that brought the defence down | 65 | 61 |
        | Landings (taken) | 38 (28) | 20 (17) |
        | Planets captured (homeworlds) | 28 (24) | 17 (2) |
        | Orbits held with the defence down | 57 | 38 |
        | ...ended by the mission changing | 0 | 25 |

        The learner aims at colonies more than homeworlds, mostly undefended ones (odds at
        launch are SURE in most waves), and its waves do take the orbit. Then the mission head,
        asked again every 5 turns, picks another target: 25 of its 38 held orbits are dropped a
        median 4 turns after they were won, with 30 troops aboard. Everything also comes late,
        holds at a median turn 264 of 300. No planetary scan was made in any game by either,
        so every garrison is the 0.1-a-turn prior, a need of about 30 troops at turn 260 where
        the garrisons held 1 to 17; the yardstick still lost 19 held orbits with a garrison of 1
        and 29 troops aboard, not yet traced
  - [x] The mission head dropped held orbits. Robert: lock some decisions in, for reasonable
        learning times. While warships or bombers are in the target's orbit, flying there or
        booked to leave (`Player.wave_out`), the mission head is not asked and the target
        stays; it is asked again once the planet falls or the fleet is gone. Not retrained:
        the m5 and m4 models play under the lock as trained. Over the eight m5 checkpoints:

        | Suite | Margin before, after | Homeworlds taken before, after | Planets captured |
        |---|---|---|---|
        | Field, drawn | +0.134, +0.145 | 3, 22 | 94 |
        | Held out, drawn | +0.069, +0.071 | 1, 5 | 140 |
        | Field, source | +0.191, +0.206 | 4, 15 | 28 |
        | Held out, source | +0.154, +0.162 | 3, 5 | 13 |
        | Hard | +0.110, +0.115 | 0, 1 | 38 |

        `m5_probe_s0` best now scores +0.245 on the field's drawn galaxies, above the
        yardstick's +0.231, and captures 39 planets there. Of its 53 held orbits none is dropped
        for another target; 26 are taken and 23 run out of game, held from a median turn 278 of
        300. Hard scores barely move (+0.204 to +0.182 for s0 best), and the homeworlds lost do
        not change
  - [x] Garrison estimates without a scan grew with the game's turn, so a colony founded at
        turn 200 read as a homeworld's garrison. Garrisons in the field's games (the
        yardstick's 100 drawn galaxies): a colony's soldiers grow with its own age, 0.1 a turn
        at the 90th percentile (14 at the median and 28 at the 90th from 200 turns old); a
        homeworld's median is 0 until turn 200, its crews having boarded ships, with a 75th
        percentile of 30. A colony's count now starts when it was first seen owned
  - [x] The yardstick lost held orbits for three reasons. Any other civ's ship in orbit,
        a third civ's troopers included, unset the hold; only the owner's ships stop a
        landing. The owner's unarmed ships, a colony ship passing, sat beside idle warships,
        which spare unarmed ships, and blocked every landing; the fleet now takes an Attack
        order while any are there. And the rule that brings a fleet home when the defence kills
        ships and nothing can bomb it fired after the defence was already down. The remaining
        losses are brief, an owner's ship passing, and troopers still flying at the end
  - [x] Assessment counts every planet taken from another player (`learn.play`'s `captured`),
        beside homeworlds taken
  - [x] 23 of `m5_probe_s0`'s held orbits ran out of game: its wars start near turn 200 and
        hold at 278. Games are now 600 turns (section 8)
  - [x] In the scripted war of `sim/tests/test_strategy.py` the probe admiral's wave left 30
        turns later than the old one's (troopers loaded slower, a butterfly of which planets
        they fetched soldiers from), its 25 troops gambled on a garrison of 19 and failed, and
        the homeworld fell at turn 380, not 241. The failed landing left 4 soldiers, but the
        estimate rose to the 25 that beat it and kept growing. A failed landing now restarts
        the count from the soldiers the same fight leaves (`ground_left`), and the homeworld
        falls at turn 314, inside the check's 330 turns again
  - With these three fixes, on the assessment suites: the yardstick +0.231 to +0.248 on the
    field's drawn galaxies with 34 planets captured (28 before), +0.056 to +0.070 held out,
    +0.217 to +0.317 on the held-out Single Player games; `m4_lr01_s1` best barely moves
  - [x] **Runs `m6_lock_s0` to `s3`** retrain with the mission lock, the three fixes and
        600-turn games (four seeds, learning rate 0.01, 150 iterations, side by side in 8 hours
        50 minutes; an iteration took 150 to 220 seconds). Assessed at 600 turns beside the m5
        checkpoints, which were trained on 300. Mean of each run's best and last checkpoints
        (eight models a row); margin, then homeworlds taken and lost a suite:

        | Suite | m6_lock | m5_probe | Yardstick |
        |---|---|---|---|
        | Field, drawn (100) | +0.461; 61, 3 | +0.280; 25, 4 | +0.296; 48, 3 |
        | Field, source (70) | +0.614; 36, 3 | +0.399; 15, 4 | +0.520; 38, 6 |
        | Held out, drawn (100) | +0.174; 27, 16 | +0.059; 8, 20 | +0.029; 31, 17 |
        | Held out, source (20) | +0.456; 7, 2 | +0.243; 4, 3 | +0.274; 9, 4 |
        | Hard (43) | +0.190; 4, 5 | +0.107; 2, 7 | +0.018; 3, 6 |

        Every m6 checkpoint beats the yardstick on the hard score. Planets captured on the
        field's drawn galaxies barely change (126 against m5's 123); what changes is that m6
        takes homeworlds. `m6_lock_s3` best is the strongest model so far: hard +0.364, won all
        43, held out drawn +0.335 with 4 homeworlds lost
  - [ ] m6 still overfits the field: +0.461 on its drawn galaxies against +0.174 held out, and
        held-out 4-civ games score -0.04 to +0.24. Seven of the eight checkpoints lose 13 to 23
        homeworlds in 100 held-out drawn games. Training wins against the fixed field reach 96
        to 100%. The league of past copies already fills 30% of opponent seats (the last 8,
        one added every 10 iterations), so M4 has to go further: a larger league, harder types,
        or opponents picked by how often they beat the learner
  - [x] Drawn galaxies resample the Single Player galaxy's systems, so the learner had never
        seen a galaxy from the client's own generator. Robert: get more random galaxies from
        the real generator. `sim/client_galaxies.py` has the TestBed client build New Game's
        galaxy (`release/launcher.py` `generate_galaxy`) against a cs_server of its own,
        about 10 seconds each, and keeps what New Game plays. 50 are in `sim/client_galaxies/`:
        32 suns and 2 civs each, as the Single Player galaxy, with 151 to 172 planets and the
        homes 66 to 323 apart (median 207). Assessment plays both seats of each, against an
        opponent drawn from the field (`field, client`) or the held-out strategies (`held out,
        client`). Training never plays them.
        The client's raw save gives the player's civ an id of 0, and the client then never
        runs its research; New Game sets one (`fix_player_civ_id`), and the sim copies the
        rule. Kept raw, every learner lost about 20 homeworlds in 100 held-out games, all in
        seat 0. The saved galaxies are New Game's, so the AI civ also has New Game's 12
        designs, where the Single Player galaxy's has 4.
        Mean of the eight checkpoints of each set; margin, then homeworlds taken and lost:

        | Suite | m6_lock | m5_probe | Yardstick |
        |---|---|---|---|
        | Field, client (100) | +0.675; 59, 2 | +0.449; 32, 3 | +0.487; 51, 4 |
        | Held out, client (100) | +0.407; 38, 12 | +0.302; 24, 13 | +0.206; 32, 14 |

        On the real generator's galaxies the held-out margin is +0.41, against +0.17 on the
        drawn ones: much of that gap is the drawn galaxies' 3 and 4-civ games, not the
        opponents. The field against held-out gap remains (+0.68 to +0.41). The best held out
        are `m6_lock_s3` best +0.521 and `m5_probe_s0` best +0.513
  - [x] Best against last is still a coin flip: `m6_lock_s3` scores +0.364 best and +0.105
        last on the hard suite, `s2` +0.073 best and +0.208 last. The hard scores of one setting
        spread from +0.073 to +0.364. Robert: single player first. Three ways to judge were
        scored on the 16 m5 and m6 checkpoints; the rank correlation of each with the
        assessment suites:

        | Judged on | Held out, client | Hard | Held out, drawn | Split-half agreement |
        |---|---|---|---|---|
        | Field, 60 drawn galaxies (before) | +0.72 | +0.51 | +0.72 | +0.86 |
        | Field, 50 client-built galaxies, both seats | +0.79 | +0.46 | +0.67 | +0.98 |
        | Validation opponents, the same 50 galaxies | +0.92 | +0.64 | +0.84 | +0.89 |

        Galaxies from the client steady the score, but beating the field does not tell
        which checkpoint beats strangers: in each m6 run best and last differ by 0.03 or
        less against the field and by up to 0.14 held out. Ten validation strategies
        (`learn.VALIDATION`), in the held-out style but neither trained with nor assessed
        on, see that difference. Picking best or last by them loses 0.04 of held-out client
        margin across the eight runs against a perfect pick, where the field on drawn
        galaxies lost 0.16. A run now judges against them on 50 client-built galaxies of its
        own (`sim/client_galaxies/judge_NN.dat`, `py -3.14 -m sim.client_galaxies 50 judge`),
        100 games every 10 iterations, and keeps every judged checkpoint (`itNNN.npz`)
  - [x] The validation and held-out strategies are scripted cousins, so part of the agreement
        is likeness. The next run's 15 checkpoints will show whether the validation pick beats
        the last checkpoint on the hard suite too. It does not, by much (m7, below)
  - [x] For the m7 runs. Robert: perfect the multiplayer training first, then adapt it for
        Single Player, perhaps as a separate agent trained there. So a run judges against the
        validation opponents on both the 50 client-built galaxies and the 60 drawn ones of 2
        to 4 civs, and scores the mean. Over the same 16 checkpoints, rank correlation:

        | Judged against validation opponents on | Held out, client | Hard | Held out, drawn |
        |---|---|---|---|
        | 50 client-built galaxies | +0.92 | +0.64 | +0.84 |
        | 60 drawn galaxies | +0.94 | +0.77 | +0.89 |
        | Both, the mean | +0.97 | +0.77 | +0.90 |

        Training's opponents gain random schedules (`learn.random_plan`): an opening posture
        and line, sometimes a second peaceful phase from turn 30 to 120, and a war from turn
        40 to 220 in 4 of 5. Half the seats outside the league get one, so the 35 fixed
        strategies cannot be learned by heart; none equals a held-out or validation schedule.
        The strategist's learning rate falls to a tenth of its start by the last iteration
        (`LR_END`), so late checkpoints differ less. Evaluation plays 160 games every 10
        iterations, where it played 60
  - **Runs `m7_s0` to `m7_s3`,** 150 iterations of 600 turns at a learning rate of 0.01
        falling to 0.001, side by side in about 9 hours. `m6_lock` was assessed again under the
        same code, since the opponents now run landing patience and the crew cap. Mean of four
        seeds, margin (standard deviation between seeds):

        | Suite | m7 best | m7 last | m6_lock best | m6_lock last | Yardstick |
        |---|---|---|---|---|---|
        | Field, drawn (100) | +0.468 (0.05) | +0.477 (0.04) | +0.425 (0.10) | +0.421 (0.06) | +0.335 |
        | Field, source (70) | +0.647 (0.05) | +0.570 (0.14) | +0.628 (0.10) | +0.569 (0.13) | +0.535 |
        | Field, client (100) | +0.645 (0.03) | +0.595 (0.09) | +0.630 (0.07) | +0.655 (0.07) | +0.538 |
        | Held out, drawn (100) | +0.247 (0.06) | +0.235 (0.08) | +0.133 (0.14) | +0.058 (0.10) | -0.002 |
        | Held out, source (20) | +0.512 (0.08) | +0.459 (0.12) | +0.346 (0.18) | +0.197 (0.20) | +0.077 |
        | Held out, client (100) | +0.427 (0.09) | +0.370 (0.04) | +0.346 (0.10) | +0.287 (0.06) | +0.106 |
        | Hard (43) | +0.327 (0.13) | +0.317 (0.08) | +0.223 (0.09) | +0.123 (0.17) | +0.029 |

        m7 leads on every held-out suite and the hard score: the picks by +0.08 to +0.17, the
        last checkpoints by +0.08 to +0.26. On the field suites the two are within 0.06. Each
        lead is one to two standard errors and under the 0.19 that four seeds read, but all
        eight point the same way. Losses count by the citizens on every planet another civ
        takes, counted the turn before it falls (`pop_lost` and `pop_taken` from `learn.play`),
        not by homeworlds. Citizens a game, lost and taken, for the four picks of each:

        | Suite | m7 lost | m7 taken | m6_lock lost | m6_lock taken | Yardstick lost | Yardstick taken |
        |---|---|---|---|---|---|---|
        | Held out, drawn | 5.5 | 22.8 | 10.1 | 18.2 | 14.5 | 23.4 |
        | Held out, source | 1.7 | 25.5 | 5.8 | 19.3 | 27.5 | 15.9 |
        | Held out, client | 4.5 | 24.2 | 7.8 | 21.4 | 20.2 | 19.7 |
        | Hard | 3.5 | 14.4 | 7.8 | 12.1 | 11.8 | 5.0 |

        m7 loses about half the citizens m6 does and takes more. The seeds overlap: `m6_lock_s3`
        loses fewer than three m7 seeds on held-out drawn galaxies. No m7 seed collapses as
        `m6_lock_s3` last does (hard -0.110). m7 is the base for the next runs
  - [x] The validation pick against the last checkpoint, over m7's 15 judged checkpoints a
        seed. The judged score ranks them with a correlation of +0.85 to held out, client and
        +0.67 to hard (60 checkpoints). The pick is the best hard checkpoint of `s0` and `s1`
        (where it is the last) and ninth of 15 in `s2` and `s3`. Against the last checkpoint it
        gains +0.130, 0, -0.041 and -0.047 on hard (mean +0.01) and +0.059, 0, -0.050 and +0.220
        held out, client (mean +0.06). With the falling rate the pick adds little on hard and
        some held out; it stays, costing only the judging
  - [ ] Hard is the yardstick and the turtle, and no validation strategy defends from the
        start; one that does may lift the pick's agreement with hard
  - **Runs `m8_s0` to `m8_s3`,** m7's settings with the citizens'-share margin and the upkeep
        check, 150 iterations in about 9 hours. m7 and `m6_lock` were assessed again under the
        same code, so every side, the scripted ones too, runs the check and every margin is the
        citizens' share. Mean of four seeds, margin (standard deviation between seeds):

        | Suite | m8 best | m8 last | m7 best | m7 last | m6_lock best | Yardstick |
        |---|---|---|---|---|---|---|
        | Field, drawn (100) | +0.467 (0.03) | +0.471 (0.02) | +0.478 (0.02) | +0.482 (0.02) | +0.470 (0.01) | +0.177 |
        | Field, source (70) | +0.682 (0.03) | +0.647 (0.06) | +0.665 (0.01) | +0.648 (0.02) | +0.651 (0.02) | +0.331 |
        | Field, client (100) | +0.612 (0.04) | +0.576 (0.06) | +0.598 (0.01) | +0.583 (0.02) | +0.596 (0.02) | +0.255 |
        | Held out, drawn (100) | +0.554 (0.03) | +0.541 (0.02) | +0.550 (0.02) | +0.557 (0.01) | +0.546 (0.02) | +0.229 |
        | Held out, source (20) | +0.698 (0.04) | +0.668 (0.06) | +0.698 (0.05) | +0.697 (0.07) | +0.691 (0.04) | +0.304 |
        | Held out, client (100) | +0.632 (0.02) | +0.610 (0.02) | +0.653 (0.04) | +0.640 (0.04) | +0.645 (0.02) | +0.192 |
        | Hard (43) | +0.575 (0.01) | +0.561 (0.02) | +0.581 (0.03) | +0.578 (0.02) | +0.588 (0.01) | +0.194 |

        The three are level: m8's picks differ from m7's by -0.021 to +0.018 and from m6's by
        -0.014 to +0.031, each within two standard errors. m6 no longer trails m7; the check and
        the new margin both changed at once, so which closed the gap is not known. The models beat
        the yardstick by about 0.3 to 0.4 everywhere. m8 plays differently for the same
        margin: it takes more and loses more. A game, four picks each:

        | Suite | m8 citizens lost, taken | m7 | m6_lock | m8 planets taken | m7 | m8 homeworld lost | m7 |
        |---|---|---|---|---|---|---|---|
        | Held out, drawn | 18.6, 34.8 | 5.8, 19.9 | 13.5, 19.3 | 1.68 | 0.96 | 0.21 | 0.10 |
        | Held out, source | 17.4, 30.7 | 3.6, 19.7 | 10.2, 22.2 | 1.40 | 0.91 | 0.23 | 0.08 |
        | Held out, client | 19.7, 31.1 | 4.2, 20.3 | 8.6, 19.0 | 1.46 | 0.98 | 0.24 | 0.07 |
        | Hard | 16.6, 19.3 | 3.9, 11.2 | 8.7, 11.2 | 0.95 | 0.54 | 0.16 | 0.06 |

        Without the homeworld term m8 risks its homeworld two to three times as often as m7
        and takes about 1.6 times the planets. m7 stays the base; m8 is its equal under the
        population rule
  - [ ] Hard no longer separates the models: every pick of m6, m7 and m8 scores +0.56 to
        +0.59 with seed spread 0.01 to 0.03. A harder suite, rivals that defend from the start
        and rivals that mass a fleet before war, would show where they differ
  - [x] In one film (`m7_s1` best, hard game 37, the median) the strategist declares war at
        turn 281 and its attacks are four lone ships, each lost, with no landing. Across the
        43 hard games (`m7_s1` best, current code) warships almost never attack alone: of 894 battles
        it starts at another civ's planet, 198 have more than one of its ships, 192 of them 4 to
        32, and one has a lone warship. The lone ships are scouts, 213 battles and 124 lost, the probes
        `UNKNOWN_DEFENCE = 'probe'` sends and explorers, and one colony ship. The film's four
        were probes. What holds the war back is the odds gate. In game 37 the fleet is 24
        warships and 4 bombers from turn 300, against a homeworld of 8 light turrets, 2 bunkers,
        a shield generator from turn 380 and up to 101 soldiers; the wave's odds stay at 0.9, under `FLEET_GAMBLE`
        (1.2), so it never sails, and the fleet does not grow because the strategist stays in
        expand or grow. Against the turtle it is the same in 16 of 22 games: no warship
        fights, no planet is taken, and the margin is +0.78 from growth alone. The strategist
        chooses arm for 6% of its war turns against the turtle and 9% against the yardstick,
        less than its 15 to 18% over the whole game: it arms before the war and stops once
        at war. Against the yardstick it fights in 16 of 21 games and takes 13 planets
  - [ ] The strategist sees the wave's odds as `target_odds`, odds over `SURE` (10), so the
        launch thresholds 1.2 and 1.5 read as 0.12 and 0.15 and odds of 0.9 as 0.09. Odds over
        `OUTNUMBER`, capped at 1, would put the threshold at the top of the scale. It changes
        the model's input, so it needs a training run
  - [ ] A colony ship whose target another civ takes before it lands keeps its Colonise order
        and waits in that orbit for the rest of the game (`movement` clears the order only on
        landing): in one of the 43 hard games it waited 480 turns. The settler should give it
        a new target
  - [x] `sim.reward_parts` splits a model's training reward into D's five inputs (own
        citizens and security, rivals' citizens, rivals' security against the strategist and
        against each other), the discount, the final margin and the shaping paid back, over
        its won and lost games. For `m8_s1` best over the 533 assessment games, net a game,
        won (502) and lost (31):

        | Part | Won | Lost |
        |---|---|---|
        | Own citizens | +0.68 | +0.52 |
        | Own security | -0.11 | -0.24 |
        | Rivals' citizens | -0.44 | -0.70 |
        | Rivals' security, own threat | +0.21 | +0.43 |
        | Rivals' security, each other's | +0.04 | +0.03 |
        | Final margin | +0.67 | -0.29 |

        Rivals' security pays a lost game more than a won one, and almost all of it is the
        strategist's own threat. It is not a fleet that never attacks: the strategist takes
        planets in 21 of the 31 lost games, and those pay +0.55 for its threat against +0.19
        in the 10 where it takes none. It loses by taking planets and losing more citizens
        elsewhere, as m8 does with its homeworld. 20 of the 31 losses are on client galaxies
        (`field, client` and `held out, client`)
  - [x] Dominance's threat is calibrated (`sim/d_calibration.py`). The old threat ranked who
        takes from whom well (AUC 0.83 to 0.86 over m8's games) but was no probability: at war,
        a threat near 1 meant a 22% chance of losing any planet within 35 turns. A civ whose
        income before fleet upkeep read 0 or less counted no threat, yet its fleet fought: 29%
        of what `m7_s1` took came at a modelled threat of 0. The income left out Wealth, the
        Banking Center bonus, the idle cut and the credits in hand; with them, no loss came at
        a threat of 0. Robert chose threat as the chance a rival at war takes citizens within
        100 turns: `reward.threat` is a logistic of the old threat (`reward.capability`),
        fitted on m7 and m8 games and tested on others, where it predicted a mean 0.046
        against 0.056 taken. Security is now a median 0.99 for the learner and 0.96 to 0.97
        for its rivals, so D is close to the citizens' share
  - [x] `sim.learn train` takes `--reward margin|aggressor|survival`, `--turns`, `--suns LO HI`
        and `--rival MODEL.npz`, a saved model seated in `--rival-share` (0.3) of opponent seats
        and judged against. Robert, 20 November 2026: dead means every planet lost, and a
        homeworld never counts toward reward, score or winning. The aggressor scores the share
        of rivals left with no planet, with the mean share of each rival's peak citizens lost
        as potential; survival scores the share of turns the learner held a planet, unshaped
  - [x] Pure survival has no signal. In 720 games of 1,200 turns on small galaxies (6 to 8
        systems a civ), `m8_s1` best, `m7_s1` best and the yardstick against the training mix
        or three `m8_s0`, no learner lost every planet; nor against an aggressor field
        (`aggr1_s0`, the better of two seeds, the other did not learn). Three faults in the
        scripted roles kept last planets alive:
        - `spare_credits` left out Wealth and the idle cut: after turn 600 the roles saw a
          median income of -53 a turn where the economy paid 1,988, so 76% of civ-turns held
          back a fleet that was paid for, and credits piled up (median 100k at turn 900). It
          now uses `economy.income_before_fleet`; credits at turn 1,200 fell to a median 3.7k
        - `garrison` grew two scans' measured rate with no end: from turn 500 the troops
          asked for were over three times the soldiers plus 5 in 34% of samples. A scanned
          garrison now grows `GUESS_TURNS` (40) past its scan at most, and a scan that old is
          renewed
        - `defence` kept the most any battle report ever showed, so the odds against a
          worn-down civ never recovered: 329 of 1,074 samples with a mission had 8 or more
          idle warships held back. A report now counts for `INTEL_MEMORY` (50) turns

        With all three, 1 learner game of 1,440 ended with every planet lost, the yardstick
        against three m8s. Captures a century after turn 600 rose to 0.6 to 0.8, from 0.4 to
        0.7, and scripted opponents lost every planet in 21 to 35% of 2-civ games, but m7 and
        m8 never did. Untrained, the learner held a planet at least 99.4% of the time across
        21,600 aggressor training games. No survival run was trained
  - **Runs `mc1_s0`, `mc1_s1`,** the margin reward with calibrated security on the fixed
        roles, 1,200 turns, 6 to 8 systems a civ and `aggr1_s0` in 30% of seats, 150
        iterations at 0.01 in about 13 hours. Picks: `s0` at iteration 129 (judged 0.708), `s1`
        at 149 (0.660). m7 and m8 were assessed again under the same code. Mean of the picks
        (standard deviation between seeds):

        | Suite | mc1 best (2) | m8 best (4) | m7 best (4) | Yardstick |
        |---|---|---|---|---|
        | Field, drawn (100) | +0.497 (0.01) | +0.444 (0.03) | +0.484 (0.02) | +0.160 |
        | Field, source (70) | +0.622 (0.06) | +0.655 (0.02) | +0.672 (0.03) | +0.300 |
        | Field, client (100) | +0.584 (0.02) | +0.593 (0.04) | +0.604 (0.02) | +0.257 |
        | Held out, drawn (100) | +0.554 (0.02) | +0.545 (0.03) | +0.554 (0.02) | +0.176 |
        | Held out, source (20) | +0.645 (0.03) | +0.716 (0.03) | +0.701 (0.04) | +0.247 |
        | Held out, client (100) | +0.612 (0.01) | +0.648 (0.01) | +0.660 (0.04) | +0.220 |
        | Hard (43) | +0.578 (0.00) | +0.576 (0.01) | +0.591 (0.02) | +0.186 |

        mc1 leads on the field's drawn galaxies, is level held out drawn and on hard, and
        trails by 0.04 to 0.07 on the source and client galaxies, 16 systems a civ against the
        6 to 8 it trained on. It trades citizens far more. A game, mean of the picks:

        | Suite | mc1 citizens lost, taken | m8 | m7 | mc1 planets taken | m8 | m7 |
        |---|---|---|---|---|---|---|
        | Held out, drawn | 41.6, 41.1 | 14.2, 30.0 | 6.0, 23.1 | 2.01 | 1.48 | 1.07 |
        | Held out, source | 35.5, 34.9 | 11.4, 28.7 | 1.6, 17.7 | 1.65 | 1.32 | 0.75 |
        | Held out, client | 36.9, 38.0 | 14.4, 30.3 | 4.5, 24.4 | 1.81 | 1.45 | 1.08 |
        | Hard | 35.1, 27.0 | 13.3, 18.2 | 5.6, 13.9 | 1.37 | 0.91 | 0.67 |

        On the games it trained for, small galaxies of 1,200 turns, it leads. 120 galaxies a
        field, each learner from the same seat of the same draw; `m8_s1`'s mean margin, then
        each other learner's lead over it (standard error about 0.02):

        | Opponents | `m8_s1` | `mc1_s0` | `mc1_s1` | `m7_s1` | Yardstick |
        |---|---|---|---|---|---|
        | Three `m8_s0` | -0.004 | +0.095 | +0.000 | -0.004 | -0.726 |
        | Mix, `m8_s0` league | +0.331 | +0.152 | +0.094 | +0.085 | -0.549 |
        | Three `aggr1_s0` | +0.343 | +0.111 | +0.075 | +0.050 | -0.858 |
        | Mix, `aggr1_s0` league | +0.469 | +0.145 | +0.094 | +0.085 | -0.558 |

        mc1 keeps growing after turn 600: it adds 4 to 20 planets by turn 1,200 (median), where
        `m8_s1` adds 2 to 7 and `m7_s1` 3 to 12, and takes 66 to 152 citizens a game and loses
        62 to 135, against `m8_s1`'s 11 to 49 and 11 to 27. No learner lost every planet. mc1
        is not the base: two seeds, and behind on the client galaxies, the size New Game
        builds
  - [x] A 1,200-turn run on the standard sizes (6 to 12 systems a civ) would split what the
        longer game teaches from what fitting small galaxies costs on the client ones. Not
        run: Robert skipped it on 22 November 2026
- **Strategist against heuristic, improving the loser** (Robert, 22 November 2026). The
  strategist and the heuristic play each other, and whichever loses is improved. Each round
  is 100 drawn and 100 client galaxies with every rival seat the other side, greedy, at the
  0d6e547fb43c8259 stamp.
  - `m7_s1` best against the yardstick: +0.389 drawn, won 100 of 100, and +0.515 client, won
    91. The heuristic lost.
  - The strategist against the yardstick expands with economy and intel research until turn
    100, defends with defence research once the yardstick declares war at 120, then expands
    again, balanced late. In 143 of 200 games it never asks for a war. The yardstick holds
    arm from turn 120 to the end and stops expanding.
  - Three rounds of fixed schedules, each scored as the heuristic against `m7_s1` best:

    | Heuristic | Schedule | Drawn | Client | Homeworlds lost |
    |---|---|---|---|---|
    | Yardstick | `expand/hulls > war@120` | -0.544 | -0.516 | 34, 34 |
    | H1 | expand/economy, expand/intel@50, defend/defence@110, expand/defence war@200, balanced/weapons@300 | -0.168 | -0.188 | 1, 6 |
    | H6 | H1 with no war | -0.097 | -0.169 | 0, 0 |
    | H11 | expand/economy, expand/intel@50, defend/defence@110, expand/weapons war@160 | -0.027 | -0.065 | 12, 18 |
    | H15 | H11 with the war at 200 | -0.029 | -0.060 | 2, 8 |

    Standard errors are about 0.02 drawn and 0.045 client. H15 holds against other models:
    -0.033 and -0.028 against `m8_s1` best, -0.047 and -0.037 against `m7_s0` best, and
    against the yardstick +0.402 drawn and +0.481 client, as much as the strategist wins by.
    It takes no homeworlds and 15 planets in 100 drawn games: it wins by growing and
    defending, and its war, declared in expand posture, mostly holds the rival in its defend
    habit. The strategist and the best schedule both play grow and defend, so the simulator
    may favour that over conquest.
  - [x] A heuristic that reacts to the game instead of following the clock: `reactive` in
        `sim/heuristic.py`, a side spec through `sweep.make`. It reads only what its civ sees
        (visible ships, its own battle news, `Player.odds_against`). It plays H15's research
        and postures, and while a rival at war has ships in a system it holds, or fought it
        there, in the last `alarm` turns, it takes `alarm_posture` and `alarm_line`. At war it
        arms once its ready wave at home reaches `arm_odds` of the launch odds. Three rounds
        against `m7_s1` best:

        | Reactive rules | Drawn | Client | Won |
        |---|---|---|---|
        | Expands through turns 110 to 200, alarm 30 turns of defend/defence | -0.275 | -0.267 | 5, 26 |
        | Defends through 110 to 200 like H15, alarm 30 of defend/defence | -0.354 | -0.394 | 3, 18 |
        | Same, alarm 10 of defend/defence | -0.215 | -0.325 | 14, 22 |
        | Same, alarm 10 of defend/weapons | -0.217 | -0.319 | 16, 22 |
        | Same, no alarm (H15 plus the arming rule) | -0.031 | -0.059 | 49, 51 |
        | Same, alarm 10 of expand/defence | -0.025 | -0.049 | 58, 51 |
        | Same, alarm 30 of expand/defence (the default) | -0.024 | -0.050 | 61, 52 |

        Before the war nobody attacks, so the alarm first fires between turns 210 and 270;
        defending through turns 110 to 200 has to stay on the clock. Defending once the war
        has started costs 0.2 to 0.35, whatever is researched; switching research to defence
        while still expanding is free. The arming rule almost never fires. Against other
        models the default matches H15: -0.028 and -0.042 against `m8_s1` best, -0.047 and
        -0.052 against `m7_s0` best. Reacting adds nothing measurable to H15, and the
        heuristic is still the loser by 0.02 to 0.05, about two standard errors drawn and one
        client
  - [x] The postures and lines are spent as heuristic levers. A better heuristic needs new
        levers below the goals (build mix, which planets to settle or defend, mission
        targets), or the loop turns to the strategist instead. Done after m9: postures planet
        by planet and a fleet guard post, below
  - [x] Once a side wins, H15 or its successor joins the training field and the hard suite,
        so the strategist trains against it. `sim.learn train --heuristic NAME` gives a quarter
        of the non-rival seats to the named heuristics (`--heuristic-share`), and the judged
        score adds drawn games against them alone as a third part. The hard suite adds 20
        drawn galaxies with every rival `reactive` and `reactive` in BadGuy's seat of the
        Single Player galaxy, 64 matches, the first 43 as before
  - **Runs `m9_s0` to `m9_s3`,** m8's settings with `reactive` and H15 in the field, 150
        iterations in about 9 hours, stamp a5036174b2b4392d. Picks at iterations 109, 139,
        129 and 129. Judged against the heuristics alone the net went from -0.36 untrained to
        +0.07 to +0.10. m8 and m7 were assessed again under the same code; their scores off
        the hard suite match the mc1 entry. Mean of four seeds (standard deviation between
        seeds):

        | Suite | m9 best | m9 last | m8 best | m7 best | Yardstick |
        |---|---|---|---|---|---|
        | Field, drawn (100) | +0.495 (0.01) | +0.501 (0.01) | +0.444 (0.02) | +0.484 (0.01) | +0.160 |
        | Field, source (70) | +0.642 (0.04) | +0.648 (0.05) | +0.655 (0.02) | +0.672 (0.02) | +0.300 |
        | Field, client (100) | +0.583 (0.02) | +0.594 (0.01) | +0.593 (0.04) | +0.604 (0.02) | +0.257 |
        | Held out, drawn (100) | +0.561 (0.01) | +0.567 (0.01) | +0.545 (0.03) | +0.554 (0.02) | +0.176 |
        | Held out, source (20) | +0.690 (0.04) | +0.638 (0.08) | +0.716 (0.02) | +0.701 (0.04) | +0.247 |
        | Held out, client (100) | +0.624 (0.06) | +0.596 (0.04) | +0.648 (0.01) | +0.660 (0.03) | +0.220 |
        | Hard (64) | +0.400 (0.01) | +0.410 (0.01) | +0.386 (0.02) | +0.405 (0.02) | -0.024 |
        | Hard, the first 43 | +0.571 (0.02) | +0.585 (0.01) | +0.576 (0.01) | +0.591 (0.01) | +0.186 |
        | Hard, against `reactive` (21) | +0.051 (0.02) | +0.052 (0.01) | -0.003 (0.04) | +0.024 (0.02) | -0.456 |

        Off the heuristics m9 is level with m7 and m8: it leads on drawn galaxies by up to
        0.05 and trails held out on source and client by 0.01 to 0.04, within the spread
        between seeds. Against `reactive` in the hard suite it leads m7 by 0.03 and m8 by
        0.05, about two standard errors. Like mc1 it trades more citizens: held out drawn it
        loses 38.4 and takes 42.1 a game, where m7 loses 6.0 and takes 23.1, and takes 2.07
        planets to m7's 1.07, losing its homeworld in 0.19 of games to m7's 0.09
  - The round against m9, each heuristic as the scored side against each m9 pick, 100 drawn
    and 100 client galaxies:

    | Heuristic | `m9_s0` | `m9_s1` | `m9_s2` | `m9_s3` |
    |---|---|---|---|---|
    | H15, drawn | -0.130 | -0.134 | -0.102 | -0.145 |
    | H15, client | -0.085 | -0.112 | -0.087 | -0.127 |
    | `reactive`, drawn | -0.131 | -0.133 | -0.138 | -0.148 |
    | `reactive`, client | -0.120 | -0.113 | -0.092 | -0.124 |

    Standard errors are about 0.02 drawn and 0.05 client. Against m7 and m8 the heuristics
    lost by 0.02 to 0.05; against m9 they lose by 0.09 to 0.15 and win 29 to 39 drawn games
    of 100, where against `m7_s1` best they won 49 to 61. The strategist learned to beat the heuristics without
    losing ground elsewhere, and the heuristic is the loser again, by about three times as
    much
- **Levers below the goals** (Robert, 25 November 2026). `Player.postures` gives a planet its
  own posture for jobs and builds over the goals', and `Player.guard` is where the idle fleet
  waits instead of the rally. Both default off; replaying `m9_s1` best's 554 assessment
  games changed none. `Reactive` uses them through new rules: `threatened_posture` for a
  planet in a system where a rival at war has ships, or where it fought, for the `alarm`
  turns; `outpost_posture` from `outposts_from` for every planet outside the home system;
  and `fleet_guards`, which drops the mission while a planet is threatened and guards it.
  - Against `m9_s1` best the reactive heuristic lost 40 planets in 20 drawn games, all
    colonies outside the home system, after turn 300, alarmed in expand posture, none with a
    turret and most with under 8 soldiers. Its planets stood at 10.0 from turn 150 to 200,
    defending on the clock, while m9's grew from 12.7 to 17.7; against `m7_s1` best it fell
    behind more slowly (11.85 to 15.65).
  - Rounds against `m9_s1` best, paired game by game on the same 100 drawn and 100 client
    galaxies: a lever alone as its gap over `reactive`, a combination as its gap over
    threatened planets defending (standard errors in brackets):

    | Candidate | Drawn | Client | Citizens lost, drawn |
    |---|---|---|---|
    | `reactive` | -0.133 | -0.113 | 24.7 |
    | Threatened planets defend | +0.019 (0.006) | +0.036 (0.008) | 0.4 |
    | Outposts defend from 200 or 250, alone | +0.000 to +0.015 | -0.002 to +0.001 | 0.6 to 1.0 |
    | Outposts balanced from 200, alone | -0.013 (0.007) | -0.009 (0.007) | 5.0 |
    | Fleet guards, alone | -0.004 (0.004) | +0.003 (0.007) | 18.2 |
    | Threatened planets arm, alone | -0.000 (0.004) | +0.010 (0.004) | 24.1 |
    | Threatened defend, and expand through 110 to 200 | +0.011 (0.012) | +0.024 (0.021) | 0.4 |
    | Threatened defend, and defend only 160 to 200 (`guarded`) | +0.057 (0.012) | +0.032 (0.020) | 0.4 |

    Fleet guarding and a longer alarm add nothing to threatened planets defending; balanced
    or grow through 110 to 200, a later war and later intel research cost 0.01 to 0.04.
    Defending from 175 or 185 instead of 160 is level within noise, from 140 costs 0.03.
    `guarded` scores -0.057 drawn and -0.045 client against `m9_s1` best.
  - `guarded` against `reactive` on other models, paired:

    | Model | `reactive` drawn | `guarded` gap | `reactive` client | `guarded` gap |
    |---|---|---|---|---|
    | `m9_s0` best | -0.130 | +0.039 (0.011) | -0.120 | +0.106 (0.018) |
    | `m9_s2` best | -0.138 | +0.041 (0.011) | -0.092 | +0.038 (0.019) |
    | `m9_s3` best | -0.148 | +0.073 (0.013) | -0.124 | +0.044 (0.014) |
    | `m8_s1` best | -0.028 | +0.026 (0.014) | -0.041 | +0.055 (0.018) |
    | `m7_s1` best | -0.025 | -0.011 (0.009) | -0.050 | +0.037 (0.017) |

    It gains on nine of ten, levels with m8 (-0.002 drawn, +0.014 client) and closes about
    half the gap to m9, which still wins by 0.05 to 0.10 drawn. It loses almost no citizens.
    `guarded` is a preset in `sim/heuristic.py`; `reactive` is unchanged, so the hard suite
    still compares with the m9 assessment
  - [x] Still unused as heuristic levers: build mix within a posture, which planets to
        settle, and mission targets
- **Colony ships in hand** (Robert, 25 November 2026). `Player.builds` replaces a posture's
  BUILDS, `Player.colony_ships` its COLONY_SHIPS, and `Player.settle_reach` is the distance
  at which a colony target is worth half (SETTLE_REACH, 50). All default to the tables;
  replaying `m9_s1` best's 554 assessment games changed none. `Reactive` sets them through
  `expand_builds`, `defend_builds`, `colony_ships` and `settle_reach`, and `target` picks the
  mission's planet: the rival's homeworld once seen (as before), its nearest seen planet, or
  its most populous.
  - Against `m9_s1` best on client galaxies, `guarded` held 7.6 planets to m9's 8.6 at turn
    150 and 9.5 to 12.0 at 200: defend builds no colony ships, and both sides kept about two
    in hand while expanding, under a cap of three. After 200 it researched defence on 95% of
    turns, alarmed; it finished one economy tech all game and never the Factory, where m9 had
    four by turn 400.
  - Rounds against `m9_s1` best, paired on the same 100 drawn and 100 client galaxies, as
    gaps over `guarded` (standard errors in brackets):

    | Candidate | Drawn | Client |
    |---|---|---|
    | Alarm research economy | +0.009 (0.004) | -0.004 (0.004) |
    | Alarm research hulls | +0.011 (0.005) | +0.019 (0.012) |
    | War research economy | -0.096 (0.020) | -0.094 (0.021) |
    | Target the nearest seen planet | +0.026 (0.009) | +0.032 (0.012) |
    | Target the most populous seen planet | -0.018 (0.008) | -0.008 (0.009) |
    | Settle reach 30 or 100 | -0.005 to -0.003 | -0.005 to +0.000 |
    | Expand builds adding factories, a university, a mine and banking | -0.024 (0.012) | +0.011 (0.017) |
    | Defend builds of fewer turrets | -0.029 (0.009) | -0.020 (0.010) |

    Researching economy at war takes no homeworld, where `guarded` took 40 in 100 drawn
    games. Colony ships in hand while expanding, as margins:

    | Colony ships | Drawn | Client |
    |---|---|---|
    | 3 (`guarded`) | -0.057 | -0.045 |
    | 5 | +0.046 | +0.103 |
    | 10 | +0.154 | +0.266 |
    | 20 | +0.240 | +0.419 |
    | 30 | +0.269 | +0.470 |
    | 50 | +0.288 | +0.506 |
    | No cap | +0.296 | +0.513 |

    Thirty with the nearest target and alarm research in hulls (`settler`) scores +0.317
    drawn and +0.556 client, +0.048 (0.010) and +0.086 (0.020) over thirty alone, and wins
    100 drawn games of 100 and 96 client. With more colony ships, dropping the defence from
    160 to 200 still costs about 0.04 drawn, as does defending from 110.
  - `settler` against `guarded` on other models, paired:

    | Model | `guarded` drawn | `settler` | `guarded` client | `settler` |
    |---|---|---|---|---|
    | `m9_s0` best | -0.091 | +0.316 | -0.014 | +0.560 |
    | `m9_s2` best | -0.097 | +0.312 | -0.054 | +0.551 |
    | `m9_s3` best | -0.075 | +0.303 | -0.080 | +0.501 |
    | `m8_s1` best | -0.002 | +0.352 | +0.014 | +0.593 |
    | `m7_s1` best | -0.036 | +0.371 | -0.012 | +0.565 |

    Gaps are +0.35 to +0.41 drawn and +0.57 to +0.61 client, standard errors 0.02 to 0.03;
    it wins 99 or 100 drawn games of 100 and 94 to 100 client. Against `m9_s0` and `m9_s2`
    it loses 28 and 34 citizens a drawn game, and three to six homeworlds in 100 against
    m7 and m8. The strategist is the loser now, by far. Its expand posture keeps three
    colony ships in hand through the shared COLONY_SHIPS table, and no head changes that.
    `settler` is a preset in `sim/heuristic.py`; `reactive` is unchanged, so the hard suite
    still compares with the m9 assessment
  - [x] Give the strategist the colony ships: raise COLONY_SHIPS for expand, or a head for
        them, and train m10 against `settler` (`--heuristic settler`). Either changes the
        strategist's games, so m9 and earlier no longer replay; whether `settler` replaces
        `reactive` in the hard suite is a choice for that run. Robert chose the table:
        COLONY_SHIPS for expand is 30, for every side
- **Thirty colony ships for every side** (Robert, 25 November 2026). Under the raised table,
  `m9_s1` best untrained scores against `guarded` -0.149 drawn and -0.076 client, and
  against `settler` -0.076 and -0.006 (standard errors 0.02 drawn, 0.05 client): the table
  alone gives the strategist back most of the lead. `settler` keeps +0.073 (0.009) drawn and
  +0.070 (0.017) client over `guarded`, from the nearest target and alarm research in hulls
  - **Runs `m10_s0` to `m10_s3`,** m9's settings with `settler` alone in the field
        (`--heuristic settler`), 150 iterations in about 9 hours, stamp bebf10292af86a56.
        Picks at iterations 149, 49, 139 and 69. Judged against `settler` alone the net
        ended between -0.06 and +0.02; `m10_s3` last fell to -0.28. The hard suite keeps
        `reactive`, so it compares with m9. m9 was assessed again under the raised table,
        untrained. Mean of four seeds (standard deviation between seeds):

        | Suite | m10 best | m10 last | m9 best | m9 last | Yardstick |
        |---|---|---|---|---|---|
        | Field, drawn (100) | +0.626 (0.01) | +0.623 (0.02) | +0.640 (0.01) | +0.638 (0.01) | +0.187 |
        | Field, source (70) | +0.762 (0.02) | +0.754 (0.03) | +0.760 (0.04) | +0.756 (0.04) | +0.428 |
        | Field, client (100) | +0.702 (0.01) | +0.682 (0.04) | +0.704 (0.03) | +0.705 (0.03) | +0.270 |
        | Held out, drawn (100) | +0.685 (0.01) | +0.675 (0.02) | +0.712 (0.01) | +0.711 (0.00) | +0.238 |
        | Held out, source (20) | +0.788 (0.03) | +0.751 (0.06) | +0.778 (0.10) | +0.763 (0.12) | +0.296 |
        | Held out, client (100) | +0.772 (0.02) | +0.751 (0.05) | +0.781 (0.05) | +0.758 (0.06) | +0.280 |
        | Hard (64) | +0.509 (0.01) | +0.494 (0.02) | +0.519 (0.03) | +0.518 (0.02) | +0.006 |
        | Hard, the first 43 | +0.697 (0.01) | +0.679 (0.01) | +0.703 (0.02) | +0.715 (0.01) | +0.251 |
        | Hard, against `reactive` (21) | +0.126 (0.03) | +0.116 (0.03) | +0.142 (0.04) | +0.114 (0.03) | -0.495 |

        The raised table lifts m9 by 0.09 to 0.16 over the m9 entry, the yardstick by up to
        0.13. m10 is level with m9 everywhere but held out drawn, where it trails by 0.03;
        there it loses 54.0 citizens a game and takes 27.1, where m9 loses 41.1 and takes
        31.8, and it loses its homeworld in 0.45 of games to m9's 0.27
  - `settler` as the scored side against each pick, 100 drawn and 100 client galaxies
    (standard errors about 0.02 drawn and 0.05 client):

    | Model | `m*_s0` | `m*_s1` | `m*_s2` | `m*_s3` | Mean |
    |---|---|---|---|---|---|
    | m10 best, drawn | -0.047 | -0.090 | -0.027 | -0.021 | -0.046 |
    | m10 best, client | +0.065 | -0.011 | +0.048 | +0.077 | +0.045 |
    | m9 best, drawn | +0.000 | -0.076 | -0.001 | -0.106 | -0.046 |
    | m9 best, client | +0.071 | -0.006 | +0.021 | -0.052 | +0.009 |

    `guarded` against m10 scores -0.085 to -0.173 drawn and -0.051 to +0.039 client.
    Training against `settler` gained nothing over m9 under the same table: `settler`
    loses drawn galaxies to both by 0.05, about four standard errors over the four
    models, and is level on client galaxies. The heuristic is narrowly the loser, on
    drawn galaxies only, and the strategist did not learn from it
  - [x] Next loser after m10: the heuristic, by 0.05 drawn and level client; or the
        strategist, which trained 150 iterations against `settler` without gaining. Robert
        chose to give the learner more tools, below
- **Tools for the learner** (Robert, 26 November 2026). The learner's heads are posture, line,
  war and mission; everything below them is a table in `sim/strategy.py`. It gets a new tool
  when both hold:
  1. A full run against the best heuristic gains under two standard errors over its parent
     on the paired round. If only this holds, training is the problem (rate, length, field),
     not the tools.
  2. The heuristic's best lever, by paired gap, is one the learner has no head for.

  m10 meets both: `settler` scores -0.046 drawn against m9 and m10 alike, and its colony
  ships have no head. A tool is a head over a short list of values whose first is today's
  table, so an untrained head scores its options alike, play takes the first, and the
  parent's assessment replays unchanged. A run with a new tool starts from its parent
  (`--init`), the coach trained alone for its first iterations, and the heuristic gets the
  same lever as a `Rules` field. Tiers, one a run:

  | Tier | Settings | Why there |
  |---|---|---|
  | 1. Expansion | colony ships in hand, settle reach | Where `settler` beats the learner |
  | 2. Economy | RECRUIT, SCIENCE_SHARE, FOOD_MARGIN, the build mix | Tables per posture already; low risk |
  | 3. Fleet | WARSHIPS_PER_PLANET, BOMBERS, TROOPERS, LAUNCH, OUTNUMBER | Shapes wars; reaches into the battle code |
  | 4. Planets | a planet's own posture, the fleet's guard post | `Player` hooks exist; the space grows with planets |
  | 5. Ship design | a few doctrines (fast, armoured, bomber-heavy) over the shipwright's targets | Largest space, so last; parts later, on their own curriculum |

  The mission target `settler` picks by is not a tool: the mission head already chooses the
  planet and reads its distance. A value a head keeps choosing at the end of its list is a
  reason to widen the list.
  - Tier 1 in `sim/learn.py`: a `colony` head over table, 0, 3, 10 or 30 colony ships in hand in
    every posture, and a `reach` head over 50, 25, 100 or 200. An old net scores a tool's
    choices alike only to rounding, which took 30 ships on 8 of 20 decisions in a check
    game, so a tool's scores within TIE (1e-9) of the top go to the first, the table; goal
    heads keep the plain top score, as a mission tie 8e-11 apart showed. Replaying the four
    `m10` best assessments changed none of 2216 games.
  - [x] Train m11 on tier 1: `--init` from each `m10` best, against `settler`, then assess
        it and run `settler` against it paired with m10
  - **Runs `m11_s0` to `m11_s3`,** from each `m10` best (`--init`, rate 0.003, five coach
        iterations), `settler` alone in the field, 150 iterations at 6 to 7 minutes each,
        stamp 9799b2c01f6fd466. Picks at iterations 139, 129, 149 and 129. The heads settle
        on 30 colony ships in hand in every posture, `settler`'s rule, and a reach of 25:
        of 80 decisions over four check games, 52 to 72 take 30 ships and reach 25.
        `m11_s3` sometimes holds none with reach 100 or 200. Mean of four seeds (standard
        deviation between seeds), with m10 and m9 from the m10 entry:

        | Suite | m11 best | m11 last | m10 best | m9 best | Yardstick |
        |---|---|---|---|---|---|
        | Field, drawn (100) | +0.671 (0.01) | +0.666 (0.00) | +0.626 (0.01) | +0.640 (0.01) | +0.187 |
        | Field, source (70) | +0.807 (0.01) | +0.808 (0.01) | +0.762 (0.02) | +0.760 (0.04) | +0.428 |
        | Field, client (100) | +0.757 (0.01) | +0.753 (0.01) | +0.702 (0.01) | +0.704 (0.03) | +0.270 |
        | Held out, drawn (100) | +0.711 (0.00) | +0.709 (0.00) | +0.685 (0.01) | +0.712 (0.01) | +0.238 |
        | Held out, source (20) | +0.842 (0.01) | +0.838 (0.02) | +0.788 (0.03) | +0.778 (0.10) | +0.296 |
        | Held out, client (100) | +0.823 (0.02) | +0.825 (0.02) | +0.772 (0.02) | +0.781 (0.05) | +0.280 |
        | Hard (64) | +0.556 (0.01) | +0.548 (0.01) | +0.509 (0.01) | +0.519 (0.03) | +0.006 |
        | Hard, the first 43 | +0.721 (0.00) | +0.715 (0.01) | +0.697 (0.01) | +0.703 (0.02) | +0.251 |
        | Hard, against `reactive` (21) | +0.217 (0.02) | +0.205 (0.02) | +0.126 (0.03) | +0.142 (0.04) | -0.495 |

        m11 gains 0.03 to 0.05 over m10 on every suite, and 0.09 against `reactive`. Held
        out drawn is the one level with m9, and there it loses 61.4 citizens a game and
        takes 35.2, where m10 loses 54.0 and takes 27.1 and m9 loses 41.1 and takes 31.8;
        it loses its homeworld in 0.50 of games
  - `settler` as the scored side against each pick, on the galaxies of the m10 round:

    | Model | `m*_s0` | `m*_s1` | `m*_s2` | `m*_s3` | Mean |
    |---|---|---|---|---|---|
    | m11 best, drawn | -0.133 | -0.129 | -0.143 | -0.153 | -0.140 |
    | m11 best, client | -0.101 | -0.040 | -0.073 | -0.126 | -0.085 |
    | m10 best, drawn | -0.047 | -0.090 | -0.027 | -0.021 | -0.046 |
    | m10 best, client | +0.065 | -0.011 | +0.048 | +0.077 | +0.045 |

    `guarded` against m11 scores -0.197 to -0.247 drawn and -0.069 to -0.173 client.
    `settler` loses 0.093 more drawn and 0.130 more client against m11 than against m10,
    every seed lower on both. The first gate condition fails, so tier 2 waits: the tools
    were what m10 lacked, and the heuristic is the loser now, on both kinds of galaxy
  - [x] Next loser after m11: the heuristic, by 0.14 drawn and 0.09 client. A heuristic
        round against the m11 picks, starting from `settler`
  - **Heuristic rounds against m11.** `settler` with one lever changed, against `m11_s1`
    best, 100 drawn and 100 client galaxies, gap over `settler` paired by galaxy (standard
    error). The economy levers are `Rules` fields now (recruit, food margin, science share,
    in every posture), as tier 2 gives them; the learner has no heads for them yet:

    | Lever | Drawn gap | Client gap |
    |---|---|---|
    | Food margin 1.0 | +0.077 (0.011) | +0.095 (0.014) |
    | Food margin 1.2 | +0.088 (0.010) | +0.112 (0.015) |
    | Food margin 1.6 | +0.021 (0.013) | +0.023 (0.019) |
    | Food margin 2.0 or 3.0, or recruit 0 | -0.79 | -0.90 |
    | Food margin 0.4 | -0.337 (0.014) | -0.502 (0.026) |
    | Recruit 99 | -0.016 (0.009) | +0.033 (0.013) |
    | Science share 0.1 / 0.5 | -0.018 / -0.084 | -0.021 / -0.069 |
    | Reach 25 or 100, arm odds 0.6 | within 0.006 | within 0.006 |
    | War from 170 / 240 | -0.017 / -0.087 | -0.032 / -0.058 |
    | Settle from 190 | -0.030 (0.009) | -0.042 (0.010) |
    | Populous target / fleet guards | -0.053 / -0.065 | -0.021 / -0.009 |

    Food margin 1.2 with recruit 99 or arm odds 0.6 adds nothing over food margin 1.2
    alone. Against the other three picks food margin 1.2 gains +0.087 to +0.104 drawn and
    +0.127 to +0.133 client; `settler` with it scores -0.045 drawn and +0.041 client over
    the four. It is the preset `farmer`. At 2.0 and above, or with no recruitment, the
    heuristic wins no game. Replaying the four `m11` best assessments with the new fields
    changed none of 2216 games
  - [x] Next loser after the rounds is split: `farmer` loses drawn galaxies to m11 by
        0.045 and wins client galaxies, the real game's, by 0.041. Train m12 against
        `farmer` from each m11 best on tier 1 alone; if it gains under two standard errors,
        both gate conditions hold (food margin has no head) and tier 2 goes in. Or merge
        tier 2 now and train m12 with its heads, which skips the gate's test of whether
        training alone closes it
  - **Runs `m12_s0` to `m12_s2`,** from `m11_s0` to `m11_s2` best (`--init`, rate 0.003),
    `farmer` alone in the field, 100 iterations at about 3.5 minutes each, stamp
    9e42a0ee2ec44ca3, all three in 6 hours 45 minutes. Picks at iterations 99, 79 and 19.
    Mean of three seeds (standard deviation between seeds), with m11 from its entry:

    | Suite | m12 best | m12 last | m11 best | Yardstick |
    |---|---|---|---|---|
    | Field, drawn (100) | +0.669 (0.00) | +0.669 (0.01) | +0.671 (0.01) | +0.187 |
    | Field, source (70) | +0.820 (0.01) | +0.824 (0.01) | +0.807 (0.01) | +0.428 |
    | Field, client (100) | +0.754 (0.01) | +0.764 (0.01) | +0.757 (0.01) | +0.270 |
    | Held out, drawn (100) | +0.715 (0.00) | +0.713 (0.01) | +0.711 (0.00) | +0.238 |
    | Held out, source (20) | +0.851 (0.01) | +0.842 (0.00) | +0.842 (0.01) | +0.296 |
    | Held out, client (100) | +0.834 (0.01) | +0.828 (0.01) | +0.823 (0.02) | +0.280 |
    | Hard (64) | +0.555 (0.01) | +0.551 (0.00) | +0.556 (0.01) | +0.006 |
    | Hard, the first 43 | +0.720 (0.01) | +0.719 (0.01) | +0.721 (0.00) | +0.251 |
    | Hard, against `reactive` (21) | +0.217 (0.02) | +0.205 (0.01) | +0.217 (0.02) | -0.495 |

    m12 is within 0.015 of m11 on every suite, a little higher on source and held out
    client galaxies. On held
    out drawn it loses 50.7 citizens a game and takes 34.0, where the same three m11 seeds
    lose 63.4 and take 37.3
  - `farmer` as the scored side against each pick, on the galaxies of the m11 round, gain
    of m12 over m11 paired by galaxy (standard error):

    | Model | `m*_s0` | `m*_s1` | `m*_s2` | Pooled gain |
    |---|---|---|---|---|
    | m12 best, drawn | -0.060 | -0.066 | -0.037 | +0.010 (0.006), 1.7 errors |
    | m12 best, client | +0.043 | +0.017 | +0.060 | +0.013 (0.009), 1.4 errors |
    | m11 best, drawn | -0.046 | -0.042 | -0.043 | |
    | m11 best, client | +0.026 | +0.072 | +0.060 | |

    `m12_s1` gains 2.3 errors drawn and 3.6 client; `m12_s0` and `m12_s2` gain nothing
    either way. `settler` against m12 gains the same, +0.013 on both kinds. Pooled, m12
    gains under two standard errors on both kinds and `farmer` still wins client galaxies
    on every seed, so the first gate condition holds; food margin has no head, so the
    second holds too. Tier 2 goes in
  - [x] Merge `tools-tier2` (c96e7b7) into fast-sim; its `Rules` and `Player` overrides
        are here already, so only its learner heads are new
  - Tier 2 in `sim/learn.py`: heads for recruitment (table, 0, 10, 20 or 99 percent under
    the planet's cap), food margin (table, 0.4, 0.8 or 1.2), science share (table, 0.1,
    0.25 or 0.5) and the build mix (the table, or any posture's build list), each holding
    in every posture. `Player.recruit`, `food_margin` and `science_share` replace the
    tables as `builds` does, and `Rules` gives the heuristic the same three. Replaying the
    three `m12` best assessments under tier 2 changed none of 1662 games
  - [x] Train m13 with the tier 2 heads from each m12 best, against `farmer`
  - **Runs `m13_s0` to `m13_s2`,** from each `m12` best (`--init`, rate 0.003), `farmer`
    alone in the field, 100 iterations at about 3.75 minutes each, stamp 2f60ca5ec7296a63,
    all three in 6 hours 50 minutes. Picks at iterations 79, 19 and 99. Of 80 decisions
    over four check games each, the food head takes 1.2, the end of its list, on all 80
    in every seed; recruitment takes 99 on 57 to 80; `m13_s1` and `m13_s2` take `arm`'s
    build list on about 70 and `m13_s0` keeps the table on 59; `m13_s2` takes science
    share 0.1 on all 80. The colony head takes 30 less often than in m11, and `m13_s2`
    keeps the table on 68. Mean of three seeds (standard deviation between seeds):

    | Suite | m13 best | m13 last | m12 best | Yardstick |
    |---|---|---|---|---|
    | Field, drawn (100) | +0.679 (0.01) | +0.692 (0.01) | +0.669 (0.00) | +0.187 |
    | Field, source (70) | +0.845 (0.01) | +0.839 (0.00) | +0.820 (0.01) | +0.428 |
    | Field, client (100) | +0.772 (0.02) | +0.785 (0.02) | +0.754 (0.01) | +0.270 |
    | Held out, drawn (100) | +0.760 (0.00) | +0.756 (0.00) | +0.715 (0.00) | +0.238 |
    | Held out, source (20) | +0.857 (0.02) | +0.872 (0.01) | +0.851 (0.01) | +0.296 |
    | Held out, client (100) | +0.863 (0.01) | +0.864 (0.01) | +0.834 (0.01) | +0.280 |
    | Hard (64) | +0.598 (0.00) | +0.595 (0.00) | +0.555 (0.01) | +0.006 |
    | Hard, the first 43 | +0.760 (0.00) | +0.757 (0.00) | +0.720 (0.01) | +0.251 |
    | Hard, against `reactive` (21) | +0.268 (0.01) | +0.263 (0.00) | +0.217 (0.02) | -0.495 |

    m13 gains 0.01 to 0.05 over m12 on every suite, 0.045 on held out drawn and 0.05
    against `reactive`. On held out drawn it loses 17.6 citizens a game and takes 20.9,
    where m12 loses 50.7 and takes 34.0; it loses its homeworld in 0.27 of games, m12 in
    0.42
  - `farmer` as the scored side against each pick, on the galaxies of the m11 round, gain
    of m13 over m12 paired by galaxy (standard error):

    | Model | `m*_s0` | `m*_s1` | `m*_s2` | Pooled gain |
    |---|---|---|---|---|
    | m13 best, drawn | -0.146 | -0.135 | -0.111 | +0.077 (0.007), 11.4 errors |
    | m13 best, client | +0.006 | -0.018 | -0.052 | +0.061 (0.011), 5.6 errors |
    | m12 best, drawn | -0.060 | -0.066 | -0.037 | |
    | m12 best, client | +0.043 | +0.017 | +0.060 | |

    Every seed gains on both kinds, drawn by 5.4 to 8.8 errors. `settler` against m13
    scores -0.234 to -0.262 drawn and -0.136 to -0.203 client, a pooled gain of +0.098
    drawn and +0.075 client. The first gate condition fails, so no new tools: the heads
    were what m12 lacked, and the heuristic is the loser on both kinds of galaxy
  - [x] Next loser after m13: the heuristic, by 0.13 drawn and 0.02 client. A heuristic
        round against the m13 picks, starting from `farmer`, with the levers the heads
        moved: recruit 99, `arm`'s build list, science share 0.1
  - **Heuristic round against m13.** `farmer` with one lever changed, against `m13_s0`
    best, 100 drawn and 100 client galaxies, gap over `farmer` paired by galaxy (standard
    error); `farmer` scores -0.146 drawn and +0.006 client:

    | Lever | Drawn gap | Client gap |
    |---|---|---|
    | Science share 0.1 | +0.009 (0.008) | +0.010 (0.010) |
    | `arm`'s build list, expanding and defending | +0.007 (0.009) | +0.001 (0.015) |
    | Food margin 1.4 | +0.007 (0.010) | -0.035 (0.016) |
    | Recruit 99, `arm`'s build list | +0.001 (0.009) | -0.074 (0.015) |
    | Recruit 99 | -0.010 (0.012) | -0.032 (0.015) |
    | The same with science share 0.1 | -0.012 (0.011) | -0.060 (0.015) |
    | `arm`'s build list, expanding only | -0.019 (0.009) | -0.044 (0.012) |
    | Food margin 1.0 | -0.028 (0.011) | -0.046 (0.014) |

    No lever gains a standard error and a half on either kind. What helps the learner
    does not help the heuristic: recruit 99 and `arm`'s build list cost it client
    galaxies, and `arm`'s list loses 21 to 25 citizens a game where `farmer` loses 2 to 3.
    Food margin 1.2 stays the best of 1.0, 1.2 and 1.4. The heuristic is still the loser
    and these levers do not move it
  - [ ] The food head takes 1.2, the end of its list, on every decision; widen it (1.0,
        1.4, 1.6) with the colony head when the tools change next. The heuristic finds
        1.0 and 1.4 worse than 1.2 against m13, so the head may already be at its best
- **Shorter runs** (Robert, 28 November 2026). m11 took about 20 hours for four seeds side by
  side: an iteration's 72 games are 95% of it (340 seconds on three workers, busy 96% of
  that), the update 8 seconds, and judging 800 seconds every ten iterations, 17% more. Its
  judged score rose about 0.01 from iteration 100 to 150. From m12 a run is three seeds of
  100 iterations, judged every 20 (EVAL_EVERY), and a recorded game works out the reward's
  dominance once a step instead of twice, with each civ's strength once, the build plan
  counts colony targets without ranking them, and the battle checks skip ships in orbit
  for the planets' radius. 24 recorded games return the same bytes as before in about 17%
  less time, and the four `m11` best assessments replay unchanged
  - [ ] The colony head takes 30, the end of its list, most of the time; widen it (60, all
        targets) when tier 1 trains again
  - [x] m11 loses more citizens than m10 and m9 on held out drawn galaxies while scoring
        level with m9 there; find what it trades them for before the next run. m12 loses
        50.7 a game there and m13 17.6, under m9's 41.1, so the food and recruitment
        heads answer it
- **A map of the galaxy** (Robert, 1 December 2026). In the Carcassonne project next door, a
  convolutional agent that reads the board as planes beat the strongest network on 95
  handcrafted numbers 0.644 head to head (0.596 to 0.689, one run), about twice what going
  from linear to a network gave and five times what 16 times the width gave. Its reward did
  not change, so the gain is what the agent sees. The strategist here sees 30 handcrafted
  state numbers and each option's own features. m14 tests whether a map adds to them.
  - **The galaxy is three dimensional.** Six drawn galaxies span 470 to 670 units by 180 to
    300 by 470 to 720, with 57 to 176 planets; suns stand at least 115 apart. A flat picture
    would lose real distances, so the map is a grid of 60-unit cells around the civ's home,
    22 by 8 by 22 (1320 by 480 by 1320), enough to hold the whole galaxy from any home.
  - **Planes, from what the civ knows** (`sim/fog.py`, the rows `seen_planets` reads): own
    citizens (log), own soldiers, own warships and bombers, own colony ships; rivals'
    last-seen citizens, fading with the age of the sighting; rival ships sighted; unowned
    planets with rates, the colony targets; explored suns. Each cell sums its planets and
    ships. Unexplored suns join only if the client's map shows every star.
  - **The network.** Two 3 by 3 by 3 convolutions of 8 channels with tanh, averaged over the
    grid into 8 numbers that join the state. For the war and mission heads the second
    layer's cell at each target joins that option's row, as Carcassonne's window follows the
    candidate placement. The coach gets the same branch once the strategist's has trained,
    since Carcassonne's map network was a value network and `coach_error` measures it.
  - **It starts as m13.** The map's weights into the hidden layer start at zero and its sum
    is added after m13's, so the m13 bests replay with no game changed; the convolutions
    start random, so the zero weights still get a gradient.
  - **Numpy, not torch.** `sim/learn.py` is numpy on Python 3.14, which has no torch here.
    The convolutions go through im2col with the backward pass by hand, as `grads_policy`
    does, and a finite difference test checks it. The GPU would help little: the network is
    small and the games, 95% of an iteration, run on CPU workers.
  - **Measured against a control.** `m14` is each m13 best with the map; `m14c` is each m13
    best without it, against the same heuristic, so training alone is not counted as the
    map's gain. Three seeds of 100 iterations each, two nights. The map passes if `m14`
    beats `m14c` by two standard errors on held out drawn or client galaxies, paired by
    galaxy and pooled over seeds, or wins their head to head with seats swapped by two
    standard errors. An iteration may take at most 15% longer than m13's.
  - **As built** (`sim/galmap.py`, `train --map`). The grid sits round the galaxy's centre,
    not the civ's home: the convolutions and the average read the same wherever the galaxy
    sits, and a grid round home would need 28 by 12 by 28 cells of 60 to hold every
    measured galaxy (spans up to 823 by 339 by 858) from every home; the civ's own planes say
    where home is. Cells are 90 units, 10 by 4 by 10: neighbouring suns, 115 to 200 apart,
    then mostly sit in neighbouring cells, where at 60 they sat two or three apart and a
    3 by 3 by 3 kernel saw one system. Nine planes: own citizens (log), soldiers, warships
    and bombers, colony ships; rivals' last-seen citizens and the ships last seen in their
    orbits, each halving every 50 turns since the sighting; unowned planets' summed rates;
    explored suns; unexplored suns. A war option reads the second layer averaged over the
    cells of that rival's planets the civ has seen, a mission option its planet's cell, and
    peace and guard read zeros. `m14c` runs without `--map`; the map's weights come from a
    generator of their own, so both draw the same games
  - **Its cost.** Layer one adds only the occupied cells, 50 to 100 of 400, into their
    neighbours; layer two reads 27 shifted views of the padded grid; the update reads 32
    decisions' maps together in single precision. While the Carcassonne training held 11 of
    the 20 cores, the map took 0.3 seconds of a 70 second game and added 1.0 ms a decision
    to the update, about 35 seconds an iteration, 17% of m13's 209; the update without it
    took 0.6 ms a decision. `m14` and `m14c` side by side measure it on equal terms
  - If the grid loses, the next try reads planets as a list instead: a row per planet
    (position from home, owner, citizens, ships seen, age), pooled by attention, which
    keeps exact distances
  - [x] Check whether the client's galaxy map shows every star before the map draws
        unexplored suns. It does: the manual's FAQ has the radar list every sun by
        distance, with an "Unexplored Systems" tickbox to hide the explored ones
  - [x] Build the encoder and the convolution branch; time it per decision on a check game,
        replay the three m13 best assessments unchanged, and test the gradient. The layers
        match a plain convolution, every weight's gradient matches finite differences, and
        single precision matches double to 1e-4 (`sim/tests/test_galmap.py`). The three m13
        bests replay their 1662 games unchanged, and again with a zero-weighted map
  - [x] Train `m14` and `m14c` against the winner of the heuristic round, then assess
        both and play them head to head. The map loses. Paired by galaxy over the three
        seeds, `m14`'s best trails `m14c`'s by 0.010 on held out drawn galaxies (standard
        error 0.003), 0.030 on held out client galaxies (0.008) and 0.023 on the hard
        matches (0.007); the last models trail by as much. Head to head on the 50 client
        galaxies and the Single Player galaxy, from both seats, `m14`'s best scores -0.038
        (0.009) against `m14c`'s, and its last -0.026 (0.007). Every `m14c` model's hard
        score (0.593 to 0.605) tops every `m14` model's (0.571 to 0.591). The map is in use:
        its weights into the hidden layer reached 0.5 to 0.6, its targets' 0.9 to 1.5. It
        cost 14% an iteration, 555 seconds against 488 with six runs side by side
  - `m14c` gains nothing held out on m13: +0.003 (0.005) on the hard matches, -0.003 to
    +0.005 on held out galaxies, while it gains 0.010 to 0.023 on the training field. A
    hundred more iterations against farmer have stopped paying, so m13's bests stay the
    ones to build on
- **Wider colony and food heads** (Robert, 3 December 2026). The colony head took 30 ships,
  the end of its list, most of the time, and the food head 1.2 on every decision. `m15`
  widens both: colony ships add 60 and a ship for every target (`ALL_TARGETS`, whose
  feature reads 90, so the old choices score as before), food margins add 1.0, 1.4 and 1.6.
  - **Starting point.** m13_s0's best, playing greedy against `farmer` with the wider
    lists, takes all targets on 332 of 360 colony decisions and 60 on 27, and 1.6 on every
    food decision: the net carries its slope past the old ends. Training decides whether
    the ends pay
  - **Against a control.** `m15` is each m13 best with the wider heads and `m14c`'s
    settings: 100 iterations against `farmer` at a 0.25 share, warmup 5, three seeds.
    `m14c` is the control, already trained and assessed; both arms play the same galaxies
    and opponents, only the learner's choices differ. The heads pass if `m15` beats `m14c`
    by two standard errors on held out drawn or client galaxies, paired by galaxy and
    pooled over seeds, or head to head with seats swapped
  - **The first round on other machines.** Crucible runs the three seeds as jobs on
    LAPTOP2 and the RTX machine, 7 cores each, none on the main machine
  - [x] Train `m15` on the workers, collect it and assess it against `m14c`. The wider
        heads split: they gain on drawn galaxies and lose on client galaxies. Paired by
        galaxy over the three seeds, `m15`'s best leads `m14c`'s by 0.010 on held out
        drawn galaxies (standard error 0.002), which clears the bar, and trails by 0.068
        on held out client galaxies (0.014), 0.047 on the training field's client galaxies
        (0.012) and 0.011 on the hard matches (0.006). Every seed trails on client
        galaxies, s0 by 0.144, and s0 loses 11 of the 100 held out client games where
        `m14c`'s s0 loses 1. Hard scores run 0.568 to 0.610 against 0.593 to 0.605. The
        RTX machine trained s0 and s1 in 6.6 and 6.8 hours, LAPTOP2 s2 in 4.7
  - [x] Play `m15` and `m14c` head to head, each with its own colony and food lists: the
        lists are module tables in `sim/learn.py`, so `m14c` loaded beside `m15` reads its
        old choices as the new ones. `sim/duel.py` plays them, `m14c` with `:narrow`, which
        replays its assessment exactly. On the 50 client galaxies and the Single Player
        galaxy from both seats, `m15`'s best scores -0.085 per galaxy against `m14c`'s
        (standard error 0.013, three seeds) and wins 48 to 49 of 102 games a seed. s0 and
        s1 pick their last iteration as best
- **Why m15 loses client galaxies** (4 December 2026). Every held out client game either
  model loses is from seat 1, and `m15` sits on 1 to 3 planets for all 600 turns where
  `m14c` breaks out near turn 275 and ends on 130. `m15`'s first colony lands later, its
  third resource runs out on scouts before a second colony ship, and no planet it holds
  makes more. It loses no planets doing it: the rival outgrows it.
  - **The food head does it.** `m15`'s best replayed with one list from before m15, paired
    by galaxy over the three seeds against `m15` as trained:

    | Lists | Held out client | Held out drawn |
    |---|---|---|
    | Food from before m15 | +0.054 (0.012) | -0.008 (0.003) |
    | Colony from before m15 | -0.008 (0.002) | |
    | Both from before m15 | +0.042 (0.015), s0 and s2 | |

    The old food list wins back most of the client gap and gives up the drawn gain; the old
    colony list loses a little on both. With the old food list `m15` loses 0 to 4 client
    games a seed, as `m14c` loses 1, and loses 4 to 13 times the citizens: 1.6 is a trade
    of growth for safety, taken on every decision whatever the galaxy
  - Training plays only drawn galaxies (6 to 12 suns a civ), so the client galaxies' seat 1
    start, short of the third resource, never teaches the head when 1.6 costs too much
  - [x] Pick the next run: the food list capped at 1.2 with the wide colony list; each
        resource's stock in the state, where it reads only the log of their sum, so the
        head can see the third resource run short; or client-built galaxies in training, which needs a set of
        its own, since `client` is assessed and `judge` validates. Both of the first two, as m16
  - [ ] Client-built galaxies in training, with a set of their own, if neither m16 arm wins
        back the client galaxies

## m16: the food cap, or each resource's stock (5 December 2026)

Two arms, each changing one thing from m15 and starting from that seed's m15 best,
100 iterations, seeds 0 to 2, the farmer heuristic, as Crucible jobs:

  - m16a: `--food-max 1.2`, food choices None, 0.4, 0.8, 1.0 and 1.2, the wide colony list.
    The saved models keep the list, so assessment plays them as trained
  - m16b: `--stocks`, the five resources in store as the row's last columns, all of
    m15's lists. Without the flag those weights stay zero, so m16a and every older
    model plays as before; m15 and m14c replay their assessed games exactly

  - [x] Assess both arms, and play each against m14c and m15 head to head
        (`sim/duel.py duel`), the client and drawn galaxies apart, with citizens lost.
        Five runs; m16b_s2 lost its first attempt to the 06:00 stop and trains again
  - [ ] Collect m16b_s2 from Crucible (`crucible collect m16b_s2`) and fold it into m16b's
        means; its retry was due about 17:10 on 5 December

Assessment, best models, the mean over seeds (m16b over s0 and s1), margin and citizens lost:

| Arm | Held out, client | Held out, drawn | Hard |
|---|---|---|---|
| m14c | +0.867, 1068 | +0.757, 2359 | +0.601, 948 |
| m15 | +0.800, 212 | +0.767, 1351 | +0.590, 460 |
| m16a | +0.845, 984 | +0.761, 2068 | +0.604, 739 |
| m16b | +0.782, 350 | +0.770, 2014 | +0.592, 614 |

Head to head, best against best of the same seed, client galaxies and Single Player, both seats:

| Arm | Against m14c | Against m15 |
|---|---|---|
| m16a | +0.030 (se 0.009), every seed ahead | +0.101 (se 0.012), every seed ahead |
| m16b | -0.063 (se 0.016) | +0.001 (se 0.010) |

  - m16a wins back the client galaxies and beats both parents head to head, but loses
    citizens near m14c's rate; the food cap gives up most of what 1.6 saved
  - Seed 0 is the weak client seed in both m15 and m16a (+0.721, +0.781 held out)
  - m16b plays like m15: the stocks change neither the client galaxies nor citizens lost
  - [ ] Tune from m16a, the winner, in a later version: a food list capped at 1.4, between
        m16a's citizens lost and m15's; or citizens lost in the reward

## m16a against Stranger in the sandbox (5 December 2026)

Stranger is Elder Race's chosen civ name, the human leading the live sandbox. Its turns
were read from the store and loaded with `sim/load.py`; m16a_s1 played Stranger's seat
in the sim from the turns below to turn 291, the other civs played by
`expand/hulls > war@120`, `farmer` or `expand/economy > war@140`. Planets and citizens:

| Turn | 50 | 100 | 150 | 200 | 250 | 291 |
|---|---|---|---|---|---|---|
| Stranger | 3, 35 | 15, 169 | 17, 341 | 39, 660 | 42, 1004 | 53, 1198 |
| m16a_s1 from turn 13 | 3, 26 | 5, 49 | 12 to 13, 120 | 22 to 23, 230 | 31 to 38, 400 | 32 to 45, 476 to 574 |
| from Stranger's turn 100 | | | 24 to 26, 285 | 45 to 47, 525 | 64 to 70, 840 | 79 to 88, 1092 to 1169 |
| from Stranger's turn 200 | | | | | 57, 848 | 61 to 62, 1000 |

  - From Stranger's own start the model loses: 5 planets at turn 100 against 15. It takes the
    defend posture from turn 25 to about 85 with nobody attacking, builds few colony ships, and
    spends its radioactives, which no planet it holds produces, from 260 to 19
  - From Stranger's later positions it outgrows Stranger in planets
  - The sim grows fewer citizens a planet than the client did: from turn 200 the model ends with
    more planets but fewer citizens, so planets are the fairer measure
  - The rivals are scripted stand-ins for the real players
  - m14c, m15 and the other m16a seeds from turn 13 end on 30 to 52 planets and 476 to 655 citizens
  - [ ] Win the sandbox start: a late joiner among settled neighbours, a start training never plays

Why the model is slow from Stranger's start:

  - The sim's build rules match the client's: a planet's progress a turn is its workers times
    the worker yield less corruption, and colony ships finish at `economy.ship_cost`
  - No fixed strategy does better: by turn 100 `expand/hulls` holds 4 planets, `farmer` 6, with
    ship resources charged or not
  - Stranger stacks farms: 2 on the homeworld by turn 20, 5 by 60, 7 by 100, so a farmer feeds
    9 to 11 citizens. Planets alternate all farmers, refilling the food store for a birth in 2 to 4
    turns, with nearly all workers while a colony ship builds, done in 2 to 3 turns
  - The model's homeworld has 1 farm at turn 100, farmer yield 40 against Stranger's 110, and
    14 citizens against 28. `strategy.BUILDS` holds at most 4 farms, defend's list none, and the
    steward keeps a steady food margin, so a 12-citizen planet has 3 workers and a colony ship
    takes 10 turns or more
  - The live referee charges no ship resources: the client takes them from a submission and
    the next turn has them back (SpaceInvaders turn 281, Beta 282, Elder Race 284), so every
    multiplayer ship is free. It does not explain the gap above
  - [ ] Planet management as good as Stranger's: farms with population and staffing in bursts,
        from a new build list, a better steward, or the governor

## The farm list and the homeworld dialog (5 December 2026)

`learn.py --farm` adds `strategy.FARM_FIRST` to the builds head: farms first, one for every
4 citizens and ahead of ships, workers off the farms while a colony or facility builds on a
half-full food store, and idle planets all farmers. Older models replay exactly. m16a_s1 forced
onto it from Stranger's start, with Stranger's customised homeworld rates, planets and citizens
at turn 291:

| Rival | m16a_s1's lists | the farm list |
|---|---|---|
| `expand/hulls > war@120` | 58, 722 | 52, 534 |
| `farmer` | 41, 629 | 40, 503 |
| `expand/economy > war@140` | 48, 675 | 50, 529 |

  - Farms cost production and space early and hold food flat, so citizens grow slower. The
    list stays behind `--farm`, off by default

Stranger confirmed "Customize Your Home World" on turn 46: food 32 to 37, production 30 to 50,
science 40 to 25 and space 300 to 450, the galaxy's 30 changes. The sim loaded every homeworld
as it was generated, so no model ever customised. It now does:

  - `orders.customise_home` is the `homeworld` order, checked as
    `merge_orders.homeworld_acceptable` checks it: once, the homeworld only, rates within
    25..80, 5 space a change, the galaxy's changes spent exactly
  - `strategy.home_order` takes science to 25 and spends what that frees and the galaxy's
    changes on food, production and space as 5, 20 and 20, Stranger's split. Every `Player`
    confirms it on its first turn; `Player.home_shares = None` keeps the homeworld as loaded
  - The loader reads the dialog's flag and `GSET.homeworld_changes`; drawn galaxies copy them

From turn 13 with every civ customising, planets and citizens:

| Turn | 50 | 100 | 150 | 200 | 250 | 291 |
|---|---|---|---|---|---|---|
| Stranger | 3, 35 | 15, 169 | 17, 341 | 39, 660 | 42, 1004 | 53, 1198 |
| m16a_s1 | 3, 26 | 10, 76 | 17, 162 | 32 to 34, 320 | 42 to 43, 528 | 42 to 60, 649 to 747 |

| At turn 291 | `expand/hulls` | `farmer` | `expand/economy` |
|---|---|---|---|
| m16a_s1 | 59, 730 | 42, 649 | 60, 747 |
| m16a_s0 | 52, 705 | 46, 670 | 51, 699 |
| m15_s0 | 55, 806 | 46, 746 | 57, 805 |
| `farmer` | 43, 522 | 33, 461 | 43, 522 |

  - With the dialog the model matches Stranger's planets against the expand rivals and falls
    short against `farmer`; citizens stay below Stranger's, as the sim grows fewer a planet
  - Every assessment before this was without the dialog
  - In `test_strategy`'s war game the customised fleet holds the rival's orbit on turn 170
    against 241, and ends with 16 warships against 45, so that check now asks for 15
  - [ ] Reassess m14c, m15 and m16a with the homeworld dialog before picking a model for the game
  - [ ] The homeworld split as a head the strategist chooses, or the best fixed split from a sweep
  - [ ] The civilization dialog too: Stranger spent the 5 trait changes on turn 46 on food
        output 8, production output 8 and ship speed 13; the sim's civs keep the traits they load
  - [ ] The admiral stops crewing warships once a mission's orbit is held, and troopers fill only
        from soldiers on the rally or muster planet, so a held orbit can wait 100 turns to land
