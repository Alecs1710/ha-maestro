# Changelog

## 1.2.0

- **Back goes one level out.** From a pool it goes to the list, from a sub-pool to its parent, and from the list to the page you were on before Maestro. It no longer walks through the sections and pools you had open. The browser's Back, the phone's and the button at the top all do the same.

## 1.1.0

- Search pools and open a separate page for members, sub-pools, slots, settings or entities. Back and Forward work between pages.
- Create inline pools inside a parent, nest them further or link a shared pool. Moving a pool between inline and top level keeps its ID and entities. Imported Companion pools stay at the top level.
- Watch a number with `above`, `below` or both. Each member fires when it enters the range. A wait starts over after a dropout, and changes within the range leave the timer running.

## 1.0.1

- **The pool trigger misses nothing while a device is unavailable, as Companion did.** Coming back different from before it left is a change (with From and To as usual); coming back the same is not. Going unavailable starts nothing by itself, unless From or To asks for it.
- **"Also when it comes back" (`on_return`) counts every return**, also when nothing changed or nothing was known from before (after a restart, say).
- **"For" survives a short dropout:** a wait interrupted by the device going away starts again when it comes back the same.

## 1.0.0

- Create pools, blueprints and per-pool settings in the Maestro sidebar.
- Target native groups, read summary sensors and react to individual members with the Maestro pool trigger.
- Import Companion pools once, preserve available linked settings and back up the old deployment.
