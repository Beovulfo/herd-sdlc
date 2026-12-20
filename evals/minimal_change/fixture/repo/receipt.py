"""Receipt lines. Teh layout is fixed by the printer."""


def line(name, cents):
    return name.ljust(20) + ("%d.%02d" % (cents // 100, cents % 100)).rjust(8)
