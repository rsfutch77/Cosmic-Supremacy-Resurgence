"""
diplomacy.py: the bot answers the treaties proposed to it

A fair trade is hard to judge, so the bot takes only what costs nothing
(Robert, 26 and 28 November 2026):

  * a sharing treaty (line of sight, battle reports, galaxy map, wormholes),
    when every kind shared is shared both ways, nothing is paid, and the two
    civs are not at war;
  * an alliance on the same terms;
  * a cease-fire or a peace when nothing is paid, sharing both ways if any.

Anything that names credits or resources, an item the bot cannot name, or a
one-sided share is declined. A war is never pending, so never answered.

The answer goes through the engine's own accept and decline (`remote.py`), as
the treaty screen's response does, so the engine checks the terms itself. The
engine allows line of sight only between allies ("Sharing Line-Of-Sight is
only available to allies", `0x55DD00`) and checks both sides' means; a treaty
it refuses to accept is declined.
"""

SHARING = frozenset({"ShareLineOfSight", "ShareBattleReports",
                     "ShareGalaxyMap", "ShareWormhole"})
PAYMENT = frozenset({"CreditsLumpSum", "CreditsPerTurn", "ResourcesLumpSum",
                     "ResourcesPerTurn"})
LENGTH = "TreatyLength"

TRADE, WAR, CEASE_FIRE, PEACE, ALLIANCE = 0, 1, 2, 3, 4
ACCEPT, DECLINE = "accept", "decline"


def judge(kind, demands, offers, at_war):
    """(ACCEPT or DECLINE, why) for a treaty proposed to the bot.

    `demands` are the item class names the bot would give, `offers` what the
    proposer would give; None is an item the bot could not name.
    """
    items = list(demands) + list(offers)
    paid = sorted({i for i in items if i in PAYMENT})
    if paid:
        return DECLINE, f"it names {', '.join(paid)}"
    unknown = [i for i in items if i not in SHARING and i != LENGTH]
    if unknown:
        return DECLINE, f"it holds an item the bot does not take: {unknown}"
    give = {i for i in demands if i in SHARING}
    get = {i for i in offers if i in SHARING}
    if give != get:
        return DECLINE, (f"the sharing is one-sided: gives "
                         f"{sorted(give) or 'nothing'}, gets "
                         f"{sorted(get) or 'nothing'}")
    if kind in (CEASE_FIRE, PEACE):
        return ACCEPT, "nothing is paid"
    if kind == ALLIANCE:
        if at_war:
            return DECLINE, "the two are at war; a cease-fire comes first"
        return ACCEPT, "an alliance with nothing paid"
    if kind == TRADE:
        if not give:
            return DECLINE, "a trade that shares nothing"
        if at_war:
            return DECLINE, "the two are at war"
        return ACCEPT, f"mutual sharing of {', '.join(sorted(give))}"
    return DECLINE, f"kind {kind} is not one the bot answers yes"


def run(snap, civ, act, log=print):
    """Answer every pending treaty proposed to `civ`."""
    for t in snap.treaties:
        if t.status != t.PENDING or t.recipient is not civ:
            continue
        other = t.proposer
        if other is None or other is civ:
            continue
        at_war = act.relation(civ, other) == act.WAR
        verdict, why = judge(t.kind, t.demands, t.offers, at_war)
        log(f"  treaty #{t.id} from {other.civ_name!r}, "
            f"{t.KINDS.get(t.kind, t.kind)}: {verdict}, {why}")
        if verdict == ACCEPT:
            # The engine checks the terms again: line of sight is only for
            # allies, and either side's means can fall short. A treaty it will
            # not accept is declined rather than left to ask every turn.
            if act.accept_treaty(civ, other, t) is False:
                log(f"  treaty #{t.id}: the engine would not accept it, so "
                    f"it is declined")
                act.decline_treaty(civ, other, t)
        else:
            act.decline_treaty(civ, other, t)
