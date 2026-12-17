"""Track independent hold timers and last known states across subscriptions."""

import math

BAD = ("unknown", "unavailable")


class Watch:
    def __init__(self, options, schedule, fire):
        self.options, self.schedule, self.fire = options, schedule, fire
        self.members = {}
        self.numeric = {}
        self.last = {}
        self.pending = {}
        self.waiting = {}  # entity -> the state its interrupted "for" wait started from
        self.origin = {}  # entity -> the state its current "for" wait started from

    def cancel(self, entity):
        if cancel := self.pending.pop(entity, None):
            cancel()
        self.origin.pop(entity, None)

    def update(self, members):
        if "above" in self.options or "below" in self.options:
            pairs = {(entity, member): slots for entity, rows in members.items() for member, slots in rows}
            for pair in self.numeric.keys() - pairs.keys():
                self.numeric.pop(pair).cancel(pair[0])
            for pair, slots in pairs.items():
                entity, member = pair
                if pair not in self.numeric:
                    self.numeric[pair] = Watch(self.options, self.schedule, self.fire)
                self.numeric[pair].members = {entity: [(member, slots)]}
            self.members = members
            return
        for entity, old in self.members.items():
            if members.get(entity) != old:
                self.cancel(entity)
                self.last.pop(entity, None)
                self.waiting.pop(entity, None)
        self.members = members

    def value(self, state):
        attr = self.options.get("attribute")
        return state.attributes.get(attr) if attr else state.state

    def change(self, entity, old, new):
        """Companion 3.2.0's rules for an entity that goes away and comes back:
        - going unavailable/unknown starts nothing by itself (unless From/To asks for it);
        - coming back different from what it showed before it left is a change, the same is not;
        - with on_return, coming back always counts, even the same or with nothing known from before;
        - a "for" wait that the dropout interrupted starts again when it comes back the same."""
        if entity not in self.members:
            return
        if self.numeric:
            for member, _ in self.members[entity]:
                self.numeric[entity, member].crossing(entity, old, new)
            return
        returning = False
        if new and new.state in BAD and (self.options.get("to") == new.state):
            pass  # asked for explicitly: an ordinary change
        elif not new or new.state in BAD:
            if old and old.state not in BAD:
                self.last[entity] = old
            if entity in self.pending:
                self.waiting[entity] = self.origin.get(entity, old)
            self.cancel(entity)
            return
        elif not old or old.state in BAD:
            if old is not None and old.state in BAD and self.options.get("from") == old.state:
                pass  # coming from the state asked for: an ordinary change
            else:
                returning = True
                origin = self.waiting.pop(entity, None)
                old = self.last.pop(entity, None)
                if origin is not None and old is not None and self.value(old) == self.value(new):
                    old = origin  # the interrupted wait starts again, from where it started
                elif old is None or self.value(old) == self.value(new):
                    if not self.options.get("on_return"):
                        return
        if old is not None and not returning and self.value(old) == self.value(new):
            return
        self.cancel(entity)
        before = self.value(old) if old is not None else None
        after = self.value(new)
        if "from" in self.options and (before is None or str(before) != self.options["from"]):
            if not (returning and self.options.get("on_return") and before is None):
                return
        if "to" in self.options and str(after) != self.options["to"]:
            return
        self.start(entity, old, new)

    def inside(self, state):
        if not state or state.state in BAD:
            return False
        value = self.value(state)
        if isinstance(value, bool):
            return False
        try:
            number = float(value)
        except (ValueError, TypeError, OverflowError):
            return False
        return math.isfinite(number) and self.options.get("above", -math.inf) < number < self.options.get(
            "below", math.inf
        )

    def crossing(self, entity, old, new):
        if not new or new.state in BAD:
            if old and old.state not in BAD:
                self.last[entity] = old
            if entity in self.pending:
                self.waiting[entity] = self.origin[entity]
            self.cancel(entity)
            return
        returning = not old or old.state in BAD
        restart = entity in self.waiting
        if returning:
            old = self.last.pop(entity, old)
            if restart:
                old = self.waiting.pop(entity)
        if not self.inside(new):
            self.cancel(entity)
        elif not self.inside(old) or (returning and (restart or self.options.get("on_return"))):
            self.start(entity, old, new)

    def start(self, entity, old, new):
        self.origin[entity] = old

        def emit():
            self.pending.pop(entity, None)
            self.origin.pop(entity, None)
            for member, slots in self.members.get(entity, ()):
                self.fire(
                    dict(
                        pool=self.options["pool"],
                        member=member,
                        slots=slots,
                        entity_id=entity,
                        from_state=old,
                        to_state=new,
                    ),
                    new.context,
                )

        if duration := self.options.get("for"):
            self.pending[entity] = self.schedule(duration.total_seconds(), emit)
        else:
            emit()
