# Parity checklists

One checklist per page of the React interface. A checklist states, for everything the
operator sees or relies on in the corresponding Dash tab, whether and where the React
page has it. `tests/test_parity_checklists.py` checks the format and the evidence.

`docs/parity/<page>.md` is a checklist; `inventory-*.md` are research notes and are not checked.

Each checklist starts with a front matter block (`page`, `dash_tab`, `state`) and holds
one table with these columns:

```
---
page: Organisms
dash_tab: main-tab
state: in progress
---

| ID | What the operator sees or relies on | Dash source | Status | Evidence |
|---|---|---|---|---|
| ORG-01 | One sentence a reviewer can check against the screen. | file.py, function | ported | tests/test_x.py::test_name |
```

`state` is `in progress` or `complete`. A `complete` page has no `open` row.

`ID` is the page prefix and a two-digit number, unique and sequential from 01.

`Status` is exactly one of:

- `ported`, `ported with correction`, `added in React`: the evidence names a test.
- `left out: plan 3b`, `left out: plan 3f`, `left out: Phase 4`: evidence is a sentence saying why.
- `not ported: <reason>`: evidence is a sentence.
- `open`: not yet decided or built; the evidence cell is empty.

The table is one block of consecutive lines: no blank line inside it and no second table.
A `left out` or `not ported` sentence has at least four words. Evidence for the first three statuses is `path::test_name` or `path::TestClass::test_name`
for Python, and `path > "test title"` for the frontend (the title must appear in a
`test(` or `it(` call in that file, exactly as the whole first argument, not skipped or
commented out; a Python test is a `test_` function, in the named class when one is given, not
marked skip or xfail). Several tests are separated by `;`.

The Export checklist (`export.md`, plan 4c) covers the export and download controls of several Dash tabs, so its `dash_tab` front matter names them all.

The Preparation checklist (`preparation.md`, plan 4e) covers the preparation half of the Watchlist & Preparation tab and, for the rows plan 4e touches, the Deployment wizard; the bundle export and import belong to plan 4f.

The Deployment checklist (`deployment.md`, plan 4f) covers the bundle export, import and verify cards of the Dash Deployment tab and the Deploy Offline wizard, which the owner removed on 2026-12-09. The status column has no "removed" value, so the wizard's rows read `not ported: removed (owner, 2026-12-09)`.
