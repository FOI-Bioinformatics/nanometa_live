# Parity checklists

One checklist per page of the React interface. A checklist states, for everything the
operator sees or relies on in the corresponding Dash tab, whether and where the React
page has it. `tests/test_parity_checklists.py` checks the format and the evidence.

Files: `docs/parity/<page>.md` is a checklist. `docs/parity/inventory-*.md` are the
research notes the rows come from and are not checked.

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
- `left out: plan 3b`, `left out: Phase 4`: evidence is a sentence saying why.
- `not ported: <reason>`: evidence is a sentence.
- `open`: not yet decided or built.

Evidence for the first three statuses is `path::test_name` or `path::TestClass::test_name`
for Python, and `path > "test title"` for the frontend (the title must appear in a
`test(` or `it(` call in that file). Several tests are separated by `;`.
