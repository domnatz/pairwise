from random import Random


def demo_sources(seed: int = 42):
    rng = Random(seed)
    bank = []
    internal = []
    labels = (
        "Studio Alder",
        "Sierra Supply",
        "Elm and Oak",
        "Westport Design",
        "Fern Trading",
        "Cove Market",
        "Fieldwork Studio",
        "Juniper House",
        "Citrus Works",
        "Little Harbor",
        "Northline Coffee",
        "Vista Studio",
        "Grey Pine",
        "Bridgeway",
        "Copper Workshop",
        "Greenpoint Retail",
        "Beacon Craft",
        "Paper Finch",
        "Hillside Goods",
        "Bayside Studio",
        "Mosaic Supply",
        "Cedar Lab",
        "Arbor Design",
        "Prairie Coffee",
        "Common Goods",
        "Morrow House",
        "Point North",
        "Sunnyside Goods",
    )
    for index, label in enumerate(labels, 1):
        amount = f"{rng.randrange(850, 10500)}.{rng.choice(('00', '25', '50', '75'))}"
        bank.append((f"2026-11-{1 + index % 22:02}", f"PMT-{1000 + index}", label, amount, "PHP"))
        internal.append(
            (
                f"2026-11-{1 + index % 22:02}",
                f"pmt {1000 + index}",
                f"{label} invoice payment",
                amount,
                "PHP",
            )
        )
    bank += [
        ("2026-11-24", "ACH-41", "Meridian Workshop settlement", "7350.00", "PHP"),
        ("2026-11-25", "ACH-42", "Bluewater Supply deposit", "2800.00", "PHP"),
        ("2026-11-25", "SW-21", "Oakvale Office equipment", "2020.00", "PHP"),
        ("2026-11-26", "ACH-43", "Cobalt Logistics payout", "12540.00", "PHP"),
        ("2026-11-26", "DT-08", "Northstar Materials", "-6800.00", "PHP"),
        ("2026-11-27", "DUP-21", "Lotus Properties payment", "16200.00", "PHP"),
        ("2026-11-27", "DUP-21", "Lotus Properties payment", "16200.00", "PHP"),
        ("2026-11-28", "M-91", "Evergreen Studio", "3120.00", "PHP"),
        ("2026-11-31", "INVALID-1", "Invalid posting date", "100.00", "PHP"),
    ]
    internal += [
        ("2026-11-23", "INV-41", "Meridian Workshop settlement received", "7350.00", "PHP"),
        ("2026-11-25", "INV-42", "Bluewater Supply deposit", "2800.00", "PHP"),
        ("2026-11-25", "INV-52", "Bluewater Supply deposit", "2800.00", "PHP"),
        ("2026-11-25", "ORD-1", "Equipment supplier", "2020.00", "PHP"),
        ("2026-11-27", "DUP-21", "Lotus Properties payment", "16200.00", "PHP"),
        ("2026-11-28", "M-91", "Evergreen Studio", "3000.00", "PHP"),
        ("2026-11-29", "ONLY-8", "East Market additional invoice", "6350.00", "PHP"),
    ]
    return bank, internal
