"""Track independent hold timers and last known states across subscriptions."""

BAD = ("unknown", "unavailable")


class Watch:
    def __init__(self, options, schedule, fire):
        self.options, self.schedule, self.fire = options, schedule, fire
        self.members = {}
        self.last = {}
        self.pending = {}

    def cancel(self, entity):
        if cancel := self.pending.pop(entity, None):
            cancel()

    def update(self, members):
        for entity, old in self.members.items():
            if members.get(entity) != old:
                self.cancel(entity)
                self.last.pop(entity, None)
        self.members = members

    def value(self, state):
        attr = self.options.get("attribute")
        return state.attributes.get(attr) if attr else state.state

    def change(self, entity, old, new):
        if entity not in self.members:
            return
        if not new or new.state in BAD:
            if old and old.state not in BAD:
                self.last[entity] = old
            self.cancel(entity)
            return
        if not old or old.state in BAD:
            old = self.last.pop(entity, None)
            if not self.options.get("on_return") or not old:
                return
        before, after = self.value(old), self.value(new)
        if before == after:
            return
        self.cancel(entity)
        for key, value in (("from", before), ("to", after)):
            if key in self.options and str(value) != self.options[key]:
                return

        def emit():
            self.pending.pop(entity, None)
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
