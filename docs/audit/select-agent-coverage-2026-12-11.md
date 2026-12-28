# Select agent list against the shipped CDC watchlist, 2026-12-11

This file is a decision aid for the project owner. It states what the list
names, what `cdc_bioterrorism.yaml` holds for it and how a report row reaches
the entry. It changes nothing. Additions are the owner's decision, with one
exception already made: genus-level cover for the *Ebolavirus* entry
(commit `27ef2a49`).

Sources: the Federal Select Agent Program list, fetched 2026-12-11 from
https://www.selectagents.gov/sat/list.htm (page last reviewed 2025-01-14);
NCBI Taxonomy through E-utilities on the same day (name, rank, merged-into,
lineage). The test table `tests/fixtures/watchlist_ncbi_names.json` holds the
NCBI answers for every taxid of the shipped lists.

## How an entry reaches a report row

- A species entry is matched to a species row by name, alternative name,
  variant or taxid, and its reads are the row's cumulative reads, which
  contain every descendant (strain, subtype and serotype nodes below it).
  A strain or subtype that the database holds only as a node below the
  species is therefore counted, whether or not it has a row of its own.
- An entry above species rank (genus, family) is reached by its own name or,
  on a database whose taxids are NCBI's, by its own NCBI taxid; by nothing
  else (`broad_taxa.py`, design of 2026-12-11).
- Columns below: "species row" means the entry is a species and counts the
  species row with its descendants; "own row" means an entry above species
  rank counting its own row; "not covered" means no shipped list holds it.

## Viruses

| Select agent list entry | Entry in cdc_bioterrorism | Covered how | Note |
|---|---|---|---|
| Crimean-Congo haemorrhagic fever virus | Orthonairovirus haemorrhagiae (3052518) | species row | NCBI merged 1980519 into 3052518 |
| Eastern equine encephalitis virus | Alphavirus eastern (3426299) | species row | |
| Ebolavirus (Tier 1) | Orthoebolavirus zairense (3052462); Orthoebolavirus (3044781); Ebolavirus (186536) | species row (Zaire); own row (genus, two names) | Sudan, Bundibugyo, Tai Forest and Reston are species of the genus, reached only by the genus entries. 186536 was merged into 3044781; a database built before the rename has a row named Ebolavirus. A database whose genus row carries neither name is not reached |
| Lassa fever virus | Mammarenavirus lassaense (3052310) | species row | |
| Lujo virus | Mammarenavirus lujoense (3052314) | species row | |
| Marburg virus (Tier 1) | Orthomarburgvirus marburgense (3052505) | species row | Ravn virus is below the species: taxid 378809 "Ravn virus - Ravn, Kenya, 1987" sits under 3052505 at NCBI (checked with a subtree query), so the species row contains it. No genus entry is needed for Marburg: the genus Orthomarburgvirus (3044783) holds this one species |
| Monkeypox virus | Orthopoxvirus monkeypox (3431483) | species row | The list excludes clade II; clades are not separated by species or by a report row |
| Reconstructed 1918 pandemic influenza virus | none | not covered | An influenza A virus entry exists in the wastewater list (11320, below Alphainfluenzavirus influenzae). The reconstructed virus is a human H1N1 sequence; classification by k-mers cannot tell it from a natural H1N1 isolate |
| SARS-CoV | none in cdc_bioterrorism | not covered there | SARS-CoV (694009) and SARS-CoV-2 (2697049) are both below the species Betacoronavirus pandemicum (3418604). The wastewater list's entry for that species counts both under the label SARS-CoV-2. A reference-based classifier may not separate them |
| SARS-CoV/SARS-CoV-2 chimeric viruses | none | not covered | A manipulated genome has no taxon of its own; it classifies as SARS-CoV-2 or SARS-CoV. Not decidable from a taxonomic report |
| South American haemorrhagic fever viruses: Chapare | Mammarenavirus chapareense (3052302) | species row | |
| Guanarito | Mammarenavirus guanaritoense (3052307) | species row | |
| Junin | Mammarenavirus juninense (2169991) | species row | |
| Machupo | Mammarenavirus machupoense (3052317) | species row | |
| Sabia | Mammarenavirus brazilense (3052299) | species row | "Sabia virus" (2907957) is a node below that species at NCBI. The five are named individually in the list and individually here, so none needs a genus entry |
| Tick-borne encephalitis complex: Far Eastern subtype, Siberian subtype | Orthoflavivirus encephalitidis (3052465) | species row | Both subtypes are below the species at NCBI: the Siberian subtype is 2848311. NCBI has no node named for the Far Eastern subtype (a name search returned nothing); the unqualified "Tick-borne encephalitis virus" node 11084 and the species row are where such reads are counted. The European subtype (2848310) is below the species too, which the list does not regulate, so a European case raises the same alert |
| Kyasanur Forest disease virus | Orthoflavivirus kyasanurense (3048170) | species row | |
| Omsk haemorrhagic fever virus | Orthoflavivirus omskense (3048233) | species row | |
| Variola major virus, Variola minor virus (Tier 1) | Orthopoxvirus variola (3431487) | species row | One ICTV species; major and minor are not separated |
| Hendra virus (overlap) | Henipavirus hendraense (3052223) | species row | |
| Nipah virus (overlap, Tier 1) | Henipavirus nipahense (3052225) | species row | |
| Rift Valley fever virus (overlap) | Phlebovirus riftense (3052676) | species row | |
| Venezuelan equine encephalitis virus (overlap) | Alphavirus venezuelan (3426322) | species row | The list regulates subtypes IAB and IC only |

USDA Veterinary Services viruses, none held by any shipped list:

| Agent | NCBI taxon (rank) | Species it belongs to |
|---|---|---|
| African swine fever virus | 10497 (no rank) | Asfivirus haemorrhagiae |
| Avian influenza virus | 11320 Influenza A virus (no rank) | Alphainfluenzavirus influenzae (2955291); the list excludes low pathogenic strains, which a species or subtype row cannot separate |
| Classical swine fever virus | 11096 (no rank) | Orthopestivirus suis |
| Foot-and-mouth disease virus | 12110 (no rank) | Aphthovirus vesiculae |
| Goat pox virus | 186805 (no rank) | Capripoxvirus goatpox |
| Lumpy skin disease virus | 59509 (no rank) | Capripoxvirus lumpyskinpox |
| Newcastle disease virus | 2560319 avian paramyxovirus 1 (no rank) | Orthoavulavirus javaense (3051375); only virulent strains are regulated |
| Peste des petits ruminants virus | 2593991 (no rank) | Morbillivirus caprinae |
| Rinderpest virus | 11241 (no rank) | Morbillivirus pecoris; declared eradicated, so a read is a laboratory or database artefact more likely than a case |
| Sheep pox virus | 10266 (no rank) | Capripoxvirus sheeppox |
| Swine vesicular disease virus | 12075 (no rank) | Enterovirus betacoxsackie; the species also holds common human enteroviruses |

For these agents the taxon NCBI lists is a no-rank node below a species. An
entry would be written for the species (as the shipped lists do) so that the
node and its sister strains are counted; whether a species also holds
organisms outside the regulated agent (Enterovirus betacoxsackie, Alphainfluenzavirus
influenzae) is a decision for the owner.

## Bacteria

| Select agent list entry | Entry in cdc_bioterrorism | Covered how | Note |
|---|---|---|---|
| Bacillus anthracis (overlap, Tier 1) | Bacillus anthracis (1392) | species row | |
| Bacillus anthracis Pasteur strain | same entry | species row | A strain of B. anthracis; not separated |
| Bacillus cereus biovar anthracis (Tier 1) | none | not covered | NCBI has no taxon named for the biovar (search returned nothing on 2026-12-11). Such isolates carry the anthrax plasmids on a B. cereus chromosome and are classified as B. cereus or B. anthracis depending on the database; not decidable from a taxonomic report |
| Botulinum neurotoxin producing species of Clostridium (Tier 1) | Clostridium botulinum (1491) | species row, partly | The list also names neurotoxin-producing strains of Clostridium butyricum (1492) and Clostridium baratii (1561). Neither is held by any shipped list. Presence of the species does not show that the gene is present |
| Coxiella burnetii | Coxiella burnetii (777) | species row | |
| Francisella tularensis (Tier 1) | Francisella tularensis (263) | species row | Subspecies are below the species. The examples folder holds an optional subspecies list |
| Rickettsia prowazekii | Rickettsia prowazekii (782) | species row | |
| Yersinia pestis (Tier 1) | Yersinia pestis (632) | species row | Y. pestis and Y. pseudotuberculosis are close; classification of short reads between them is uncertain |
| Burkholderia mallei (overlap, Tier 1) | Burkholderia mallei (13373) | species row | Burkholderia pseudomallei is a near neighbour; under GTDB B. mallei is a lineage within B. pseudomallei (see the project guide, ambiguous_with) |
| Burkholderia pseudomallei (overlap, Tier 1) | Burkholderia pseudomallei (28450) | species row | |
| Mycoplasma capricolum (USDA) | none | not covered | NCBI 2095. Only the subspecies capripneumoniae is regulated; a species row cannot separate it |
| Mycoplasma mycoides (USDA) | none | not covered | NCBI 2102. Only subspecies mycoides small colony type is regulated |
| Rathayibacter toxicus (PPQ) | none | not covered | NCBI 145458 |
| Ralstonia solanacearum (PPQ) | none in cdc_bioterrorism | not covered there | Held by examples/agricultural_plant.yaml (305). Only race 3 biovar 2 is regulated, which a species row cannot separate |
| Xanthomonas oryzae (PPQ) | none in cdc_bioterrorism | not covered there | NCBI 347. examples/agricultural_plant.yaml holds Xanthomonas citri (346), a different species |

## Fungi, oomycetes and similar

| Select agent list entry | Entry | Covered how | Note |
|---|---|---|---|
| Coniothyrium glycines (PPQ) | none | not covered | NCBI 1077358 |
| Sclerophthora rayssiae (PPQ) | none | not covered | NCBI search by this name returned nothing on 2026-12-11; the name or its synonym needs checking before an entry is written |
| Synchytrium endobioticum (PPQ) | none | not covered | NCBI 286115 |

Whether a Kraken2 database holds a fungal or oomycete plant pathogen depends
on its build; the standard viral, bacterial and fungal libraries are not
known to hold these three, and this file did not inspect any database.

## Toxins

Abrin, botulinum neurotoxins, conotoxins, diacetoxyscirpenol, ricin,
saxitoxin, staphylococcal enterotoxins (A to E), T-2 toxin and tetrodotoxin
are not organisms. A report row for the producing organism (Ricinus communis,
Abrus precatorius, Staphylococcus aureus, Conus species, Fusarium species,
cyanobacteria and dinoflagellates, tetrodotoxin-carrying bacteria and
animals) shows that the organism's DNA is present and not that the toxin is
or can be made. The header of `cdc_bioterrorism.yaml` already excludes
toxin-only entries for this reason. The list also regulates nucleic acids
that encode the toxic forms; a taxonomic classifier does not see a gene
without its host genome.

## Entries in cdc_bioterrorism that the fetched list does not name

Brucella melitensis (29459), Brucella abortus (235), Brucella suis (29461),
Coccidioides immitis (5501), Coccidioides posadasii (199306), Hantaan virus
(3052480) and Sin Nombre virus (3052499) are in the shipped list but are not
in the list fetched on 2026-12-11. They may be intended as a wider biothreat
watch; the file header says "Federal Select Agents", so the owner may wish to
state which.

## Where metagenomic detection is not possible or needs a database

- The viruses need a database that holds them (PlusPF, PlusPFP or a custom
  build); a bacterial database has no viral row, so a verdict over it reads
  as no detection for them. The shipped list's `database_note` says so.
- Agents defined by a property below species level cannot be separated by a
  taxon: virulence of Newcastle disease virus, low pathogenic avian
  influenza, clade II monkeypox, VEEV subtypes, Ralstonia race 3 biovar 2,
  Mycoplasma subspecies, the anthrax plasmids of a B. cereus isolate, the
  manipulated and reconstructed viruses.
- A flextaxd or GTDB database may name or place a taxon differently (a
  grafted node, a renamed genus); the matching rule for rows above species
  rank is by name or NCBI taxid only, so such a row needs an entry under the
  name the database uses.
