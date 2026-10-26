# Milestone 8 service and responsive UI verification

## Desktop workflow (step 185)

Verified against the local service and canonical database using the integrated
browser at a 1440 × 1000 viewport:

- The browser catalog loaded and exposed 14 navigation views without a request
  error.
- Competition/season selection loaded the 1999–2000 Championship fixture view,
  including standings and 100 concise fixture cards.
- The rendered document had no horizontal viewport overflow.
- Competition settings exposed 12 competitions and showed observed fixture
  date limits from 2000-01-02 through 2026-09-20.
- The competition settings dialog opened and remained within the desktop
  viewport.

The large local canonical database exposed contention when requests initialized
separate SQLite stores concurrently. The service now retains one store and
serializes access to its connection; concurrent HTTP API tests pass.

## Mobile workflow (step 186)

Verified at a 390 × 844 viewport:

- The upcoming-predictions navigation and all eight filter controls remained
  reachable; form fields stacked within the 375 CSS-pixel layout viewport.
- The navigation retained its horizontal scroll affordance without expanding
  the document width.
- The settings dialog fit inside the viewport, remained vertically scrollable,
  and kept the date-range controls within the dialog width.
- The page and document had no horizontal viewport overflow.

## Data limitations

Browser preferences control local filtering only. They do not enable providers
or fetch missing records. Missing forecast, result, player, manager, condition,
and personnel coverage remains explicit in API and UI states.
