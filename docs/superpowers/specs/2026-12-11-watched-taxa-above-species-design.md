# Watched families and genera reach the verdict (2026-12-11)

Owner request of 2026-12-11, from question 1 of
`docs/audit/react-validation-acknowledge-phase4g-2026-12-10.md`.

## What is wrong

The verdict reads species rows (S to S3). A watchlist entry that names a family or
a genus is reached only when a species name contains the entry's name. Checked at NCBI
on 2026-12-11 over the 182 shipped entries (116 taxids):

- Above species rank: Adenoviridae, Astroviridae (families), Norovirus, Sapovirus,
  Parechovirus, Enterovirus, Rotavirus, Acanthamoeba (genera).
- All 120 adenovirus species read (of 141), and all 31 astrovirus species, do not carry the
  family's name. All current species of the six genera carry the genus name; older names
  (*Norwalk virus*, *Sapporo virus*) do not.
- Of the other entries one misses its species' present name: Poliovirus (critical),
  whose species *Enterovirus C* is now *Enterovirus coxsackiepol*.

So a run with 1,800 adenovirus reads reads ALL CLEAR beside a card that says DETECTED.

## Decisions

1. **An entry above species rank counts its own row.** A report row above species rank
   (D to G and their numbered sub-ranks, never R or U) is a detection of the one entry it is:
   its name equals the entry's `name` in the matcher's normalised form, or its taxid is the
   entry's NCBI taxid on a database whose taxids are NCBI's. Nothing else: not `names_alt`
   (*Ebolavirus* is an alternative name of the critical *Zaire* entry, and that genus holds
   other species), no variant, genus-species or substring tier, no taxid mapping (a species
   absent from a database can be mapped to its genus) and no `db_taxid`.
2. **A species entry never alarms from a row above species rank**, as today.
3. **The count is the row's cumulative reads**, which contain its species. One alert per entry
   stays; on equal reads the entry's own row is kept.
4. **One definition** for the verdict, the alert panel, the notices, the exported report's
   alerts and the Organisms card and banner.
5. **Attribution** names the samples of such a row through the second look that exists
   (`augment_attribution_for_unresolved`); the per-sample build and its cache do not grow.
6. **No species row loses its match.** Every detection made before this change is still made,
   with at least the same reads.
7. **Names.** Poliovirus gains "Enterovirus coxsackiepol", Norovirus "Norwalk virus" and
   Sapovirus "Sapporo virus" where they lack them. A committed table of NCBI's names and ranks
   for every shipped entry, with a test, keeps the lists from drifting again.
8. **The star stays for species** (ruling R25), but its sentence must be true now: a genus
   or family can be watched from the Watchlist page.

## Not in scope

The subspecies alert that shows its species' reads, the GTDB first row, the starred grafted row
(questions 2 to 4). Poliovirus is matched through its whole species, which also holds
coxsackieviruses; that was so before and is the owner's to judge.
