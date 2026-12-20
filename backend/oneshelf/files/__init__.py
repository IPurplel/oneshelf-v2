"""Phase 3: permanent files on the content disk (docs/plan/phase-3.md, ARCHITECTURE 8.7).

Storage roots, the commit journal, the content store, the local index, the download engine, the importer and the
nightly backup. Owned like ``library`` and ``reader`` (ARCHITECTURE 3 boundary rules). The shared pure modules
(``types``, ``local_index``, ``cbz``, ``paths``, ``household_repo``, ``jobs_repo``) are contracts: they change only
through the lead.
"""
