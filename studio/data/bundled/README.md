# Private bundled catalog (never commit the zip)

## Preferred pack (Summer zip)

Place the commercial Summer pack here for private / customer builds:

`Summer-2027-research-data-20261122.zip`

Or set `SUMMER_ZIP` to its absolute path. Optional exclusions (one professor name per line): `exclusions.txt`.

## Automatic fallback (Global Faculty Intelligence)

If the Summer zip is absent, Studio loads the Dec 2026 master workbook when present at:

`data/catalog/Academic_Studio_Global_Faculty_Intelligence_Dec_2026.xlsx`

That is the Product 01 catalog advertised on `/offer` (~1,015 faculty). Only when both are missing does the app fall back to the synthetic Ada/Ben/Cara mini seed.

`.gitignore` blocks `*.zip` under this directory. Run `python -m studio.packaging_scan` before any public export.
