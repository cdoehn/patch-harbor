# Bundle resource boundaries

The installed operator manual is `patchharbor help packages`. This is the
implementation contract for `bundle_limits` and the public API.

| Ressource | Standardgrenze | Mit `--force` |
| --- | --- | --- |
| Eingabe-ZIP und erzeugtes Task-ZIP | 256 MiB | Keine Software-Größengrenze |
| Einzelner Inhalt | 256 MiB | Keine Software-Größengrenze |
| Entpackte Inhalte / Snapshot-Rekonstruktion | 512 MiB | Keine Software-Größengrenze |
| Äußere ZIP-Einträge | 250.011 | Keine Mengengrenze |
| Gespeicherte Repository-Dateien | 250.000 insgesamt | Keine Mengengrenze |
| Knoten beim Pack-Scan | 10.000, einschließlich Verzeichnissen und Wurzel | Keine Mengengrenze |
| Begleitdokument je Datei | 128 KiB | Keine Software-Größengrenze |
| Eingebettete Runtime | 16 MiB PYZ, 32 MiB Inhalt, 1.000 Einträge, 1 MiB Rezept | Ressourcenbudgets aufgehoben |

Task- und Referenz-ZIPs unterstützen ZIP64. Die kanonische Runtime behält ihren
eigenen geschlossenen ZIP-Profilvertrag. `--force` ändert keine Formatmerkmale,
Pfadlängen, zulässigen Dateitypen oder Namensräume.

CRC, vollständige Hashes, tatsächliche Größen gegen Deskriptoren, Dateizustand
während des Lesens, Marker und Produktversion werden weiter geprüft. Ebenso
gelten Repository-Bindung, Locks, Replay, No-overwrite und Entrypoint-Regeln.
`--force` repariert keine beschädigte Referenz und erteilt keine neue
Ausführungsberechtigung. Verfügbarer Speicher, Plattenplatz, Python und
Betriebssystem bleiben die praktischen Grenzen; Inhalte werden weiterhin zum
Teil vollständig im Speicher gehalten.

Watcher und `execute --automatic` haben keine Force-Freigabe. Ein solcher Task
wird bewusst mit dem manuellen Befehl ausgeführt. Die begrenzte Beobachtung im
Monitor und Profiling-Grenzen sind eigene Verträge und werden nicht verändert.

## API call scope

`force=True` is explicit per API operation, including helper `assess`, `prepare`
and `import_api`. A helper invocation does not enable overrides in a loaded Core.
`bundle`, `pack_task`, `inspect_task`, `validate_task`, `read_reference_snapshot`,
`execute`, `execute_guarded` and `dry_run` each default to `force=False`.
The context is reset on success, error or interruption; concurrent calls do not
share it. Packages and machine JSON contain no persistent force permission.
