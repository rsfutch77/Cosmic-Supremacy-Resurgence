# Colonize

Default governor for freshly colonized planets. Grows the colony to max population while hurrying everything and building from Queue Common. Once the population is large, it helps keep empire-wide money and resources up and specializes the planet's defense, resources and production by its name. Rebuilds buildings lost to bombing.

Source: Colonize 7 (23 Apr 2017), with the notes from Governor Colonize (written for version 4).

## Priorities

Rules run top to bottom and later rules win, so the top priority sits at the bottom of the governor.

1. Survival of the people on the planet
2. Survival of empire assets (money)
3. Man unmanned ships
4. Assign workers to builds in progress
5. Grow while not building
6. Fill production material stocks
7. Specialize defense by planet name
8. Specialize production by planet name
9. Research when nothing else applies

## Governor

- A line indented under an `If` or `While` belongs to it.
- `Group:` is a group condition; every rule indented under it is skipped when it fails.
- `and` adds a condition to the line above.
- `//` starts a note; notes are not part of the governor.

```
Automatically name Planet after System
Convert all Citizens to Farmers                                   // clean slate for the rules below
Set Recruitment Rate to 0%
While number of Scientists is lower than 25% of Population Limit  // tune by hand: extra science
    Convert a Farmer to a Scientist
While number of Bankers is lower than 5% of Population Limit      // tune by hand: extra money
    Convert a Farmer to a Banker

Group: If Current Turn is lower than 150                          // early: specialize at 69% pop
    If number of Citizens is higher than 69% of Population Limit
        Run Governor Spec Def                                     // defense by planet name
    If number of Citizens is higher than 69% of Population Limit
        Run Governor Spec Reso                                    // resource gathering by planet name
    If number of Citizens is higher than 69% of Population Limit
        Run Governor Spec Build                                   // production by planet name

Group: If Current Turn is higher than 149                         // late: specialize at 89% pop
    If number of Citizens is higher than 89% of Population Limit
        Run Governor Spec Reso
    If number of Citizens is higher than 89% of Population Limit
        Run Governor Spec Build
    If number of Citizens is higher than 89% of Population Limit
        Run Governor Spec Def

Run Governor Queue Common                                         // common queue for every colonized planet

Group: If number of Citizens is higher than 10
       and If Planet Name contains SC                             // SC: Ship-producing Colony, builds Colony ships
    Build Colony Ship

If number of Shipyards is lower than 1
    Build Shipyard
Hurry Current Production
Run Governor Growth                                               // not building and below max pop: build to max pop

Group: If number of Citizens is higher than 7
    Run Governor Check Def

Group: If number of Citizens is higher than 4
    Run Governor Check Build                                      // max workers while something is in production

Group: If Current Turn is lower than 100
       and If number of Citizens is higher than 7
    Run Governor Check Reso                                       // enough resources for ship production

Group: If Current Turn is higher than 99
       and If number of Citizens is higher than 14
    Run Governor Check Reso

Group: If number of Citizens is higher than 5                     // keep a few scientists on every planet
    While number of Scientists is lower than 15% of Population Count
          and while Current Turn is lower than 75                 // early science boost
        Convert a Citizen to a Scientist
    While number of Scientists is lower than 7% of Population Count
          and while Current Turn is higher than 74
        Convert a Citizen to a Scientist
    While number of Scientists is lower than 3% of Population Count
          and while Current Turn is higher than 149
        Convert a Citizen to a Scientist

Run Governor Man Ships                                            // man unmanned ships
While Empire is Low on Money                                      // protect the treasury
    Convert a Citizen to a Banker
Run Governor Check Food                                           // enough food to survive; last so it wins
```

## Open questions

- [ ] Banking fallback: if too few planets carry the PB tag, other planets should bank. Colonize runs twice a turn, so a first pass can set everyone to bankers and a second pass can adjust back. Today only "While Empire is Low on Money" converts citizens to bankers, near the end. Design the fallback and the threshold.
- [ ] Group extents: the 2017 export marks where a group starts but not where it ends. Two are guesses: whether `Build Shipyard` sits inside the SC group, and whether the scientist group ends before `Run Governor Man Ships`. Confirm once the governor is loaded into the game.
- [ ] Player docs: explain the `SC` tag to players, since they choose which forward colonies produce colony ships by naming them.

## Settled

- Colony-ship tag is `SC`: S for Ship-producing, C for Colony ship. A planet whose name contains `SC` builds colony ships once it has more than 10 citizens. Version 4 used `CS` and stopped before turn 75; version 7 has no turn limit.
- The scientist rules fall through on purpose: after turn 150 the 7% rule still applies and the 3% rule adds no one.
- Turn boundaries: each "higher than" turn is one below its "lower than" partner (74/75, 99/100, 149/150), so turns 75, 100 and 150 are covered. The 2017 version skipped both branches on those turns.
- Check Build runs above 4 citizens, where Queue Common starts building (a Farm above 4). Above 7, as Check Def runs, a planet of 5 to 7 citizens builds with no workers and never grows.
