"""Second, independent solution of every numeric train/validation question of TR-RouteBench.

The stored golds come from formulas that a language model wrote together with the question
templates. Here each template variant is solved again from the question text alone. A solver gets
the numbers in the order they appear in the text, so its parameter names say what each number
means. Answers are exact fractions. They are rounded only where the question asks for it or where
only whole units make sense ("how many racks are needed").

The first solution is the most literal reading. `other_readings` holds the answers of further
readings that the wording allows; `scripts.fix_numeric_golds` decides what to do with them.

Keys are the template number plus `e`, `m` or `h` (easy, medium, hard). Test templates are not
covered: they were not opened for this work.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from fractions import Fraction

from sayzek.sim.b0_b1 import RouteItem

Solver = Callable[..., Fraction]

_NUMBER_RE = re.compile(r"\d+(?:[.,:]\d+)*")


@dataclass(frozen=True)
class Solution:
    """The literal answer of a template variant and the answers of other possible readings."""

    solve: Solver
    other_readings: Mapping[str, Solver] = field(default_factory=dict)


# --- Building blocks ---------------------------------------------------------------


def less(percent: Fraction) -> Fraction:
    """Factor that remains after a loss or discount of `percent`."""
    return 1 - percent / 100


def more(percent: Fraction) -> Fraction:
    """Factor after a tax or increase of `percent`."""
    return 1 + percent / 100


def share(percent: Fraction) -> Fraction:
    """`percent` as a fraction."""
    return percent / 100


def up(value: Fraction) -> Fraction:
    """Round up to a whole number."""
    return Fraction(math.ceil(value))


def down(value: Fraction) -> Fraction:
    """Round down to a whole number."""
    return Fraction(math.floor(value))


def nearest(value: Fraction) -> Fraction:
    """Round to the nearest whole number, halves up."""
    return Fraction(math.floor(value + Fraction(1, 2)))


def excess(value: Fraction) -> Fraction:
    """Amount above a limit; zero when the limit is not reached."""
    return max(Fraction(0), value)


def tiered(quantity: Fraction, *bands: tuple[Fraction, Fraction], rest: Fraction) -> Fraction:
    """Price `quantity` units: each `(size, price)` band in turn, then `rest` per unit."""
    total = Fraction(0)
    for size, price in bands:
        used = min(quantity, size)
        total += used * price
        quantity -= used
    return total + quantity * rest


def slots(minutes: Fraction, length: Fraction, pause: Fraction) -> Fraction:
    """Sessions of `length` minutes that fit into `minutes` with a pause between sessions."""
    return down((minutes + pause) / (length + pause))


def paid_months(full: Fraction, reduced: Fraction, cut: Fraction, total: Fraction) -> Fraction:
    """Months to pay: `full` months, then `reduced` months at `cut` percent off, then full."""
    first = min(full, total)
    second = min(reduced, total - first)
    return first + second * less(cut) + (total - first - second)


def _sessions(people: Fraction, hours: Fraction, minutes: Fraction, cap: Fraction) -> Fraction:
    """Sessions needed when groups of `cap` people each take an `hours`-long programme."""
    return up(people / cap) * up(hours * 60 / minutes)


def _worked_minutes(total: Fraction, every: Fraction, pause: Fraction) -> Fraction:
    """Working time when each `every` minutes of work are followed by a pause."""
    rounds = down(total / (every + pause))
    return rounds * every + min(total - rounds * (every + pause), every)


def _main_and_extra_checks(
    minutes: Fraction, length: Fraction, pause: Fraction, extra: Fraction
) -> Fraction:
    main = slots(minutes, length, pause)
    left = minutes - (main * (length + pause) - pause)
    return main + down(left / extra)


def _peak_bill(
    peak_price: Fraction,
    price: Fraction,
    limit: Fraction,
    fine: Fraction,
    peak: Fraction,
    normal: Fraction,
    excess_price: Fraction,
) -> Fraction:
    bill = peak * peak_price + normal * price
    return bill + excess(peak + normal - limit) * excess_price * share(fine)


def _basket_in_listed_order(*numbers: Fraction) -> Fraction:
    """Four products; the first `limit` units of the whole order cost full price."""
    *products, limit, cut = numbers
    total = Fraction(0)
    for count, price in zip(products[:4], products[4:], strict=True):
        full = min(count, limit)
        limit -= full
        total += full * price + (count - full) * price * less(cut)
    return total


def _basket_per_product(*numbers: Fraction) -> Fraction:
    """Four products; the first `limit` units of each product cost full price."""
    *products, limit, cut = numbers
    pairs = zip(products[:4], products[4:], strict=True)
    return sum(
        (tiered(count, (limit, price), rest=price * less(cut)) for count, price in pairs),
        Fraction(0),
    )


def _two_threshold_cost(
    count: Fraction,
    price: Fraction,
    low: tuple[Fraction, Fraction],
    high: tuple[Fraction, Fraction],
) -> Fraction:
    """`low` and `high` are `(threshold, discount)`; each discount starts above its threshold."""
    return tiered(
        count,
        (low[0], price),
        (high[0] - low[0], price * less(low[1])),
        rest=price * less(high[1]),
    )


_LAST_HOUR = "son çalışma saatinde mola yok"

SOLUTIONS: dict[str, Solution] = {
    # 002: delivery route, travel time in hours; minutes late; extra fleet hours
    "002e": Solution(lambda km, kmh, pause: km / kmh + pause / 60),
    "002m": Solution(
        lambda km, first, v1, v2, pause, promised: (
            (first / v1 + (km - first) / v2) * 60 + pause - promised * 60
        )
    ),
    "002h": Solution(
        lambda cars, days, km, kmh, pause, driver, fuel, longer: cars * days * longer / 60
    ),
    # 004: port energy, saving; two-band bill; grid consumption
    "004e": Solution(lambda kwh, cut: kwh * share(cut)),
    "004m": Solution(lambda limit, p1, p2, kwh: tiered(kwh, (limit, p1), rest=p2)),
    "004h": Solution(
        lambda kwh, cut, green: kwh * less(cut) * less(green),
        {
            "yenilenebilir pay ilk tüketimden": lambda kwh, cut, green: (
                kwh * (less(cut) - share(green))
            )
        },
    ),
    # 007: foreign-currency invoice with commission
    "007e": Solution(lambda eur, one, rate, fee: eur * rate * more(fee)),
    "007m": Solution(lambda usd, one, rate, fee, fixed: usd * rate * more(fee) + fixed),
    "007h": Solution(
        lambda eur, usd, eur_rate, usd_rate, fee, fixed, cut: (
            ((eur * eur_rate + usd * usd_rate) * more(fee) + 2 * fixed) * less(cut)
        )
    ),
    # 008: scanned library works
    "008e": Solution(lambda works, scanned: works * share(scanned)),
    "008m": Solution(
        lambda works, scanned, checked: works * (share(scanned) + less(scanned) * share(checked))
    ),
    "008h": Solution(
        lambda works, rejected, again: works * (less(rejected) * share(again) - share(rejected))
    ),
    # 010: waste subscription with quota
    "010e": Solution(lambda quota, fee, extra, kg: fee + excess(kg - quota) * extra),
    "010m": Solution(
        lambda quota, fee, extra, limit, added, kg: (
            fee + excess(kg - quota) * extra + excess(kg - limit) * added
        )
    ),
    "010h": Solution(
        lambda quota, fee, band, p1, p2, limit, fine, kg: (
            fee + tiered(excess(kg - quota), (band, p1), rest=p2) + excess(kg - limit) * share(fine)
        )
    ),
    # 014: training sessions, total minutes; days needed
    "014e": Solution(
        lambda people, minutes, cap, pause: up(people / cap) * (minutes + pause) - pause
    ),
    "014m": Solution(
        lambda hours, minutes, pause, daily: up(
            up(hours * 60 / minutes) / slots(daily * 60, minutes, pause)
        ),
        {
            "mola günlük sınıra dahil değil": lambda hours, minutes, pause, daily: up(
                up(hours * 60 / minutes) / down(daily * 60 / minutes)
            ),
            "molalı toplam süre / günlük sınır": lambda hours, minutes, pause, daily: up(
                (up(hours * 60 / minutes) * (minutes + pause) - pause) / (daily * 60)
            ),
        },
    ),
    "014h": Solution(
        lambda people, hours, minutes, cap, pause, daily: up(
            _sessions(people, hours, minutes, cap) / slots(daily * 60, minutes, pause)
        ),
        {
            "mola günlük sınıra dahil değil": lambda people, hours, minutes, cap, pause, daily: up(
                _sessions(people, hours, minutes, cap) / down(daily * 60 / minutes)
            ),
            "molalı toplam süre / günlük sınır": lambda people, hours, minutes, cap, pause, daily: (
                up(
                    (_sessions(people, hours, minutes, cap) * (minutes + pause) - pause)
                    / (daily * 60)
                )
            ),
            "oturum sayısı kişi-saatten": lambda people, hours, minutes, cap, pause, daily: up(
                up(people * hours * 60 / (minutes * cap)) / slots(daily * 60, minutes, pause)
            ),
        },
    ),
    # 016: tariff comparison, signed percentage change in the medium variant
    "016e": Solution(lambda kwh, cut: kwh * less(cut)),
    "016m": Solution(lambda kwh, price, lower, dearer: (less(lower) * more(dearer) - 1) * 100),
    "016h": Solution(lambda kwh, cut1, cut2, rise: kwh * less(cut1) * less(cut2) * more(rise)),
    # 018: production days; units needed per day to meet the deadline
    "018e": Solution(
        lambda units, minutes, hours, pause: nearest(units * minutes / (hours * (60 - pause))),
        {
            _LAST_HOUR: lambda units, minutes, hours, pause: nearest(
                units * minutes / (hours * 60 - (hours - 1) * pause)
            )
        },
    ),
    "018m": Solution(lambda units, minutes, hours, pause, upkeep, days: nearest(units / days)),
    "018h": Solution(lambda units, minutes, hours, pause, upkeep, days, cap: nearest(units / days)),
    # 019: net output with repaired rejects
    "019e": Solution(lambda rate, loss, hours: rate * hours * less(loss)),
    "019m": Solution(
        lambda rate, hours, faulty, repaired: (
            rate * hours * (less(faulty) + share(faulty) * share(repaired))
        )
    ),
    "019h": Solution(
        lambda r1, r2, r3, loss1, loss2, loss3, hours, repaired: (
            hours
            * (
                r1 * (1 - share(loss1) * less(repaired))
                + r2 * (1 - share(loss2) * less(repaired))
                + r3 * (1 - share(loss3) * less(repaired))
            )
        )
    ),
    # 022: recycling capacity in percent; kg left outside; size of the time difference in hours
    "022e": Solution(lambda kg, capacity: kg / capacity * 100),
    "022m": Solution(lambda kg, days, daily, zero: excess(kg - days * daily)),
    "022h": Solution(
        lambda kg, shifts, hours, pause, rate, workers: abs(
            kg / (rate * workers) - shifts * (hours - pause / 60)
        )
    ),
    # 023: net tonnes loaded
    "023e": Solution(lambda rate, loss, hours: rate * hours * less(loss)),
    "023m": Solution(
        lambda shifts, rate, hours, loss, days: shifts * rate * hours * days * less(loss)
    ),
    "023h": Solution(
        lambda r1, loss1, h1, r2, loss2, h2, r3, loss3, h3: (
            r1 * h1 * less(loss1) + r2 * h2 * less(loss2) + r3 * h3 * less(loss3)
        )
    ),
    # 024: kitchen shift handover
    "024e": Solution(lambda portions, handed_over: portions - handed_over),
    "024m": Solution(lambda start, rise, drop: start + rise - drop),
    "024h": Solution(
        lambda tasks, food_safety: tasks * (share(food_safety) - less(food_safety)),
        {
            "farkın büyüklüğü": lambda tasks, food_safety: abs(
                tasks * (share(food_safety) - less(food_safety))
            )
        },
    ),
    # 026: booking subscriptions with quota
    "026e": Solution(
        lambda plans, p1, q1, p2, q2, p3, q3, extra, booked: min(
            p1 + excess(booked - q1) * extra,
            p2 + excess(booked - q2) * extra,
            p3 + excess(booked - q3) * extra,
        )
    ),
    "026m": Solution(
        lambda fee, quota, quota_again, extra, pack, size, booked, packs: (
            fee + packs * pack + excess(booked - quota - packs * size) * extra
        )
    ),
    "026h": Solution(
        lambda fee, quota, extra, pack, size, booked, packs: (
            fee + packs * pack + excess(booked - quota - packs * size) * extra
        )
    ),
    # 027: net output after one, two or three losses
    "027e": Solution(lambda units, loss: units * less(loss)),
    "027m": Solution(lambda units, loss1, loss2: units * less(loss1) * less(loss2)),
    "027h": Solution(
        lambda units, loss1, loss2, loss3: units * less(loss1) * less(loss2) * less(loss3)
    ),
    # 029: repair invoice with discount and VAT
    "029e": Solution(lambda count, part, labour, cut: count * (part + labour) * less(cut)),
    "029m": Solution(
        lambda count, part, labour, cut, vat: count * (part + labour) * less(cut) * more(vat)
    ),
    "029h": Solution(
        lambda count, part, labour, cut1, cut2, vat: (
            count * (part + labour) * less(cut1) * less(cut2) * more(vat)
        )
    ),
    # 033: storage contract; the discounted months may reach past the end of the contract
    "033e": Solution(
        lambda fee, full, reduced, cut, total: fee * paid_months(full, reduced, cut, total)
    ),
    "033m": Solution(
        lambda price, pallets, full, reduced, cut, vat, total: (
            price * pallets * paid_months(full, reduced, cut, total) * more(vat)
        )
    ),
    "033h": Solution(
        lambda price, pallets, full, reduced, cut, fixed, vat, total, digits: (
            (price * pallets * paid_months(full, reduced, cut, total) + fixed * total) * more(vat)
        )
    ),
    # 034: bus trips in minutes
    "034e": Solution(lambda km, kmh, pause: km / kmh * 60 + pause),
    "034m": Solution(lambda lines, trips, km, kmh, pause: lines * trips * (km / kmh * 60 + pause)),
    "034h": Solution(
        lambda cars, trips, km, kmh, pause, delay: trips * (km / kmh * 60 + pause + delay)
    ),
    # 035: food production with hourly maintenance
    "035e": Solution(lambda rate, loss, hours: rate * hours * less(loss)),
    "035m": Solution(lambda rate, loss, hours: rate * hours * less(loss)),
    "035h": Solution(
        lambda rate, loss, hours, pause: rate * hours * (1 - pause / 60) * less(loss),
        {
            _LAST_HOUR: lambda rate, loss, hours, pause: (
                rate * (hours - (hours - 1) * pause / 60) * less(loss)
            )
        },
    ),
    # 036: tenders delivered, not delivered, left over
    "036e": Solution(lambda tenders, done: tenders * share(done)),
    "036m": Solution(lambda tenders, done: tenders * less(done)),
    "036h": Solution(lambda tenders, done, cancelled: tenders * less(done) * less(cancelled)),
    # 037: spare parts
    "037e": Solution(lambda count, price: count * price),
    "037m": Solution(lambda count, price, cut: count * price * less(cut)),
    "037h": Solution(
        lambda n1, p1, n2, p2, vat, cut: (n1 * p1 + n2 * p2) * more(vat) * less(cut),
        {
            "KDV ve indirim aynı tutardan": lambda n1, p1, n2, p2, vat, cut: (
                (n1 * p1 + n2 * p2) * more(vat - cut)
            )
        },
    ),
    # 038: calibration measurements that fit into the time
    "038e": Solution(lambda minutes, length, pause: slots(minutes, length, pause)),
    "038m": Solution(_main_and_extra_checks),
    "038h": Solution(
        lambda minutes, length, pause, setup, cleaning: slots(
            minutes - setup - cleaning, length, pause
        )
    ),
    # 039: net output; the return rate applies to the scrapped units
    "039e": Solution(lambda rate, hours, loss: rate * hours * less(loss)),
    "039m": Solution(
        lambda rate, hours, loss, returned: (
            rate * hours * (less(loss) - share(loss) * share(returned))
        ),
        {
            "iadeler firenin içinde zaten düşülmüş": lambda rate, hours, loss, returned: (
                rate * hours * less(loss)
            )
        },
    ),
    "039h": Solution(
        lambda rate, hours, loss, returned, reworked: (
            rate * hours * (less(loss) + share(loss) * share(returned) * share(reworked))
        )
    ),
    # 041: online shop price, return fees, profit
    "041e": Solution(lambda price, cut, vat: price * less(cut) * more(vat)),
    "041m": Solution(lambda fee, premium, count, value: count * (fee + share(premium) * value)),
    "041h": Solution(
        lambda count, cost, damaged, price, commission: (
            count * (less(damaged) * price * less(commission) - cost)
        )
    ),
    # 042: kilograms handled; the daily amount per shift does not depend on the breaks
    "042e": Solution(lambda crates, kg: crates * kg),
    "042m": Solution(lambda crates, kg, loss: crates * kg * less(loss)),
    "042h": Solution(lambda crates, kg, shifts, pause, length: crates * kg / shifts),
    # 043: packages produced and shipped
    "043e": Solution(lambda machines, rate, hours: machines * rate * hours),
    "043m": Solution(lambda machines, rate, hours, loss: machines * rate * hours * less(loss)),
    "043h": Solution(
        lambda machines, rate, hours, days, loss, shipped: (
            machines * rate * hours * days * less(loss) * share(shipped)
        )
    ),
    # 045: return freight in weight bands
    "045e": Solution(lambda limit, p1, p2, kg: tiered(kg, (limit, p1), rest=p2)),
    "045m": Solution(lambda b1, p1, b2, p2, p3, kg: tiered(kg, (b1, p1), (b2, p2), rest=p3)),
    "045h": Solution(
        lambda b1, p1, b2, p2, p3, vat, kg: tiered(kg, (b1, p1), (b2, p2), rest=p3) * more(vat)
    ),
    # 046: import cost; storage is a percentage of the duty
    "046e": Solution(
        lambda duty, freight, insurance, storage: duty * more(storage) + freight + insurance
    ),
    "046m": Solution(
        lambda duty, freight, insurance, storage, vat: (
            (duty * more(storage) + freight + insurance) * more(vat)
        )
    ),
    "046h": Solution(
        lambda d1, f1, i1, d2, f2, i2, d3, f3, i3, storage, vat: (
            ((d1 + d2 + d3) * more(storage) + f1 + f2 + f3 + i1 + i2 + i3) * more(vat)
        )
    ),
    # 048: concrete poured; wages
    "048e": Solution(lambda morning, evening: morning + evening),
    "048m": Solution(lambda w1, m1, w2, m2: w1 * m1 + w2 * m2),
    "048h": Solution(
        lambda h1, w1, p1, h2, w2, p2, overtime, rate: h1 * w1 * p1 + h2 * w2 * p2 + overtime * rate
    ),
    # 049: training cost per person; the hard question does not say what its percentages are of
    "049e": Solution(lambda cost, people, cut: cost / people * less(cut)),
    "049m": Solution(
        lambda cost, covered, people, tax: cost * less(covered) / people * more(tax),
        {
            "vergi şirket payı düşülmeden": lambda cost, covered, people, tax: (
                cost / people * (less(covered) + share(tax))
            )
        },
    ),
    "049h": Solution(
        lambda cost, n1, s1, n2, s2, s3, people, tax: (
            cost * tiered(people, (n1, share(s1)), (n2, share(s2)), rest=share(s3)) * more(tax)
        ),
        {
            "yüzdeler grupların maliyet payı": lambda cost, n1, s1, n2, s2, s3, people, tax: (
                cost * share(s1 + s2 + s3) * more(tax)
            ),
            "maliyetin tamamı dağıtılır": lambda cost, n1, s1, n2, s2, s3, people, tax: (
                cost * more(tax)
            ),
        },
    ),
    # 050: waste per hour; additional vehicles needed
    "050e": Solution(lambda kg, hours: kg * hours),
    "050m": Solution(
        lambda kg, hours, pause: nearest(kg / (hours * (1 - pause / 60))),
        {
            "mola düşülmez": lambda kg, hours, pause: nearest(kg / hours),
            _LAST_HOUR: lambda kg, hours, pause: nearest(kg / (hours - (hours - 1) * pause / 60)),
        },
    ),
    "050h": Solution(
        lambda target, cars, rate, hours, pause: excess(
            up(target / (rate * hours * (1 - pause / 60))) - cars
        ),
        {
            _LAST_HOUR: lambda target, cars, rate, hours, pause: excess(
                up(target / (rate * (hours - (hours - 1) * pause / 60))) - cars
            )
        },
    ),
    # 051: net produce; the cooperative takes in the same amount every day
    "051e": Solution(lambda crates, loss: crates * less(loss)),
    "051m": Solution(lambda rate, hours, loss: rate * hours * less(loss)),
    "051h": Solution(
        lambda kg, loss1, loss2: kg * (less(loss1) + less(loss2)),
        {
            "tek parti iki gün üst üste fire verir": lambda kg, loss1, loss2: (
                kg * less(loss1) * less(loss2)
            ),
            "ilk günün partisi ikinci gün de fire verir": lambda kg, loss1, loss2: (
                kg * less(loss2) * (1 + less(loss1))
            ),
        },
    ),
    # 052: lighting energy; percentages rounded as asked
    "052e": Solution(lambda kwh, cut: kwh * less(cut)),
    "052m": Solution(lambda a, b: nearest((b - a) / b * 100)),
    "052h": Solution(
        lambda day_price, night_price, kwh, day: nearest(
            (less(day) * night_price / (share(day) * day_price) - 1) * 100
        )
    ),
    # 053: course fees
    "053e": Solution(lambda cost, people: cost / people),
    "053m": Solution(lambda fixed, each, people: fixed / people + each),
    "053h": Solution(
        lambda n1, p1, n2, p2, p3, people: tiered(people, (n1, p1), (n2, p2), rest=p3)
    ),
    # 054: minutes per team member
    "054e": Solution(lambda jobs, people, minutes: jobs / people * minutes),
    "054m": Solution(lambda jobs, people, minutes, added: jobs / people * (minutes + added)),
    "054h": Solution(
        lambda jobs, people, minutes, added, meeting: jobs / people * (minutes + added) + meeting
    ),
    # 056: customs quantities
    "056e": Solution(lambda kg, loss, exported: kg * less(loss) * share(exported)),
    "056m": Solution(lambda lots, kg, damaged, held: lots * kg * less(damaged) * less(held)),
    "056h": Solution(
        lambda kg, loss_a, tax_a, loss_b, tax_b: (
            kg * abs(less(loss_a) * share(tax_a) - less(loss_b) * share(tax_b))
        )
    ),
    # 057: cutting stock; the texts say "15 kadarı" without a percent sign
    "057e": Solution(
        lambda metres, loss, piece: down(metres * less(loss) / piece),
        {"fire yüzde değil metre": lambda metres, loss, piece: down((metres - loss) / piece)},
    ),
    "057m": Solution(
        lambda panels, loss, per_stop, ordered: down((panels * less(loss) + ordered) / per_stop)
    ),
    "057h": Solution(
        lambda budget, loss, offcut, price, ordered, cut: (
            down((budget * less(loss + offcut) - ordered * price * less(cut)) / price) + ordered
        ),
        {
            "ek sipariş bütçe dışından": lambda budget, loss, offcut, price, ordered, cut: (
                down(budget * less(loss + offcut) / price) + ordered
            )
        },
    ),
    # 061: base-station upkeep; the price bands restart in every region
    "061e": Solution(lambda regions, stations, price, cut: regions * stations * price * less(cut)),
    "061m": Solution(
        lambda regions, stations, band, p1, p2, cut: (
            regions * tiered(stations, (band, p1), rest=p2) * less(cut)
        ),
        {
            "kademe bütün istasyonlara bir kez": lambda regions, stations, band, p1, p2, cut: (
                tiered(regions * stations, (band, p1), rest=p2) * less(cut)
            )
        },
    ),
    "061h": Solution(
        lambda regions, stations, b1, p1, b2, p2, p3, fixed, cut: (
            regions * (tiered(stations, (b1, p1), (b2, p2), rest=p3) + fixed) * less(cut)
        ),
        {
            "kademe bütün istasyonlara bir kez": (
                lambda regions, stations, b1, p1, b2, p2, p3, fixed, cut: (
                    (tiered(regions * stations, (b1, p1), (b2, p2), rest=p3) + regions * fixed)
                    * less(cut)
                )
            )
        },
    ),
    # 062: people trained in the time left after the breaks
    "062e": Solution(lambda each, minutes, pauses, pause: down((minutes - pauses * pause) / each)),
    "062m": Solution(
        lambda each, minutes, every, pause: down((minutes - down(minutes / every) * pause) / each),
        {
            "çalışma ve mola dönüşümlü": lambda each, minutes, every, pause: down(
                _worked_minutes(minutes, every, pause) / each
            )
        },
    ),
    "062h": Solution(
        lambda each, minutes, every, pause: down((minutes - down(minutes / every) * pause) / each),
        {
            "çalışma ve mola dönüşümlü": lambda each, minutes, every, pause: down(
                _worked_minutes(minutes, every, pause) / each
            )
        },
    ),
    # 063: net spare parts with rework
    "063e": Solution(lambda parts, loss: parts * less(loss)),
    "063m": Solution(lambda rate, hours, loss: rate * hours * less(loss)),
    "063h": Solution(
        lambda machines, rate, hours, loss, reworked: (
            machines * rate * hours * (less(loss) + share(loss) * share(reworked))
        )
    ),
    # 065: maintenance cost; the hard question can put the second threshold below the first
    "065e": Solution(lambda regions, teams, jobs, price: regions * teams * jobs * price),
    "065m": Solution(
        lambda regions, teams, jobs, price, limit, cut: tiered(
            regions * teams * jobs, (limit, price), rest=price * less(cut)
        )
    ),
    "065h": Solution(
        lambda regions, teams, jobs, price, t1, d1, t2, d2, tax: (
            _two_threshold_cost(regions * teams * jobs, price, (min(t1, t2), d1), (t2, d2))
            * more(tax)
        ),
        {
            "her eşiğin üstünde kendi indirimi": (
                lambda regions, teams, jobs, price, t1, d1, t2, d2, tax: (
                    _two_threshold_cost(
                        regions * teams * jobs, price, *sorted([(t1, d1), (t2, d2)])
                    )
                    * more(tax)
                )
            )
        },
    ),
    # 066: days until the stock runs out, counted from the end of the break in medium and hard
    "066e": Solution(lambda kg, daily, pause: kg / daily + pause),
    "066m": Solution(
        lambda kg, days, daily, pause: (kg - days * daily) / daily,
        {
            "tam güne yukarı yuvarlanır": lambda kg, days, daily, pause: up(
                (kg - days * daily) / daily
            )
        },
    ),
    "066h": Solution(
        lambda kg, days, before, pause, after: (kg - days * before) / after,
        {
            "tam güne yukarı yuvarlanır": lambda kg, days, before, pause, after: up(
                (kg - days * before) / after
            )
        },
    ),
    # 067: electricity bill; the hard question does not give the unit price behind the fine
    "067e": Solution(lambda kwh, days: kwh / days),
    "067m": Solution(lambda limit, p1, p2, kwh: tiered(kwh, (limit, p1), rest=p2)),
    "067h": Solution(
        lambda peak_price, price, limit, fine, peak, normal, limit_again: _peak_bill(
            peak_price,
            price,
            limit,
            fine,
            peak,
            normal,
            (peak * peak_price + normal * price) / (peak + normal),
        ),
        {
            "ceza iki fiyatın ortalamasından": (
                lambda peak_price, price, limit, fine, peak, normal, limit_again: _peak_bill(
                    peak_price, price, limit, fine, peak, normal, (peak_price + price) / 2
                )
            ),
            "ceza puant fiyatından": (
                lambda peak_price, price, limit, fine, peak, normal, limit_again: _peak_bill(
                    peak_price, price, limit, fine, peak, normal, peak_price
                )
            ),
            "ceza normal fiyattan": (
                lambda peak_price, price, limit, fine, peak, normal, limit_again: _peak_bill(
                    peak_price, price, limit, fine, peak, normal, price
                )
            ),
        },
    ),
    # 068: exam-centre maintenance
    "068e": Solution(lambda exams, fee, reduced, cut: fee * (exams - reduced * share(cut))),
    "068m": Solution(
        lambda a_size, a_price, b_size, b_price, exams, a_count, b_count, each: (
            a_count * a_price
            + b_count * b_price
            + excess(exams - a_count * a_size - b_count * b_size) * each
        )
    ),
    "068h": Solution(
        lambda exams, fee, faults, repair, fund, cut: (
            exams * fee
            - faults * repair
            - excess(faults * repair - exams * fee * share(fund)) * share(cut)
        ),
        {
            "yalnız fon payı ve kesinti düşülür": lambda exams, fee, faults, repair, fund, cut: (
                exams * fee * less(fund)
                - excess(faults * repair - exams * fee * share(fund)) * share(cut)
            )
        },
    ),
    # 073: stationery; the hard question does not say whether the threshold is per product
    "073e": Solution(lambda n1, n2, n3, p1, p2, p3: n1 * p1 + n2 * p2 + n3 * p3),
    "073m": Solution(lambda n1, n2, n3, p1, p2, p3, cut: (n1 * p1 + n2 * p2 + n3 * p3) * less(cut)),
    "073h": Solution(
        _basket_in_listed_order, {"eşik her ürün türü için ayrı": _basket_per_product}
    ),
    # 074: cold-store energy with quota
    "074e": Solution(lambda quota, p1, p2, kwh: tiered(kwh, (quota, p1), rest=p2)),
    "074m": Solution(
        lambda quota, price, added, added_price, kwh, over: (
            quota * price + added * added_price + excess(kwh - quota - added) * over
        )
    ),
    "074h": Solution(
        lambda quota, price, added, added_price, band, p1, p2, kwh: (
            quota * price
            + added * added_price
            + tiered(excess(kwh - quota - added), (band, p1), rest=p2)
        )
    ),
    # 076: base-station energy
    "076e": Solution(lambda kwh, cut: kwh * less(cut)),
    "076m": Solution(
        lambda fixed_a, price_a, fixed_b, price_b, kwh: abs(
            (fixed_a + price_a * kwh) - (fixed_b + price_b * kwh)
        )
    ),
    "076h": Solution(lambda cut1, cut2, rise, kwh: kwh * less(cut1) * less(cut2) * more(rise)),
    # 078: remaining work; daily capacity needed in the days that are left
    "078e": Solution(lambda stages, units, first, second: units - first - second),
    "078m": Solution(
        lambda units, rate, lost_days, planned_days: units / (planned_days - lost_days)
    ),
    "078h": Solution(lambda units, first, second, days: (units - first - second) / days),
    # 080: racks needed (a partly filled rack is needed too); full packs in the medium variant
    "080e": Solution(lambda units, set_aside, per_rack: up(units * less(set_aside) / per_rack)),
    "080m": Solution(
        lambda units, sold1, sold2, pack: down(units * less(sold1) * less(sold2) / pack)
    ),
    "080h": Solution(
        lambda a, b, loss_a, loss_b, per_rack: (
            up(down(a * less(loss_a)) / per_rack) + up(down(b * less(loss_b)) / per_rack)
        ),
        {
            "yarım dolan raf sayılmaz": lambda a, b, loss_a, loss_b, per_rack: (
                down(down(a * less(loss_a)) / per_rack) + down(down(b * less(loss_b)) / per_rack)
            )
        },
    ),
    # 082: minutes on the road; the hours are given, so the speeds are not needed
    "082e": Solution(lambda kmh, hours, pause: hours * 60 + pause),
    "082m": Solution(
        lambda v1, h1, v2, h2, pause: (h1 + h2) * 60,
        {"mola dahil toplam süre": lambda v1, h1, v2, h2, pause: (h1 + h2) * 60 + pause},
    ),
    "082h": Solution(
        lambda v1, h1, v2, h2, v3, h3, pause: (h1 + h2 + h3) * (60 + pause),
        {_LAST_HOUR: lambda v1, h1, v2, h2, v3, h3, pause: (h1 + h2 + h3) * (60 + pause) - pause},
    ),
}


# --- Applying the solutions --------------------------------------------------------


def question_numbers(prompt: str) -> list[Fraction]:
    """Numbers of a Turkish question in reading order; clock times such as 18:00 are skipped."""
    tokens = [token for token in _NUMBER_RE.findall(prompt) if ":" not in token]
    return [Fraction(token.replace(".", "").replace(",", ".")) for token in tokens]


def variant_key(item: RouteItem) -> str:
    """Key of `item` in `SOLUTIONS`, e.g. `016m` for template `rb1_num_t016`, medium."""
    return f"{item.template_id[-3:]}{(item.difficulty or '?')[0]}"


def _solution(item: RouteItem) -> Solution:
    key = variant_key(item)
    if key not in SOLUTIONS:
        msg = f"{item.item_id}: no independent solution for {key}; solve the question text first"
        raise ValueError(msg)
    return SOLUTIONS[key]


def solve(item: RouteItem) -> Fraction:
    """Answer of the literal reading of `item`."""
    return _solution(item).solve(*question_numbers(item.prompt))


def other_readings(item: RouteItem) -> dict[str, Fraction]:
    """Answers of the other recorded readings of `item`, by name."""
    numbers = question_numbers(item.prompt)
    return {name: solver(*numbers) for name, solver in _solution(item).other_readings.items()}
