"""Track independent hold timers and last known states across subscriptions."""

BAD = ("unknown", "unavailable")


class Watch:
    def __init__(self, options, schedule, fire):
        self.options, self.schedule, self.fire = options, schedule, fire
        self.members = {}
        self.last = {}
        self.pending = {}
        self.waiting = {}  # entity -> the state its interrupted "for" wait started from
        self.origin = {}  # entity -> the state its current "for" wait started from

    def cancel(self, entity):
        if cancel := self.pending.pop(entity, None):
            cancel()
        self.origin.pop(entity, None)

    def update(self, members):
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
