# District and corridor coverage

Generated from the database on 2026-12-30 10:16 IST by `python -m scripts.ingest coverage`. Do not edit by hand.

**No corridor, and no district, is fully covered yet.** A corridor counts as fully covered only when every dataset below is present and fresh.

## Corridors

| Dataset | Almora – Dwarahat | Haldwani – Almora | Almora – Bageshwar | Bageshwar – Pithoragarh | Haldwani – Champawat |
|---|---|---|---|---|---|
| road geometry (both directions) | present | present | present | present | present |
| terrain | present | present | present | present | present |
| weather | present | present | present | present | present |
| official warnings feed | present | present | present | present | present |
| PWD closures feed | present | present | present | present | present |
| assistance providers | present | present | present | present | present |
| landslide history | **missing** | **missing** | **missing** | **missing** | **missing** |
| bus timetable | **missing** | **missing** | **missing** | **missing** | **missing** |
| bus observations | **missing** | **missing** | **missing** | **missing** | **missing** |
| shared-taxi observations | **missing** | **missing** | **missing** | **missing** | **missing** |
| **Total** | 6 of 10 datasets present | 6 of 10 datasets present | 6 of 10 datasets present | 6 of 10 datasets present | 6 of 10 datasets present |

### Imported roads

| From | To | Variant | Road km | Districts crossed |
|---|---|---|---:|---|
| Almora | Dwarahat | fastest | 72.0 | Almora |
| Dwarahat | Almora | fastest | 72.0 | Almora |
| Almora | Dwarahat | via Ranikhet | 79.7 | Almora |
| Dwarahat | Almora | via Ranikhet | 79.7 | Almora |
| Haldwani | Almora | fastest | 89.5 | Nainital, Almora |
| Almora | Haldwani | fastest | 89.5 | Almora, Nainital |
| Almora | Bageshwar | fastest | 72.1 | Almora, Bageshwar |
| Bageshwar | Almora | fastest | 72.1 | Bageshwar, Almora |
| Bageshwar | Pithoragarh | fastest | 121.4 | Bageshwar, Pithoragarh |
| Pithoragarh | Bageshwar | fastest | 121.4 | Pithoragarh, Bageshwar |
| Haldwani | Champawat | fastest | 168.8 | Nainital, Udham Singh Nagar, Champawat |
| Champawat | Haldwani | fastest | 169.8 | Champawat, Udham Singh Nagar, Nainital |

### Mapped providers within 5 km of each main road

- **Almora – Dwarahat**: fuel 1, medical 14
- **Haldwani – Almora**: fire 1, fuel 32, mechanic 35, medical 98, pharmacy 33, police 10, puncture 2
- **Almora – Bageshwar**: fuel 1, mechanic 1, medical 15
- **Bageshwar – Pithoragarh**: mechanic 1, medical 20, police 2
- **Haldwani – Champawat**: fire 1, fuel 40, mechanic 35, medical 103, pharmacy 33, police 9, puncture 2

## Districts

Only the corridors listed are covered; the rest of each district has places, providers, warnings and closure records but no road segments, weather or transit data.

| District | Corridors crossing it | Places | Providers (with phone) | PWD closure records | Not fully open | Active warnings |
|---|---|---:|---:|---:|---:|---:|
| Almora | almora-bageshwar, almora-dwarahat, haldwani-almora | 508 | 31 (2) | 261 | 3 | 2 |
| Bageshwar | almora-bageshwar, bageshwar-pithoragarh | 77 | 15 (0) | 110 | 0 | 2 |
| Champawat | haldwani-champawat | 71 | 17 (0) | 87 | 0 | 3 |
| Nainital | haldwani-almora, haldwani-champawat | 362 | 268 (11) | 178 | 1 | 3 |
| Pithoragarh | bageshwar-pithoragarh | 161 | 23 (0) | 231 | 4 | 2 |
| Udham Singh Nagar | haldwani-champawat | 53 | 182 (2) | 3 | 0 | 1 |

### Providers by type

| District | fire | fuel | mechanic | medical | pharmacy | police | puncture |
|---|---:|---:|---:|---:|---:|---:|---:|
| Almora | 0 | 4 | 0 | 27 | 0 | 0 | 0 |
| Bageshwar | 1 | 1 | 1 | 11 | 1 | 0 | 0 |
| Champawat | 0 | 4 | 0 | 12 | 0 | 1 | 0 |
| Nainital | 1 | 65 | 39 | 106 | 36 | 19 | 2 |
| Pithoragarh | 0 | 1 | 0 | 19 | 1 | 2 | 0 |
| Udham Singh Nagar | 2 | 55 | 4 | 110 | 0 | 11 | 0 |
