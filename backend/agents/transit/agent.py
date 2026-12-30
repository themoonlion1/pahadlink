from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from backend import models
import math
import numpy as np

from backend.provenance import PILOT, data_mode, now_ist, visible


class TransitAgent:
    """
    Produces a train/flight-style "transit board" for a corridor: what services
    exist, when the next one is expected (as an honest *window*, not a false-precision
    point), how confident we are, and — for shared taxis and similar — the probability
    that something becomes available soon.

    Design note: every number here is paired with the evidence behind it
    (sample_count, delay_std_minutes, data_freshness_hours). We never present a bare
    point estimate as if it were certain — see the arrival *window* below.
    """

    def __init__(self, db: Session):
        self.db = db

    # Widening ladder for the trip-history lookback. See
    # _get_historical_delay_statistics for why this exists.
    LOOKBACK_LADDER_DAYS = (7, 30, 90, None)   # None = all recorded history

    # Below this many observations a spread or a probability is noise, so none is given.
    MIN_OBSERVATIONS = 5
    TAXI_LOOKBACK_DAYS = 90
    TAXI_HOUR_WINDOW = 2          # compare with waits that began within 2 h of this time of day

    def _delay_stats_within(self, route_id: int, days):
        """
        Summarise completed trips for a route within the last ``days``
        (``days=None`` means no cutoff at all). Returns count 0 when there is nothing.
        """
        query = self.db.query(models.TransitTrip).join(models.TransitSchedule).filter(
            models.TransitSchedule.route_id == route_id,
            models.TransitTrip.status == "completed",
            visible(models.TransitTrip),
        )
        if days is not None:
            cutoff = now_ist() - timedelta(days=days)
            query = query.filter(models.TransitTrip.actual_departure_datetime >= cutoff)
        trips = query.all()

        delays = []
        travel_times = []
        last_observed = None
        for trip in trips:
            if trip.scheduled_departure_datetime and trip.actual_departure_datetime:
                delay = (trip.actual_departure_datetime - trip.scheduled_departure_datetime).total_seconds() / 60
                delays.append(delay)
                if last_observed is None or trip.actual_departure_datetime > last_observed:
                    last_observed = trip.actual_departure_datetime
            if trip.actual_departure_datetime and trip.actual_arrival_datetime:
                travel = (trip.actual_arrival_datetime - trip.actual_departure_datetime).total_seconds() / 60
                if travel > 0:
                    travel_times.append(travel)

        if not delays:
            return {
                "median_delay": None, "std_delay": None, "count": 0,
                "travel_median": None, "travel_std": None, "last_observed": None,
                "lookback_days": days,
            }
        return {
            "median_delay": float(np.median(delays)),
            "std_delay": float(np.std(delays)),
            "count": len(delays),
            "travel_median": float(np.median(travel_times)) if travel_times else None,
            "travel_std": float(np.std(travel_times)) if travel_times else None,
            "last_observed": last_observed,
            "lookback_days": days,
        }

    def _get_historical_delay_statistics(self, route_id: int, days=7):
        """
        Summarise completed trips for a scheduled route, widening the lookback until
        some history is found.

        Returns a dict with:
          - median_delay, std_delay   (departure delay in minutes)
          - travel_median, travel_std (in-vehicle travel time in minutes)
          - count                     (number of completed trips used)
          - last_observed             (most recent completed departure, or None)
          - lookback_days             (the window that actually produced the numbers)

        BUGFIX — why the ladder exists: this used to be a hard 7-day cutoff measured
        from ``datetime.now()``. Trip history is a fixed set of rows, so as real time
        moves forward those rows fall out of the window and the method starts returning
        count 0. At that point ``_build_scheduled_service`` cannot compute a delay
        median, so ``window_label`` becomes None and the UI shows a bare "—" with "from
        0 past trips" — the app appears broken purely because the data got older. The
        shipped database ends on 2026-08-17, so a 7-day window empties out around
        2026-08-24 and everything after that date looks like a failure.

        Widening instead of failing keeps the estimate available, and ``lookback_days``
        plus ``data_freshness_hours`` tell the caller how stale the evidence is, so the
        UI can stay honest about it rather than implying the numbers are current.
        """
        ladder = [d for d in self.LOOKBACK_LADDER_DAYS if d is None or d >= days]
        if days not in ladder:
            ladder.insert(0, days)
        for window in ladder:
            stats = self._delay_stats_within(route_id, window)
            # Prefer recent trips, but not a recent sample too small to say anything.
            if stats["count"] >= self.MIN_OBSERVATIONS:
                return stats
        return stats   # all recorded history: possibly too few trips, possibly none

    def _get_next_scheduled_departure(self, route_id: int, after_time: datetime):
        """
        Next scheduled departure strictly after ``after_time``.

        ``scheduled_departure_time`` is stored as a full datetime whose date part is
        just the day the row was seeded, so only its clock time is meaningful — the
        time-of-day is projected onto today and, if that has already passed, tomorrow.

        Two bugs used to live here:

        1. ``day_of_week`` was ignored entirely. A Sunday-only service was reported as
           departing on a Wednesday. Rows now only apply on days they actually run
           (``day_of_week`` is 0=Monday..6=Sunday; NULL means "runs daily").
        2. The old loop appended a candidate for *every* schedule row on both today and
           tomorrow, so "tomorrow 07:00" competed with "today 15:00" — which is correct
           only because it later sorts and takes the minimum. That works, but it hides
           the real question (does this service run today at all?), which is what
           made bug 1 invisible.
        """
        schedules = self.db.query(models.TransitSchedule).filter(
            models.TransitSchedule.route_id == route_id,
            models.TransitSchedule.status == "active"
        ).all()
        if not schedules:
            return None

        # Look ahead up to a week so a service that runs on one weekday is still found.
        for day_offset in range(0, 8):
            day = after_time.date() + timedelta(days=day_offset)
            weekday = day.weekday()          # 0=Mon .. 6=Sun
            candidates = []
            for sched in schedules:
                dow = getattr(sched, "day_of_week", None)
                if dow is not None and int(dow) != weekday:
                    continue                 # this service does not run on this day
                raw = sched.scheduled_departure_time
                if raw is None:
                    continue
                dep_time = raw.time() if hasattr(raw, "time") else raw
                candidate = datetime.combine(day, dep_time)
                if candidate > after_time:
                    candidates.append(candidate)
            if candidates:
                return min(candidates)
        return None

    @staticmethod
    def _fmt_window(low_dt: datetime, high_dt: datetime) -> str:
        """Human-friendly window label, e.g. '08:15–08:24'."""
        if low_dt is None or high_dt is None:
            return None
        return f"{low_dt:%H:%M}–{high_dt:%H:%M}"

    def get_transit_board(self, origin: str, destination: str, target_time: datetime = None):
        """
        Return a transit board for a given origin/destination/time.
        """
        if target_time is None:
            target_time = now_ist()

        routes = self.db.query(models.TransitRoute).filter_by(
            origin=origin, destination=destination
        ).filter(visible(models.TransitRoute)).all()

        services = []
        for route in routes:
            operator = self.db.query(models.TransitOperator).filter_by(id=route.operator_id).first()
            if not operator:
                continue

            if route.route_type == "scheduled":
                services.append(self._build_scheduled_service(route, operator, target_time))
            elif route.route_type == "semi_scheduled":
                services.append(self._build_semi_scheduled_service(route, operator, target_time))

        if data_mode() == PILOT:
            taxi = self._build_observed_taxi_service(origin, destination, target_time)
            if taxi:
                services.append(taxi)

        return {
            "origin": origin,
            "destination": destination,
            "target_time": target_time.isoformat(),
            "services": services,
            "best_option": self._summarize_best_option(services),
            # Says why the board is empty, so a missing dataset never reads as "no buses run".
            "data_gap": None if services else (
                f"No verified timetable or field observation has been collected for {origin} → "
                f"{destination} yet. Buses and shared taxis may well be running."),
        }

    def _build_observed_taxi_service(self, origin, destination, target_time):
        """Shared taxis from recorded waits at the stand; nothing is modelled or assumed."""
        T = models.TaxiObservation
        rows = self.db.query(T).filter(
            visible(T), T.origin == origin, T.destination == destination,
            T.observed_at >= now_ist() - timedelta(days=self.TAXI_LOOKBACK_DAYS)).all()
        if not rows:
            return None

        def hours_apart(moment):
            gap = abs((moment.hour * 60 + moment.minute) - (target_time.hour * 60 + target_time.minute)) / 60
            return min(gap, 24 - gap)

        # A wait that ended without a taxi leaving is a real "no", so it counts against.
        usable = [r for r in rows if r.departed is not None
                  and not (r.departed and r.wait_minutes is None)
                  and hours_apart(r.observed_at) <= self.TAXI_HOUR_WINDOW]
        n, last = len(usable), max(r.observed_at for r in rows)
        enough = n >= self.MIN_OBSERVATIONS
        share = interval = median = None
        if enough:
            hits = sum(1 for r in usable if r.departed and r.wait_minutes <= 20)
            share = hits / n
            z = 1.645                                   # 90% Wilson score interval
            centre = (share + z * z / (2 * n)) / (1 + z * z / n)
            half = z * math.sqrt(share * (1 - share) / n + z * z / (4 * n * n)) / (1 + z * z / n)
            interval = [round(max(0.0, centre - half), 2), round(min(1.0, centre + half), 2)]
            waits = [r.wait_minutes for r in usable if r.departed]
            median = float(np.median(waits)) if waits else None
        age = round((now_ist() - last).total_seconds() / 3600.0, 1)
        return {
            "service_id": None, "service_name": f"{origin}-{destination} shared taxi",
            "operator": ", ".join(sorted({r.operator for r in rows if r.operator})) or "Operators not recorded",
            "route_type": "semi_scheduled", "vehicle_type": "shared_taxi", "vehicle_number": None,
            "scheduled_departure": None, "predicted_departure": None,
            "predicted_departure_window": None, "predicted_arrival_window": None,
            "window_label": None, "delay_minutes": None, "delay_std_minutes": None,
            "frequency_minutes": None, "median_wait_minutes": median,
            "confidence": None, "reliability_score": None,
            "status": "observed" if enough else "insufficient_evidence",
            "availability_probability": round(share, 2) if enough else None,
            "availability_interval": interval,
            "evidence_status": "observed" if enough else "insufficient",
            "data_class": "measured",
            "reliability": {
                "sample_count": n, "data_freshness_hours": age, "lookback_days": self.TAXI_LOOKBACK_DAYS,
                "stale": age > 24 * 30, "operator_verified": False, "operator_reliability": None,
                "note": (f"Share of {n} recorded waits near this time of day that ended within 20 min." if enough
                         else f"Only {n} recorded wait(s) near this time of day; "
                              f"{self.MIN_OBSERVATIONS} are needed for an estimate.")},
            "stops": [],
        }

    def _build_scheduled_service(self, route, operator, target_time):
        """Scheduled bus/train-like service: next departure as an honest window."""
        stats = self._get_historical_delay_statistics(route.id)
        med_delay = stats["median_delay"]
        std_delay = stats["std_delay"]
        count = stats["count"]
        next_dep = self._get_next_scheduled_departure(route.id, target_time)

        # For now, use one schedule's vehicle
        schedule = self.db.query(models.TransitSchedule).filter(
            models.TransitSchedule.route_id == route.id,
            models.TransitSchedule.status == "active"
        ).first()
        if schedule:
            vehicle = self.db.query(models.TransitVehicle).filter_by(id=schedule.vehicle_id).first()
            vehicle_number = vehicle.vehicle_number if vehicle else None
        else:
            vehicle_number = None

        predicted_dep = None
        dep_window_low = None
        dep_window_high = None
        arr_window_low = None
        arr_window_high = None
        window_label = None

        enough = count >= self.MIN_OBSERVATIONS
        if next_dep and enough:
            # Point estimate (kept for compatibility / display), plus an honest window.
            predicted_dep = next_dep + timedelta(minutes=med_delay)
            spread = std_delay if std_delay is not None else 0.0
            low_offset = max(0.0, med_delay - spread)
            high_offset = med_delay + spread
            dep_window_low = next_dep + timedelta(minutes=low_offset)
            dep_window_high = next_dep + timedelta(minutes=high_offset)
            window_label = self._fmt_window(dep_window_low, dep_window_high)

            # Confidence grows with sample size (more history => more trust).
            confidence = min(0.95, 0.5 + count / 30)
            status = "delayed" if med_delay > 5 else "expected"

            # Estimated arrival window, if we have observed travel times.
            if stats["travel_median"] is not None:
                t_med = stats["travel_median"]
                t_spread = stats["travel_std"] or 0.0
                arr_window_low = dep_window_low + timedelta(minutes=max(0.0, t_med - t_spread))
                arr_window_high = dep_window_high + timedelta(minutes=t_med + t_spread)
        else:
            # A timetable alone supports no prediction, so none is dressed up as one.
            predicted_dep = None
            confidence = None
            status = "scheduled" if next_dep else "no_timetable"

        return {
            "service_id": route.id,
            "service_name": route.name,
            "operator": operator.name,
            "route_type": route.route_type,
            "vehicle_type": "bus",
            "vehicle_number": vehicle_number,
            "scheduled_departure": next_dep.isoformat() if next_dep else None,
            "predicted_departure": predicted_dep.isoformat() if predicted_dep else None,
            # Honest arrival/departure *window* rather than a single false-precise time.
            "predicted_departure_window": (
                [dep_window_low.isoformat(), dep_window_high.isoformat()]
                if dep_window_low and dep_window_high else None
            ),
            "predicted_arrival_window": (
                [arr_window_low.isoformat(), arr_window_high.isoformat()]
                if arr_window_low and arr_window_high else None
            ),
            "window_label": window_label,
            "delay_minutes": round(float(med_delay), 1) if enough else None,
            "delay_std_minutes": round(float(std_delay), 1) if enough else None,
            "confidence": round(float(confidence), 2) if confidence is not None else None,
            "reliability_score": self._score(operator),
            "status": status,
            "evidence_status": ("observed" if enough else "insufficient" if count else "timetable_only"),
            "data_class": schedule.data_class if schedule else route.data_class,
            "timetable": {
                "source_ref": schedule.source_ref, "verification_status": schedule.verification_status,
                "as_of": schedule.observed_at.date().isoformat() if schedule.observed_at else None,
            } if schedule else None,
            "availability_probability": None,
            # Reliability metadata — the evidence behind the numbers above.
            "reliability": self._reliability_meta(
                sample_count=count,
                last_observed=stats["last_observed"],
                operator=operator,
                lookback_days=stats.get("lookback_days"),
            ),
            "stops": self._get_stops_for_route(route.id),
        }

    def _build_semi_scheduled_service(self, route, operator, target_time):
        """Shared taxi or similar: availability probability based on frequency."""
        schedule = self.db.query(models.TransitSchedule).filter(
            models.TransitSchedule.route_id == route.id,
            models.TransitSchedule.status == "active"
        ).first()
        freq_minutes = schedule.frequency_minutes if schedule else 30

        # Probability that one becomes available within the next 20 minutes,
        # modelled as an exponential (memoryless) arrival process:
        #   P(wait <= 20) = 1 - exp(-20 / mean_headway)
        prob = 1 - np.exp(-20 / freq_minutes) if freq_minutes else 0.5
        prob = float(prob)

        return {
            "service_id": route.id,
            "service_name": route.name,
            "operator": operator.name,
            "route_type": route.route_type,
            "vehicle_type": "shared_taxi",
            "vehicle_number": None,
            "scheduled_departure": None,
            "predicted_departure": None,
            "predicted_departure_window": None,
            "predicted_arrival_window": None,
            "window_label": None,
            "delay_minutes": None,
            "delay_std_minutes": None,
            "frequency_minutes": freq_minutes,
            "confidence": round(prob, 2),
            "reliability_score": self._score(operator),
            "evidence_status": "assumed_frequency",
            "data_class": route.data_class,
            "status": "available",
            "availability_probability": round(prob, 2),
            "reliability": self._reliability_meta(
                sample_count=None,
                last_observed=None,
                operator=operator,
                note=f"Estimated from a mean headway of ~{freq_minutes} min; not live tracking.",
            ),
            "stops": self._get_stops_for_route(route.id),
        }

    @staticmethod
    def _score(operator):
        """None when nobody has assessed this operator."""
        return None if operator.reliability_score is None else round(float(operator.reliability_score), 2)

    @staticmethod
    def _reliability_meta(sample_count, last_observed, operator, note=None,
                          lookback_days=None):
        """
        Bundle the evidence behind a service's numbers so the UI can be honest about
        how much to trust them: how many past trips informed the estimate, how fresh
        that data is, and whether the operator is verified.
        """
        freshness_hours = None
        if last_observed is not None:
            freshness_hours = round(
                (now_ist() - last_observed).total_seconds() / 3600.0, 1
            )
        return {
            "sample_count": sample_count,
            "data_freshness_hours": freshness_hours,
            # How far back we had to look to find any trips, and whether that evidence
            # is old enough that the UI should hedge harder than usual.
            "lookback_days": lookback_days,
            "stale": (freshness_hours is not None and freshness_hours > 48),
            "operator_verified": bool(operator.is_verified),
            "operator_reliability": TransitAgent._score(operator),
            "note": note,
        }

    def _summarize_best_option(self, services: list) -> dict:
        """
        Pick a single recommended option for a quick headline, and phrase it with
        honest uncertainty. Prefers the earliest confident scheduled service; falls
        back to the shared-taxi availability probability.
        """
        if not services:
            return None

        scheduled = [
            s for s in services
            if s["route_type"] == "scheduled" and s.get("predicted_departure_window")
        ]
        if scheduled:
            # Earliest predicted window.
            best = min(scheduled, key=lambda s: s["predicted_departure_window"][0])
            conf_pct = int(round(best["confidence"] * 100))
            label = best.get("window_label")
            summary = (
                f"{best['service_name']} expected {label} "
                f"(confidence {conf_pct}%, from {best['reliability']['sample_count']} past trips)."
            )
            return {
                "service_id": best["service_id"],
                "service_name": best["service_name"],
                "kind": "scheduled",
                "window_label": label,
                "confidence": best["confidence"],
                "summary": summary,
            }

        timetabled = [s for s in services if s["route_type"] == "scheduled" and s.get("scheduled_departure")]
        if timetabled:
            best = min(timetabled, key=lambda s: s["scheduled_departure"])
            when = datetime.fromisoformat(best["scheduled_departure"])
            seen = best["reliability"]["sample_count"] or 0
            return {
                "service_id": best["service_id"], "service_name": best["service_name"],
                "kind": "timetable_only", "window_label": None, "confidence": None,
                "summary": (f"{best['service_name']} is timetabled for {when:%H:%M on %d %b}. "
                            f"Only {seen} trip(s) observed so far, so no arrival prediction is given."),
            }

        semi = [s for s in services if s.get("availability_probability") is not None]
        if semi:
            best = max(semi, key=lambda s: s.get("availability_probability") or 0.0)
            prob_pct = int(round((best.get("availability_probability") or 0.0) * 100))
            summary = (
                f"{best['service_name']}: ~{prob_pct}% chance one is available "
                f"within 20 min ({best['reliability']['note'] or 'estimate, not live tracking.'})"
            )
            return {
                "service_id": best["service_id"],
                "service_name": best["service_name"],
                "kind": "semi_scheduled",
                "availability_probability": best.get("availability_probability"),
                "summary": summary,
            }

        return None

    def _get_stops_for_route(self, route_id: int):
        stops = self.db.query(models.TransitStop).filter_by(route_id=route_id).order_by(
            models.TransitStop.sequence
        ).all()
        return [{"name": s.stop_name, "sequence": s.sequence, "is_major": s.is_major} for s in stops]
