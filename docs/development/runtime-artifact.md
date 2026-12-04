# Canonical Core-PYZ artifact

## Kanonisches Core-PYZ-Profil

Das neue geschlossene Profil `patchharbor-core-no-watcher-v1` verwendet
`patchharbor/_runtime/pyz-recipe.json`, Marker `patch-harbor-pyz-recipe`,
Rezeptversion 1 und Content-ID-Verfahren `patchharbor-pyz-content-v1`.
`runtime_pyz.py` prüft Daten; es führt keine darin beschriebenen Module aus.

Das sortierte finite Inventar enthält Root-`__main__.py`, Core-Code, Typingmarker,
Chatvorlage, API-Dokumentation, Lizenz und das generierte `_pyz_identity.py`.
`__main__.py` stammt ausschließlich aus der inventarisierten Ressource
`patchharbor/_runtime/pyz-main.py` mit gleichen Bytes. Der Einstieg prüft
Python >=3.10 vor dem ersten Core-Import. Only the current product and format versions are supported. Watcher code,
dist-info, foreign packages, bytecode, hooks, old wheel identities and nested
runtime artifacts are excluded. The normal installation wheel and sdist remain
supported distribution artifacts. They are not embedded legacy runtime formats.

Die Ableitung ist endlich: Producer-ID aus versioniertem Inventar ohne eigene
Identitätsdatei; daraus feste Identitätsbytes; vollständiges Inventar samt
Identitätsdatei ergibt Content-ID; erst das fertige ZIP ergibt den Artefakthash.
Kanonisches JSON ist ASCII-kompatibles UTF-8 mit sortierten Schlüsseln, kompakten
Separatoren und genau einem LF. Rezept und Identität hashen sich nicht selbst.

Das ZIP verwendet STORED, v20, reguläre 0644-Dateien, Unix-Erzeuger, feste 1980-Zeit,
lexikografische Reihenfolge sowie leere Flags/Extra-/Kommentarfelder. Vor dem
ZipFile-Inventar wird das tatsächliche begrenzte Zentralverzeichnis durchlaufen;
gefälschte Zähler verbergen keine zusätzlichen Einträge. Lokale Header, Inventar,
CRC/Größen und sämtliche finalen kanonischen Bytes werden geprüft. Grenzen:
16 MiB Artefakt, 32 MiB Inhalte, 1.000 Einträge, 1 MiB Rezept; das übergeordnete
Resultbudget bleibt zusätzlich relevant.

Der normale Build bereitet seit PP-06B ausschließlich das PYZ-Profil vor.
Installationswheel und sdist bleiben normale Distributionsartefakte; neue Results
enthalten genau eine PYZ oder ein begründetes unavailable ohne Artefakt.
Alte Wheel-Identitäten/-Ressourcen werden weder in die PYZ noch in das neue
vorbereitete Profil übernommen. Die Legacy-Wheel-Buildhelfer sind entfernt;
historische ZIPs dienen nur noch als unveränderte negative Datenfixtures.
Build-Helfer werden über einen privaten am Quellpfad verankerten Namensraum geladen,
niemals aus einem zufälligen gleichnamigen Paket in CWD oder Site-Packages.

`scripts/build_release.py --outdir dist` erzeugt Wheel, sdist und den kanonischen
PYZ-Kandidaten. Die bestehende Python-Rückgabe `(wheel, source_distribution)` bleibt
kompatibel. Kandidat und installierte Rezeptmaterialisierung müssen bytegleich sein.
Die gemeinsame Core-Parität, eigene Ressourcen und produktive Result-Erzeugung
werden ab PP-06B einschließlich Erstnutzung und drei Generationen geprüft.

Ab 1.8.0 liefert der öffentliche [Runtime-Export](runtime-export.md) dieselben
Bytes ohne Result-Voraussetzung. Die [Release-Anleitung](release-runtime.md)
bindet die tatsächlichen Downloadassets, Commit, Manifest und Prüfsummen.

## Herkunftsgebundene Ressourcen

`runtime_sources.py` bindet Ressourcen an das tatsächlich geladene Modul. Für
Verzeichnisinstallationen prüft der gemeinsame Reader reguläre Dateien,
No-follow-Elternidentitäten, Größen und stabile Lesevorgänge. Für ZIP-Importe
wird das konkrete Archiv des geladenen `zipimporter` begrenzt erfasst und sein
gesamtes kanonisches PYZ-Profil geprüft. Kein konstruierter Dateisystempfad
innerhalb eines ZIPs, keine Extraktion, kein Cache oder fremdes Metadatenpaket.

`PyzProvider` ist auf einen Auftrag begrenzt. Er bindet das beim Paketimport
festgehaltene `_pyz_resource_id` an das vorbereitete Rezept und alle aktuellen
Ressourcenbytes. Ein später kohärent ersetzter Build gleicher Version wird als
`source_changed` erkannt. Bereits fixierte Bytes bleiben für den laufenden
Auftrag verwendbar. Fehlende, ungültige und zu große Ressourcen werden getrennt
als unavailable gemeldet; unerwartete Programmfehler und Abbrüche bleiben sichtbar.

`pack` verwendet bei vorhandenem PYZ-Literal diesen Provider für seine Vorlage,
sonst den ausdrücklich verankerten Source-Vertrag. Der Legacy-Provider ist
entfernt. Ein defektes eigenes PYZ-Profil wird nicht mit einem Wheel oder
CWD-Dokument verdeckt. Die API benötigt dafür keine Installation, Schreibrechte
im Runtimeverzeichnis oder externen Werkzeuge. Verzeichnis und daraus gebaute
PYZ liefern dieselben kanonischen Artefaktbytes und Dokumente.

Der gemeinsame Result-Capture verwendet ab PP-06B diese PYZ. Bei optionalen
Runtimefehlern darf eine Pflichtvorlage nur durch eine begrenzte eigene Prüfung
gegen geladenen Producer-ID, Rezept und exakte Vorlagenbytes erhalten bleiben.
Diese Prüfung behauptet keinen vollständigen gültigen Runtime-Artefaktbestand.
