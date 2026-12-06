"""
ship_parts.py: the ship resources a design's parts cost

The client takes a design's resources from the civ's stock when a planet is
set to build it, the sum of its parts' metal, deuterium, radioactives, crystal
and exotics. The rows are the released content version's tables
(docs/CosmicSupremacy_Stat_Tables.md section 3), the ones every shipped mode
selects. Ids are a part's position, as a design's part lists store them, keyed
by `inject_design.PART_LISTS`; `list6` is shields. `sim/tables.py` carries the
same rows and `server/tests/test_ship_charge_merge.py` holds the two equal.
"""

RESOURCE_KINDS = 5

PART_RESOURCES = {
    'chassis': (
        (60, 0, 0, 0, 0),           # Shuttle
        (105, 0, 0, 0, 0),          # Corvette
        (200, 0, 0, 0, 0),          # Frigate
        (200, 0, 0, 125, 0),        # Destroyer
        (275, 0, 0, 250, 0),        # Cruiser
        (300, 0, 0, 450, 0),        # Battleship
    ),
    'scanners': (
        (2, 0, 0, 0, 0),            # Neutron Scanner
        (2, 0, 8, 0, 0),            # Tachyon Scanner
        (0, 0, 0, 20, 0),           # Subspace Scanner
        (10, 0, 0, 0, 10),          # Hyperspace Scanner
    ),
    'engines': (
        (4, 0, 6, 0, 0),            # Nuclear Drive
        (5, 15, 0, 0, 0),           # Fusion Drive
        (40, 0, 0, 40, 0),          # Quantum Drive
        (30, 0, 90, 0, 0),          # Gravity Drive
        (0, 20, 0, 10, 0),          # Anti-Matter Drive
        (0, 0, 50, 0, 10),          # Dark-Matter Drive
        (100, 0, 0, 0, 180),        # Singularity Drive
    ),
    'weapons': (
        (20, 0, 0, 0, 0),           # Mass Driver
        (4, 0, 6, 0, 0),            # Pulse Laser
        (30, 50, 0, 0, 0),          # Beam Laser
        (10, 0, 40, 0, 0),          # Proton Laser
        (30, 0, 0, 0, 0),           # Photon Cannon
        (40, 80, 0, 0, 0),          # Ion-Pulse Cannon
        (20, 0, 60, 0, 0),          # Proton Torpedo
        (10, 30, 0, 0, 0),          # Anti-Matter Torpedo
        (0, 140, 0, 60, 0),         # Particle Cannon
        (0, 0, 30, 0, 30),          # Wormhole Infiltrator
        (10, 40, 0, 0, 0),          # Fusion Bomb
        (0, 40, 160, 0, 0),         # Plasma Bomb
        (0, 60, 0, 20, 0),          # Anti-Matter Bomb
        (0, 0, 90, 0, 30),          # Dark-Matter Bomb
        (0, 0, 0, 50, 200),         # Planet Buster
    ),
    'modules': (
        (90, 0, 0, 0, 0),           # Colony Module
        (90, 0, 0, 0, 0),           # Troop Bay
        (100, 0, 0, 0, 0),          # Large Pilot Cabin
        (0, 0, 0, 90, 0),           # Cloaking Device
        (0, 0, 100, 0, 100),        # Bio Bombs
        (0, 80, 100, 100, 1000),    # Wormhole Generator
    ),
    'list6': (
        (20, 0, 0, 0, 0),           # Magneto Shield
        (0, 0, 0, 30, 0),           # Quantum Shield
        (0, 0, 40, 0, 0),           # Anti-Grav Shield
        (80, 0, 0, 60, 0),          # Gaussian Shield
        (0, 0, 60, 0, 20),          # Warp Shield
    ),
}


def design_resources(parts):
    """The resources a design costs, metal first, from its part lists
    (`{list: [part id]}`), or None when a part id is past its table."""
    total = [0] * RESOURCE_KINDS
    for key, ids in parts.items():
        table = PART_RESOURCES.get(key)
        if table is None:
            if ids:
                return None
            continue
        for pid in ids:
            if not 0 <= pid < len(table):
                return None
            total = [a + b for a, b in zip(total, table[pid])]
    return total
