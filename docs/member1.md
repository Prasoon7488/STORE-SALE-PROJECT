# Member 1 · Data engineering

Own retail/data, tests/data and the EDA output. Review shared schema edits with Member 2. Source files, grains, exact field ordering and point-in-time availability are listed in [contracts](contracts.md).

Run from the activated repository root. The first command generates seven small source files. The next two produce immutable Bronze, Silver quarantine, Gold and an EDA figure. The last command exercises invalid dates, required fields, conflicting keys, reference integrity, time boundaries and leakage.

~~~powershell
python -m workshop.fixtures raw --out work/m1/raw
python -m retail.data.prepare --source work/m1/raw --lake work/m1/lake
python -m retail.data.eda --lake work/m1/lake --out work/m1/eda
python -m pytest tests/data -q
~~~

For the supplied files use the full commands in README. Inspect lake/current.json, the batch manifest, silver/<batch>/profile.json and quarantine before handing over the Gold path. Send Member 2 the batch ID, ordered feature version, partition counts, forecast origin and sample order. Supply aggregate EDA and the missingness report. Keep raw rows in governed storage.

~~~powershell
git switch feature/data-engineering
git add retail/data tests/data
git diff --cached --stat
git commit -m "Validate retail inputs and publish versioned feature blocks"
git push -u origin feature/data-engineering
~~~

Commit only changed files. Describe how a missing calendar date leaves a lag empty and why a city holiday applies only to stores in that city. Show the future-mutation test and explain why transactions stay in Silver.
