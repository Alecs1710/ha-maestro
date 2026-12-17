# Maestro

Maestro turns pools into native Home Assistant groups. Build pools in the **Maestro** sidebar, then write automations in Home Assistant's editor. Maestro runs locally without a separate automation runtime.

## Install

Requires Home Assistant 2026.12 or newer. In HACS add **Alecs1710/ha-maestro** as a custom integration repository, install Maestro, restart and add **Maestro** under Settings → Devices & services. Read the migration section before removing Companion.

## Pools

Use **Add pool** to create a pool. You can save it empty and add children from **Sub-pools**. A linked pool has its own file and changes everywhere you use it. An inline pool lives in the parent's YAML under `inline`, a list of pool definitions. Each level can have more children. Maestro suggests IDs like `studio_desk_audio` for new inline pools. Use that full ID in triggers. Each inline device points to its parent.

**Make inline** is available for a linked pool used by just one parent. **Move to top level** gives it a separate file again. Both actions preserve the existing ID, group entities and row filters. Imported pools remain linked. To remove an inline pool, move it to the top level, unlink it and save the parent before deleting it.

Add include and exclude rows. Each row accepts entities, devices, areas, floors, labels and other pools. **Only these domains** filters that row. Exclusions win. Broad targets omit hidden, diagnostic and configuration entities. Pick them explicitly to include them. Registry changes and panel saves update membership. Reload Maestro after editing YAML directly.

A pool named Desk with ID `desk` creates a **Pool · Desk** device. Use `light.pool_desk` for lights and `switch.pool_desk` for switches. A nested group references its child group when the full domain survives. A partial selection expands to individual entities so excluded devices stay untouched.

Maestro uses Home Assistant's native group logic for binary sensors, buttons, calendars, covers, events, fans, lights, locks, media players, notifications, sensors, switches and valves. The sensor group is `sensor.pool_desk_mean` and averages numeric readings. Use compatible units. Domains without group helpers still appear in the summary and triggers.

## Slots and settings

Create a blueprint with named slots, then choose it in a pool. A slot can hold an entity, a pool of another blueprint or a linked setting. Maestro creates a select, number, switch or text sensor for each unfilled setting slot and restores its value on restart. Supply an existing helper to override it. Use the sidebar to inspect and change settings. To write linked text, call `maestro.set_value` targeting the linked sensor with `data: {value: "Ready"}`. Text is limited to 255 characters.

The state of `sensor.pool_desk` counts distinct resolved entities. Its attributes are

| Attribute | Contents |
| --- | --- |
| `entities` | Sorted resolved entity IDs |
| `members` | Direct child pool IDs |
| `slots` | This pool's named references, including linked IDs and `pool:<id>` references |
| `member_slots` | Child pool ID → slot map |
| `name` | Pool display name |

## Native automations

For example, make a workstation blueprint with a motion binary sensor slot, a lamp light slot and a linked switch named enabled. Create one pool per workstation and add those pools to a collection named `workstations`. In the automation editor choose **Maestro → Pool member changes** or use YAML.

```yaml
alias: Workstation motion
mode: parallel
triggers:
  - trigger: maestro.pool
    id: motion
    options:
      pool: workstations
      slot: motion
      to: "on"
      for: "00:00:02"
      on_return: true
conditions:
  - condition: template
    value_template: "{{ is_state(trigger.slots.enabled, 'on') }}"
actions:
  - action: light.turn_on
    target:
      entity_id: "{{ trigger.slots.lamp }}"
```

Only `pool` is required. Omit `slot` to watch every resolved entity. A pool-valued slot watches its resolved entities. Use `attribute` to track one attribute, `from` and `to` to filter and `for` to require an uninterrupted duration. Unknown and unavailable states cancel timers. A changed state on return counts as a change. With `on_return` enabled, even an unchanged return or a first known state can fire if it passes the filters.

For numeric values, use `above`, `below` or both in place of `from` and `to`. For example, `options: {pool: workstations, slot: power, above: 10, below: 50, for: "00:02:00"}` fires per member after two minutes strictly between 10 and 50. Additional readings in range leave the timer running. Equal bounds and non-numeric readings are outside. An unknown first reading can cross into range. A dropout cancels the timer and returning in range restarts the full wait. After a completed crossing, returning still in range fires again only with `on_return`.

Each matching member gets a run, including when two members share one entity. The trigger provides `pool`, `member`, `slots`, `entity_id`, `from_state`, `to_state` and the automation trigger `id`. Direct entities use their own pool. Use parallel mode for simultaneous changes.

To act on every member, use this native action sequence.

```yaml
actions:
  - repeat:
      for_each: "{{ state_attr('sensor.pool_workstations', 'members') or [] }}"
      sequence:
        - action: light.turn_off
          target:
            entity_id: "{{ state_attr('sensor.pool_workstations', 'member_slots')[repeat.item].lamp }}"
```

## Migrating from Companion

Back up Home Assistant first. While Companion is active or has an enabled entry, Maestro only posts a Repairs issue. Remove Companion and restart. Leave the source folders in place. On the first unblocked start with no existing Maestro pools or blueprints, paths relative to your Home Assistant configuration directory are handled as follows.

- Copy `companion/pools/*.yaml` and `companion/shapes/*.yaml` into the corresponding folders under `maestro/`. The source definitions stay intact.
- Copy `companion/automations/*.yaml` to `maestro/companion_backup/` for reference. Rewrite those automations in Home Assistant separately.
- Recover linked IDs from the active or deleted Home Assistant registry records and the deployed model. Values come from Home Assistant's restore state. Companion has no separate linked-value store. Lights, bonds and archive storage are unrelated and stay untouched. If restore history has expired, defaults apply. Check for ID conflicts.
- **Disable the deployment.** Move the complete `automations/` tree (including Code.cs and legacy generated apps), `runtime/` tree and `model.json` from `companion/netdaemon/` into `maestro/companion_backup/netdaemon/`. These trees are Companion-managed. Keep unrelated code outside them. Existing backup files are never overwritten.
- Maestro asks Supervisor to stop a running NetDaemon V6 add-on only when its source folder is exactly `/config/companion/netdaemon` and its assembly option is empty. Add-on configuration is unchanged. Check the persistent notification. If shutdown could not be verified, stop that instance before enabling replacements. Moving code alone cannot stop an already loaded process.
- The import uses `.storage/maestro.importing` while pending and `.storage/maestro.imported` after completion. Existing Maestro definitions skip import and cleanup.

To restore, disable replacement automations, remove or disable Maestro, stop the add-on and move the archived `automations/`, `runtime/` and `model.json` back into `companion/netdaemon/`. Check for conflicts first. Reinstall Companion if needed, restart Home Assistant and start the add-on with its original options.

## Development

Run `python -m unittest discover -s tests` with PyYAML and `node --test tests/panel/panel.test.mjs` with Node 22+. CI also checks Home Assistant Core. Rigo 1.0.0 is vendored with its manifest and verified in tests. Bump the integration manifest version and add a changelog section to publish a release from main.
