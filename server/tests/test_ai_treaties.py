"""
test_ai_treaties.py: the bot accepts what costs nothing and declines the rest
=============================================================================
    server\\.venv\\Scripts\\python.exe server\\tests\\test_ai_treaties.py

`diplomacy.judge` holds the rule (Robert, 26 and 28 November 2026): mutual
sharing, an alliance and a cease-fire or peace are accepted when nothing is
paid; credits, resources, an unnamed item or a one-sided share are declined,
and sharing or an alliance with a civ at war is declined. `diplomacy.run`
answers only pending treaties proposed to the bot.

The galaxy and the engine are stand-ins, so no client is needed. The client
side is checked live (Report §14, "The bots answer treaties").
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'client', 'dev_tools', 'ai_player'))

import diplomacy as dp                                          # noqa: E402

PASS, FAIL = [], []
LOS, MAP, BR = 'ShareLineOfSight', 'ShareGalaxyMap', 'ShareBattleReports'


def check(name, got, want):
    (PASS if got == want else FAIL).append(name)
    print(f'  {"ok  " if got == want else "FAIL"}  {name}')
    if got != want:
        print(f'          wanted {want!r}, got {got!r}')


def verdict(kind, demands, offers, at_war=False):
    return dp.judge(kind, demands, offers, at_war)[0]


def test_judge():
    print('the rule')
    A, D = dp.ACCEPT, dp.DECLINE
    check('an alliance sharing sight both ways is accepted',
          verdict(dp.ALLIANCE, [LOS], [LOS]), A)
    check('a bare alliance is accepted', verdict(dp.ALLIANCE, [], []), A)
    check('an alliance carrying credits is declined',
          verdict(dp.ALLIANCE, [LOS], [LOS, 'CreditsLumpSum']), D)
    check('an alliance with a civ at war is declined',
          verdict(dp.ALLIANCE, [LOS], [LOS], at_war=True), D)
    check('mutual line of sight is accepted', verdict(dp.TRADE, [LOS], [LOS]), A)
    check('with a length, still accepted',
          verdict(dp.TRADE, [LOS], [LOS, 'TreatyLength']), A)
    check('every kind of sharing, both ways, is accepted',
          verdict(dp.TRADE, [LOS, MAP, BR], [BR, MAP, LOS]), A)
    check('sight given for nothing is declined', verdict(dp.TRADE, [LOS], []), D)
    check('sight taken for nothing is declined', verdict(dp.TRADE, [], [LOS]), D)
    check('map for sight is declined', verdict(dp.TRADE, [MAP], [LOS]), D)
    check('mutual sharing with a civ at war is declined',
          verdict(dp.TRADE, [LOS], [LOS], at_war=True), D)
    check('a trade of resources is declined',
          verdict(dp.TRADE, ['ResourcesLumpSum'], ['CreditsPerTurn']), D)
    check('credits offered for nothing are declined too',
          verdict(dp.TRADE, [], ['CreditsLumpSum']), D)
    check('an empty trade is declined', verdict(dp.TRADE, [], []), D)
    check('an item the bot cannot name is declined',
          verdict(dp.TRADE, [LOS, None], [LOS]), D)
    check('a cease-fire at war is accepted',
          verdict(dp.CEASE_FIRE, [], [], at_war=True), A)
    check('a peace is accepted', verdict(dp.PEACE, [], []), A)
    check('a peace that asks for credits is declined',
          verdict(dp.PEACE, ['CreditsLumpSum'], []), D)
    check('a peace with one-sided sharing is declined',
          verdict(dp.PEACE, [MAP], []), D)
    check('a war is never accepted', verdict(dp.WAR, [], []), D)


class Civ:
    def __init__(self, name):
        self.civ_name, self.addr = name, hash(name) & 0xFFFF


class Treaty:
    PENDING, BINDING, DECLINED = 0, 1, 2
    KINDS = {0: 'trade', 4: 'alliance'}

    def __init__(self, tid, proposer, recipient, kind, demands, offers,
                 status=0):
        self.id, self.proposer, self.recipient = tid, proposer, recipient
        self.kind, self.demands, self.offers = kind, demands, offers
        self.status = status


class Snap:
    def __init__(self, treaties):
        self.treaties = treaties


class Act:
    WAR = 1

    def __init__(self, war=()):
        self.war, self.done = set(war), []

    def relation(self, civ, other):
        return self.WAR if other.civ_name in self.war else 3

    def accept_treaty(self, civ, other, t):
        self.done.append(('accept', t.id))
        # The engine allows line of sight only between allies.
        return not (LOS in t.demands and other.civ_name == 'Stranger')

    def decline_treaty(self, civ, other, t):
        self.done.append(('decline', t.id))


def test_run():
    print('\nwhich treaties are answered')
    bot, human, third = Civ('BadGuy'), Civ('DemoPlayer'), Civ('Neighbor')
    snap = Snap([
        Treaty(1, human, bot, dp.ALLIANCE, [LOS], [LOS]),
        Treaty(2, human, bot, dp.TRADE, ['ResourcesLumpSum'], []),
        Treaty(3, bot, human, dp.TRADE, [LOS], [LOS]),
        Treaty(4, human, third, dp.ALLIANCE, [], []),
        Treaty(5, human, bot, dp.ALLIANCE, [], [], status=1),
        Treaty(6, third, bot, dp.TRADE, [LOS], [LOS]),
    ])
    act = Act(war={'Neighbor'})
    lines = []
    dp.run(snap, bot, act, log=lines.append)
    check('pending treaties to the bot are answered by the rule', act.done,
          [('accept', 1), ('decline', 2), ('decline', 6)])
    check('each answer is logged with its reason',
          len([ln for ln in lines if 'treaty #' in ln]), 3)

    print('\na treaty the engine will not accept')
    stranger = Civ('Stranger')
    act = Act()
    lines = []
    dp.run(Snap([Treaty(7, stranger, bot, dp.TRADE, [LOS], [LOS])]), bot, act,
           log=lines.append)
    check('is tried, then declined', act.done, [('accept', 7), ('decline', 7)])
    check('and the log says why',
          any('would not accept' in ln for ln in lines), True)


def main():
    test_judge()
    test_run()
    print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
