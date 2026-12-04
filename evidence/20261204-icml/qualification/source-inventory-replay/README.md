# Original source inventory replay

The immutable Git replay deliberately reports five original-inventory byte
mismatches at the original publication commit. All five are CRLF/LF-only
differences: four historical records/license files and plan/protocol.json.
Their parsed JSON values are unchanged. All 122 other original entries,
including every harness entry in the staged source inventory, match exactly
at that Git revision. The actual spooled outer wrapper is retained separately;
the source inventory alone does not prove its runtime byte identity.
Both later controller inventories match completely at their declared freezes.

The privately retained original stage-code archive matches all 127 original
inventory entries. `inventory-differences.json` binds its archive SHA-256 and
each original/Git byte variant. All five exact original variants are provided
under `original-byte-variants/`; none replaces the public historical record,
protocol, or original code-manifest. There was no executed-code, seed, gate,
numeric configuration or result change associated with these newline variants.

To reconstruct the original 127-file inventory, read files from original Git
commit 3af3f4b2f4cb0418f85304ac9254491be8b8c847 and use the five explicitly
mapped original variants for those paths, then verify every hash/size in the
original code-manifest.json. The remaining capsule file is the manifest itself.
Do not treat the latest branch as that original capsule: later validators and
analysis were added under their separately documented freezes.

`analysis/verify-git-freezes.py` is the reproducible Git-object-only check; its
five false matches are retained rather than silently normalized. Run it with
--repository <REPO> --output <NEW_JSON>. `inspect-private-capsule.py` records the
additional comparison when the privately retained original archive is supplied:
run it with --repository <REPO> --capsule <ORIGINAL_ARCHIVE> --output <NEW_JSON>.
The original archive is not publicly hosted; public readers can independently
verify its 127 file identities using the Git objects and five supplied variants.

These checks establish source-byte accounting. Runtime identity, spooled
Slurm scripts, request/counter consistency and scientific claims require their
separate evidence. No campaign superiority or quality PASS is inferred.
