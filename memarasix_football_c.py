#!/usr/bin/env python3
"""Select and publish the daily virtual C ticket from reviewed football candidates."""
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from math import comb, prod
from pathlib import Path

from football_identity import football_fixture
from memarasix_espn_ab_publish import CENT, SAR, daily_limits, fixture_keys, number, read, utc, validate_leg, write

APPROVAL = "memarasix-football-c-approved.json"
AUDIT = "memarasix-football-c-audit.json"
MIN_PROBABILITY = Decimal("0.30")
LEG_COUNT = 4


def select(approval, now):
    local_date = now.astimezone(SAR).date()
    start = datetime.combine(local_date, time.min, SAR)
    end = datetime.combine(local_date + timedelta(days=1), time.min, SAR)
    if approval.get("date") != local_date.isoformat():
        raise ValueError("C approval is not for today")
    if approval.get("approval_source") != "chatgpt_ai_analyst" or approval.get("publication_allowed") is not True:
        raise ValueError("C requires explicit AI approval")
    approved_at = utc(approval.get("approved_at_utc"))
    if not start <= approved_at <= now or not isinstance(approval.get("candidates"), list):
        raise ValueError("Invalid C approval timestamp or candidates")

    # Limit the scheduled analyst's submission, not the time spent in the
    # shared A/B queue. validate_leg rechecks kickoff at actual publication.
    if approval.get("publication_mode") == "scheduled_1300":
        opens = datetime.combine(local_date, time(13), SAR)
        if not opens <= approved_at <= opens + timedelta(minutes=15):
            raise ValueError("Scheduled C approval must be between 13:00 and 13:15 Europe/Sarajevo")

    candidates, rejected = [], []
    for index, leg in enumerate(approval["candidates"], start=1):
        fixture_id = leg.get("fixture_id") if isinstance(leg, dict) else None
        try:
            match, price = validate_leg(leg, "C", now, approved_at, start, end)
            if football_fixture(match)[0] is None:
                raise ValueError("C needs a confirmed ESPN or LiveScore football event ID")
            if match["odds_type"] != "bookmaker" or number(match.get("goals_line")) != Decimal("1.5"):
                raise ValueError("C needs a published bookmaker quote for over 1.5")
            probability = number(match["final_probability_pct"]) / Decimal(100)
            candidates.append((match, price, probability))
        except (ValueError, TypeError, AttributeError) as exc:
            rejected.append({"index": index, "fixture_id": fixture_id, "reason": str(exc)})

    # A single valid outcome exists per match. Resolve duplicates before ranking.
    eligible, seen = [], set()
    for candidate in sorted(candidates, key=lambda x: (-x[2], x[0]["fixture_id"])):
        keys = fixture_keys(candidate[0])
        if keys & seen:
            rejected.append({"fixture_id": candidate[0]["fixture_id"], "reason": "duplicate match"})
            continue
        eligible.append(candidate)
        seen.update(keys)

    audit = {"eligible_count": len(eligible), "rejected": rejected, "min_probability_pct": 30,
             "approved_at_utc": approved_at.isoformat(), "candidate_count": len(approval["candidates"]),
             "combination_count": comb(len(eligible), LEG_COUNT)}
    if len(eligible) < LEG_COUNT:
        return None, dict(audit, status="skipped", reason="Manje od četiri provjerena meča za 2+.")

    # The maximum product uses the four highest probabilities. When there is a
    # tie at fourth place, compare consecutive groups sorted by odds to minimize
    # the highest-to-lowest price ratio. Any gaps can only widen that ratio.
    cutoff = eligible[LEG_COUNT - 1][2]
    fixed = [x for x in eligible if x[2] > cutoff]
    tied = sorted((x for x in eligible if x[2] == cutoff), key=lambda x: (x[1], x[0]["fixture_id"]))
    gap = LEG_COUNT - len(fixed)

    def odds_ratio(group):
        prices = [x[1] for x in group]
        return max(prices) / min(prices)

    picked = min((fixed + tied[i:i + gap] for i in range(len(tied) - gap + 1)), key=odds_ratio)
    probability = prod(x[2] for x in picked)
    odds = prod(x[1] for x in picked)
    audit.update(best_probability_pct=float(100 * probability), best_probability_pct_exact=str(100 * probability),
                 combined_odds=float(odds),
                 fixtures=[x[0]["fixture_id"] for x in picked])
    if probability < MIN_PROBABILITY:
        # Avoid rounding a rejected result up to the threshold in the UI.
        return None, dict(audit, status="skipped", reason="Najbolja kombinacija je ispod praga od 30%.")

    legs = [x[0] for x in sorted(picked, key=lambda x: utc(x[0].get("start_utc") or x[0]["datetime"]))]
    ticket = {"id": "C", "label": "GOLOVI 2+ · 4 MEČA", "matches": legs, "combined_odds": float(odds),
              "joint_probability_pct_if_independent": float(100 * probability),
              "analysis": f"Procjena za četiri meča s najmanje dva gola iznosi {100 * probability:.2f}% uz pretpostavku nezavisnosti."}
    return ticket, audit


def publish(root=Path("."), now=None):
    now = now or datetime.now(timezone.utc)
    date = now.astimezone(SAR).date().isoformat()
    current = read(root / "data.json")
    same_day = current.get("date") == date
    if not same_day and (current.get("date", "") > date or not current.get("settled") or current.get("tickets")):
        raise ValueError("Prior tickets must be settled and archived before publishing C")
    existing = list(current.get("tickets", []))
    if any(t.get("id") == "C" for t in existing):
        return {"status": "no_update", "reason": "C is already published"}
    ticket, audit = select(read(root / APPROVAL), now)
    statuses = dict(current.get("pending_ticket_statuses", {})) if same_day else {}
    reasons = dict(current.get("pending_ticket_reasons", {})) if same_day else {}
    if ticket is None:
        if same_day:
            statuses["C"], reasons["C"] = "preskočen", audit["reason"]
            current.update(pending_ticket_statuses=statuses, pending_ticket_reasons=reasons)
            write(root / "data.json", current)
        return audit

    balance = number(current["bank_after"])
    bank = number(current.get("bank_before", current["bank_after"])) if same_day else balance
    daily_cap, stake = daily_limits(bank)
    spent = sum((number(t.get("stake", 0)) for t in existing), Decimal(0))
    base = (bank - spent).quantize(CENT)
    if same_day and "bank_after_stakes" in current and number(current["bank_after_stakes"]) != base:
        raise ValueError("Bank after stakes does not reconcile")
    if stake <= 0 or spent + stake > daily_cap or balance < stake:
        raise ValueError("C stake exceeds the available daily budget")

    ticket.update(stake=float(stake), status="objavljen", payout=0, published_at_utc=now.isoformat())
    statuses["C"], reasons["C"] = "objavljen", ""
    current.update(date=date, tickets=existing + [ticket], bank_before=float(bank),
                   daily_budget=float(daily_cap), reserved_nba_c_budget=float(stake), daily_stake=float(spent + stake),
                   bank_after_stakes=float(base - stake), bank_after=float(balance - stake),
                   settled=False, provisional=False, pending_ticket_statuses=statuses, pending_ticket_reasons=reasons)
    if not existing:
        current.update(published=now.astimezone(SAR).strftime("%d.%m.%Y. u %H:%M (Europe/Sarajevo)"),
                       published_at_utc=now.isoformat(), publication_type="independent_ai_approved_football_c",
                       analysis_status="MemaraSix C · četiri fudbalske utakmice na 2+",
                       selection_method="MemaraSix C · nezavisne procjene vjerovatnoće", odds_verified=False)
    write(root / "data.json", current)
    return dict(audit, status="published", tickets=["C"], daily_stake_added=float(stake),
                bank_after_stakes=current["bank_after_stakes"])


def main():
    now = datetime.now(timezone.utc)
    try:
        result = publish(now=now)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        result = {"status": "blocked", "reason": str(exc)}
    write(AUDIT, dict(result, date=now.astimezone(SAR).date().isoformat(), timestamp_utc=now.isoformat()))


if __name__ == "__main__":
    main()
