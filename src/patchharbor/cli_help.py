"""The installed English operator manual, shared by every CLI help surface."""
from __future__ import annotations

import argparse
from textwrap import dedent


TOPICS = {
    'scripts': """
        SCRIPT INPUTS AND INTERPRETERS
          Deprecated fs run accepts one UTF-8 marked script, a ZIP ScriptBundle,
          a directory, or binary stdin. Filenames/extensions do not select a shell.
          A first-line shebang must be one of the supported exact forms:
            #!/bin/bash; #!/usr/bin/bash; #!/usr/bin/env bash
            #!powershell; #!powershell.exe
            #!/usr/bin/env powershell; #!/usr/bin/env powershell.exe
            #!pwsh; #!pwsh.exe; #!/usr/bin/pwsh
            #!/usr/bin/env pwsh; #!/usr/bin/env pwsh.exe
          Without a shebang the default is Bash on POSIX and powershell.exe on
          Windows. The required interpreter must be available; unsupported
          shebangs fail. Powershell runs without profile or interactive input.
          Every script requires a complete line exactly '# PATCHHARBOR'.

        DIRECTORY AND ZIP BEHAVIOR
          Directory discovery examines top-level regular non-symlink files, newest
          mtime first, then filename. One valid candidate is selected automatically;
          multiple candidates require an explicit numeric choice from stdin. Blank
          input/EOF cancels; no recursive directory or archive execution occurs.
          ZIP members that parse as marked scripts execute in archive entry order.
          Other members are byte-exact payloads written before the first script.
          Execution stops at the first nonzero script exit. A later failure does
          not roll back earlier writes. Scripts themselves are staged privately,
          and their working directory is the caller's CWD. The timeout applies
          to each script, with the displayed command default.
          These ScriptBundles have no repository binding, Result or replay receipt;
          they are not Task Bundles. fs run has no bundle-size --force switch.

        OPTIONAL SCRIPT MESSAGES
          '# PATCHHARBOR META NAME=value' is informational metadata. A message
          starts with '# PATCHHARBOR MESSAGE NAME START', contains only '# ' comment
          lines (or '#'), and ends with '# PATCHHARBOR MESSAGE NAME END'. Invalid
          optional metadata/messages warn and are ignored; they do not grant any
          permission or affect repository binding. The same script parser is used
          for a Task entrypoint.
          Next: inspect the actual script output and, with --log, the returned log.
          Use patchharbor help workflow for repository-bound development.
    """,
    'workflow': '''
        WORKFLOW
          Start in a local Git repository with a committed HEAD:
            patchharbor register
            patchharbor configure exchange-directory /absolute/exchange
            patchharbor bundle
          Send the returned State Bundle to your coding assistant. It contains
          the actual repository, CHAT_INSTRUCTIONS.md, environment.json and a
          reviewed runtime preparation helper. Review the assistant's Task Bundle.
          Publish exactly one complete ZIP, by atomic rename on the same filesystem,
          into Exchange. Do not copy a partial download under its final name.

          Let an existing watcher process it, or deliberately use manual mode:
            patchharbor execute --dry-run /absolute/task.zip
            patchharbor execute /absolute/task.zip
          Do not start a competing watcher or execution controller. Dry-run checks
          admission and attempts a Result; it neither runs the entrypoint nor proves
          execution. Read logs/run.json and logs/execution.log in the actual Result.
          Continue from that Result, including preserved changes after failure.

        NEXT STEPS
          Lost chat files or a new chat: create a fresh State with bundle.
          Lost execution evidence: a new State does not recreate an Execute receipt.
          Tests, commits and pushes are defined by the trusted entrypoint. PatchHarbor
          does not predict them, authenticate an author or sandbox executed code.
          Use 'patchharbor help packages' to prepare a Task Bundle.
    ''',
    'installation': '''
        INSTALLATION AND UPDATES
          Use a reviewed release wheel with CPython 3.10 or later. Git is required
          for repository operations; Bash or PowerShell is required by the entrypoint.
          Static pack/inspect/reference validation need neither Git nor a shell.
          Optional pipx installation:
            pipx install --python python3 /absolute/patchharbor-VERSION-py3-none-any.whl
          Or create a dedicated venv and install that wheel with its Python's pip.
          Obtain the wheel from a trusted release and verify its published SHA-256;
          these commands do not assume publication on a package index.

          Confirm the actual executable and 'patchharbor --version'. Updating source
          files does not replace an installed CLI or a running watcher. Let active
          execution finish, stop the old watcher deliberately, update its installation,
          and check the service's executable and arguments before starting it again.
          Never replace an active request's pinned runtime or template.

        UBUNTU DEB (SYSTEM-WIDE CLI, WATCHER AND PYTHON API)
          Supported acceptance profiles: Ubuntu 22.04/Python 3.10,
          Ubuntu 24.04/Python 3.12 and Ubuntu 26.04/Python 3.14, AMD64.
          Download patchharbor_VERSION-1_amd64.deb from the reviewed GitHub release.
          Check its SHA-256 against SHA256SUMS and, with a current GitHub CLI:
            gh attestation verify ./patchharbor_VERSION-1_amd64.deb --repo cdoehn/patchharbor
          Install locally:
            sudo apt install --no-install-recommends ./patchharbor_VERSION-1_amd64.deb
          Installation needs the system Python >=3.10 and Git. With dependencies
          already installed it works offline. It never uses pip or downloads Python
          packages and never starts or enables a watcher. Both commands are in
          /usr/bin. The public Python API is available to /usr/bin/python3.
          Bash completion and manpages come from this same CLI help:
            man patchharbor
            man patchharbor-watcher

        SIGNED APT SOURCE
          Use the published source after its release deployment is complete:
            curl -fsSLo /tmp/patchharbor.asc https://cdoehn.github.io/patchharbor/patchharbor.asc
            gpg --show-keys --with-fingerprint /tmp/patchharbor.asc
          Compare the full primary fingerprint with the reviewed GitHub release.
          Install only that verified key, scoped to this source with Signed-By:
            sudo gpg --dearmor --output /usr/share/keyrings/patchharbor.gpg /tmp/patchharbor.asc
            echo 'deb [arch=amd64 signed-by=/usr/share/keyrings/patchharbor.gpg] https://cdoehn.github.io/patchharbor/ stable main' | sudo tee /etc/apt/sources.list.d/patchharbor.list
            sudo apt update
            sudo apt install --no-install-recommends patchharbor
          Freeze or release automatic package upgrades explicitly:
            sudo apt-mark hold patchharbor
            sudo apt-mark unhold patchharbor
          A Debian revision such as 2.0.5-2 changes packaging without relabeling
          the product or its canonical Core-PYZ. Old package files remain immutable.

        CHANGING INSTALLATION ROUTES AND UPDATING
          Run 'type -a patchharbor patchharbor-watcher' to identify every launcher.
          A pipx/uv user launcher may precede /usr/bin. Remove the deliberately
          selected obsolete installation with its owning package manager; never
          delete an unrelated application-owned PYZ. pipx and venv remain supported.
          Let active Execute finish, stop the watcher deliberately, update, inspect
          the chosen executable/version and service arguments, then start it again.
          Package removal preserves your registry, repositories, Exchanges and
          application-owned runtimes. After a product-version update, create a new
          State Bundle. No previous-version packages are migrated.

        ARTIFACTS
          Complete releases contain full DEB, wheel, source archive, Core-PYZ,
          runtime-manifest.json and SHA256SUMS. The full installation includes the
          optional watcher. Core-PYZ includes only Core and can run without installation:
            python -I -S -B /absolute/patchharbor-VERSION.pyz --help
          Export your installed Core with 'patchharbor runtime export --help'.
          A PYZ does not install or update a watcher. On Android/Termux use manual
          Execute; the native watcher is supported on Linux and Windows.

        VERSION CHANGES
          State, Task and Result packages must match this tool's exact product and
          current format versions. Old packages and replay schemas are not migrated.
          Keep historical evidence; do not erase replay, registry or locks to bypass
          a mismatch. After a deliberate tool update, create a fresh State Bundle.
          CLI alias apply and deprecated fs run do not convert old packages.
    ''',
    'packages': '''
        STATE, TASK AND RESULT
          bundle creates a State: committed files, staged/unstaged changes and
          non-ignored untracked regular files. execute attempts a Result with the
          actual state and run evidence, even after failure or dry-run. Both can
          serve as the next Task's reference. Only Tasks execute. Git history,
          ignored files and virtual environments are not included. Review possible
          secrets before sharing snapshots; filenames do not prove package identity.

        PREPARE A TASK
          Prepare a private directory containing only intended files and one script
          with a line exactly '# PATCHHARBOR'. A POSIX example entrypoint is:
            #!/usr/bin/env bash
            # PATCHHARBOR
            set -euo pipefail
            python tools/run_tests.py --help
          Replace the example command with your project's explicitly agreed work.
          PowerShell entrypoints use the same marker. Interpreter selection and
          optional script messages: patchharbor help scripts. Payload files are written
          before the script runs; its working directory is the registered target.
          To stage multiple states, transport their deltas as script-owned data and
          gate each state before its commit. Do not preinstall the final state.

            patchharbor pack /private/contents --reference-bundle /absolute/state.zip \
              --entrypoint run.sh --mode run.sh=0755 --output-dir /private/output
            patchharbor inspect /private/output/task.zip --json
            patchharbor validate /private/output/task.zip \
              --reference-bundle /absolute/state.zip --json
          Use the actual path returned by pack, including any configured suffix.
          Pack captures intended contents once, generates task.json and passive
          PATCHHARBOR_META resources, and verifies the published bytes and binding.
          It does not execute, install, fetch, commit or start a watcher. It never
          replaces an existing output. The output directory must already exist and
          be outside the contents tree. --output and --output-dir are alternatives.
          Do not supply your own task.json or reserved metadata in contents.

        PAYLOADS AND MODES
          Normal files, explicit diff files applied by the entrypoint, and mixtures
          are supported. A diagnosis may contain only an entrypoint and make no commit.
          Paths must be relative with '/' separators and portable ASCII components
          using letters, digits, dot, underscore or hyphen. Maximum 128 characters
          per component and 512 per path. Reject '..', absolute paths, backslashes,
          device names, trailing dots/spaces, case collisions, .git, .patchharbor,
          links, reparse points and special files. No recursive archive execution.
          --mode is repeatable for distinct paths; use four octal digits, such as
          run.sh=0755 or private.txt=0600. Duplicate mode paths are errors.
          Existing ordinary permissions are retained; special mode bits are rejected.
          New regular files default to 0644. Explicit package modes cannot grant
          group/other write. Unix ownership and Windows ACLs are separate contracts.

        LIMITS AND FORCE
          Defaults: 256 MiB per artifact/content, 512 MiB expanded ZIP data,
          250,012 outer ZIP entries, 250,000 stored repository files, 10,000 pack
          filesystem nodes, and 128 KiB per handoff resource. Embedded Core-PYZ:
          16 MiB archive, 32 MiB contents, 1,000 entries and a 1 MiB recipe.
          Contents above 10 MiB generate warnings. --force explicitly bypasses byte
          and count budgets for that single bundle/pack/inspect/validate/manual execute
          call, including reference reading and Result publication. Each later caller
          must choose its own override. It never relaxes hashes, paths, versions,
          repository binding, replay or locks. Watchers cannot enable --force.

        RUNTIME PREPARATION
          Review and trust the delivered helper and the original reference first:
            python -I -S -B /private/tools/pyz_bootstrap.py /absolute/reference.zip \
              --trusted-source-sha256 FULL_SHA256 --prepare-in /private/new-runtime
          Use exactly its returned PYZ path. The helper also has --help and --force.
          Its runtime precheck is not full reference validation. Do not extractall,
          execute an unknown archive, install a fallback wheel or download a helper.
          A current reference may explicitly have no usable embedded runtime. Obtain
          a matching trusted Core; unsupported package versions remain rejected.
    ''',
    'watcher': '''
        WATCHER OPERATION
          From inside each Git repository with a committed HEAD, register it and
          configure its Exchange before starting a watcher:
            patchharbor register
            patchharbor configure exchange-directory DIRECTORY
          DIRECTORY is an explicit Exchange path outside registered repositories.
          Shared physical Exchanges are scanned once and routed by complete
          repository bindings.
          Foreground event mode (full installation only):
            patchharbor-watcher
          Linux uses inotify; Windows uses native directory notifications. Discovery
          follows five seconds of quiet. Events do not themselves authorize Execute.
          Existing subdirectory contents and Git-only changes do not trigger a scan.

          Explicit polling for CIFS or filesystems without reliable notifications:
            patchharbor watcher poll
            patchharbor watcher poll --interval 2.5
          The first check is immediate. The default four-second delay starts after
          each completed check, including a long Execute. Positive finite fractions
          are allowed. Checks never overlap. Stop foreground operation with Ctrl+C.
          There is no automatic switch from failed event mode to polling.

        LINUX USER SERVICE
            patchharbor-watcher --install-systemd-user-unit
            systemctl --user daemon-reload
            systemctl --user enable --now patchharbor-watcher.service
            systemctl --user status patchharbor-watcher.service
            journalctl --user -u patchharbor-watcher.service
            systemctl --user stop patchharbor-watcher.service
          The installer alone neither enables nor starts the service. It installs
          event mode, not a polling override. Inspect the generated ExecStart before
          enabling; deliberately configure polling if the filesystem requires it.
          Windows event mode runs in the foreground; this installer is Linux-only.
          On Termux/Android, use manual patchharbor execute. The native watcher is
          supported on Linux and Windows; this installer is not available on Android.

        SELECTION AND FAILURES
          Automatic discovery considers registered, configured repositories and
          native binding/replay eligibility. The newest eligible mtime_ns wins with
          a deterministic normalized-filename tie-breaker. Failed unchanged Tasks
          are not automatically retried; deliberate manual retries remain possible.
          Successful Tasks stay replay-protected. Idle/no candidate is not failure.
          See 'patchharbor help troubleshooting' for locks and incomplete attempts.
    ''',
    'monitor': '''
        READ-ONLY MONITOR
            patchharbor monitor
            patchharbor monitor --repo /absolute/repository --view live
            patchharbor monitor --once --json
          Interactive mode needs a terminal (at least 60 columns by 15 rows).
          --json requires --once. Each viewer keeps its own selection and filters.
          Observation does not execute, register, reserve or change replay/Git state.

        KEYS AND VIEWS
          1 overview; 2 exchanges; 3 bundles; 4 history; 5 logs; 6 live; 7 live-logs.
          Tab changes focus; arrows or j/k select/scroll; PageUp/PageDown scroll;
          / searches; Enter accepts and Escape cancels search; s reverses order;
          r refreshes; a toggles archive; g toggles Git details; v toggles full IDs;
          l selects the active operation and its live view; ? opens help; q exits.
          --match filters repositories; --artifact-match filters package names,
          complete hashes and run IDs. Short display IDs are never machine input.

        STATUS AND FRESHNESS
          Every view keeps the watcher state and five activity lines visible:
          two past steps, the running step, two conditional forecasts. Small green
          checks mean success, red crosses failure, cyan activity means running,
          purple means a forecast and gray means waiting or unknown. The spinner
          does not prove a future result. Tests/commits inside scripts are not guessed.
          Repository, package role, entrypoint and an unambiguous declared bundle
          number identify current work. A declaration is a label, not a success proof.
          Timestamps use local time and display the timezone; older events add dates.
          IDs default to six characters plus '...'; JSON preserves complete values.

        OBSERVATION LIMITS
          Repository interval defaults to 5 seconds (1..3600); each query defaults
          to 10 seconds (0.1..60). Slow sources remain independent and stale/error
          observations stay visible. Detail refresh is at least 10 seconds; background
          summaries at least 15 seconds and become unknown after 45 seconds.
          At most 256 targets/artifacts; child/registry output 4 MiB; observed
          artifacts 256 MiB total, 64 MiB each, expanded ZIP data 128 MiB; log tails
          64 KiB. Monitor limits are separate from manual bundle --force.
          Retained history is incomplete. An attempted record is not a live process.
    ''',
    'troubleshooting': '''
        DIAGNOSE THE ACTUAL RESULT
          Read logs/run.json and, if execution started, logs/execution.log. Check
          primary execution separately from Result publication, dry_run, full binding
          and any completed commits. Use configure show, context --json and read-only
          Git status/log. A filename or a dry-run does not prove successful Execute.
          --verbose exposes internal activity, but execute --verbose still executes.

        TOOL EXIT CODES
          0 success; 2 usage; 3 invalid script; 4 unreadable/invalid source;
          5 interpreter unavailable; 6 payload preparation; 7 execution/tool I/O;
          8 repository/registration; 9 state mismatch; 10 invalid/no eligible Task;
          11 Result publication; 12 repository busy; 13 unsupported repository state;
          124 timeout; 130 interruption. Entrypoint codes may use the same numbers:
          the structured primary_result identifies their actual origin.

        WHAT TO DO NEXT
          Usage: read the specific command's --help.
          Version/format mismatch: use matching current tools and create a fresh State;
          old packages are never migrated. Hashes do not authenticate their author.
          State mismatch: inspect actual changes and request a Task against that state.
          Busy repository: let its owning process finish; never delete lock files.
          Failed entrypoint: keep completed commits and changes; prepare a correction
          from the actual Result. Do not reset/clean or blindly rerun the old package.
          Missing Result: preserve printed emergency diagnostics, run.json, logs and
          verification.json; inspect actual HEAD/worktree. Fix the diagnosed cause,
          then bundle the current state. This does not recreate a missing receipt.

        RECOVERY AND ARCHIVAL
          Recovery requires full matching Task/Result hashes, bindings, run ID and
          anchored result evidence, a free real repository lock and a clean Git proof.
          'attempted', dirty files or a missing log/socket alone do not prove a crash.
          Never erase registry, replay or locks to make a task eligible.
          Archival moves only fully proven obsolete own bundles into the configured
          direct Exchange subfolder. Age/name alone are insufficient. Unproven,
          foreign, current and unsupported bundles remain untouched. Dry-run archives
          nothing. configure archive-dir --clear disables archival.

        NETWORK FILESYSTEMS
          CIFS may not provide usable notifications: explicitly choose watcher poll.
          Publication retries only typed file-stability failures with bounded backoff
          beginning at two seconds. Corruption and missing files are not retry success.
          Check installed executable/version, permissions, mount behavior and actual
          available RAM/disk. --force cannot repair corruption or notification support.
    ''',
    'cache': '''
        SCAN CACHE
          SHA-256 remains the complete content identity. Each Exchange scan still
          reads and hashes current file bytes; timestamps are never proof of equality.
          A local SQLite cache reuses small classification facts for identical content
          under the same tool build and resource policy. It stores no executable
          payload, execution success or replay authorization. Execute, recovery and
          archival retain their native fresh validation boundaries.
          The cache is disposable; a missing, busy, incompatible or invalid cache
          falls back to native classification. It is separate from durable replay
          evidence. Monitor observations retain their independent read-only validation.
          Installed canonical builds reuse it across restarts. Unprepared editable
          sources deliberately use a process-local build namespace.
          Performance measurements are a separate explicit development operation.
    ''',
}


COMMAND_GUIDES = {
    'configure': ('Local repository settings', 'Use configure show to inspect effective settings. Then create a State Bundle with bundle.'),
    'configure exchange-directory': ('Set Exchange', 'Run from the registered repository. DIRECTORY is created if needed and physically resolved. It must not overlap any registered repository. Shared Exchanges are allowed. Next: patchharbor bundle.'),
    'configure bundle-suffix': ('Bundle filename suffix', 'Choose SUFFIX or --clear, not both. The suffix is appended literally after .zip to State, Task and Result filenames. Maximum 32 portable characters. Next: create a fresh State to carry the preference to the chat.'),
    'configure archive-dir': ('Archive folder', 'Choose NAME or --clear. Default: PatchHarbor-Archive. NAME is one portable folder component, not a path. Empty disables archival. A leading dot is retained, without setting a Windows Hidden attribute. Next: configure show; see help troubleshooting for archival proofs.'),
    'configure show': ('Effective configuration', 'Read settings from .patchharbor/config.json in the registered CWD repository. If Exchange is unset, use configure exchange-directory DIRECTORY; otherwise use bundle. There is no global Exchange fallback.'),
    'register': ('Register a physical repository', 'Requires Git and a committed HEAD. Creates local identity/configuration and a central mapping; excludes .patchharbor through local Git exclude. Repeat registration reuses identity. --new-id deliberately replaces identity and invalidates old bindings. After a move, registration can update the path only when the old location is gone. Clones need their own registration. Next: configure show in that repository, then set Exchange if needed.'),
    'registry': ('Registered repositories', 'Next: registry list --json for complete IDs, or register REPOSITORY to add an instance.'),
    'registry list': ('List registrations', 'Reports status and paths without removing stale records. Full IDs are available with --json. Next: context REPOSITORY or unregister FULL_UUID after reviewing the intended instance.'),
    'unregister': ('Remove a central registration', 'Accepts a full UUID or repository path, never a shortened display ID. Removes the central mapping, retaining local .patchharbor identity/configuration and execution evidence. Next: registry list. Re-register the same instance to restore the mapping.'),
    'context': ('Current repository binding', 'Reports repository ID, base commit, state fingerprint and dirty state without creating a bundle. Use --json for machine input. Next: bundle REPOSITORY to share the complete state.'),
    'inspect': ('Inspect a Task without execution', 'Reads one explicit Task ZIP and validates its structure, version, contents and entrypoint. It does not verify author identity, live repository binding, replay eligibility or tests. Next: validate TASK_ZIP --repository REPOSITORY or --reference-bundle REFERENCE_ZIP.'),
    'validate': ('Validate a Task and optional binding', 'Without a binding option, checks only the package. --repository checks the current registered repository state; --reference-bundle checks a complete current State/Result. They are mutually exclusive. JSON lists scope and not_checked. This neither executes nor proves future eligibility. Next: review the task and use execute --dry-run TASK_ZIP in deliberate manual mode.'),
    'pack': ('Pack prepared contents', 'Requires CONTENT_DIRECTORY, --reference-bundle, --entrypoint and exactly one output option. The output directory must exist outside contents. Existing targets are never overwritten. Only selected regular contents are included; do not pre-create task.json or PATCHHARBOR_META. --mode is repeatable for distinct paths.\n\nExample:\n  patchharbor pack /private/contents --reference-bundle /exchange/state.zip --entrypoint run.sh --mode run.sh=0755 --output-dir /private/output\n\nNext: inspect and validate the returned path, then publish the complete ZIP or use deliberate manual Execute. See patchharbor help packages for paths, modes, limits and examples.'),
    'bundle': ('Capture a State Bundle', 'Requires a registered repository with a committed HEAD and valid local settings. --output-dir overrides the configured Exchange for this invocation. State captures base, staged, unstaged and untracked regular files, never ignored files or history. Next: send the returned State to the assistant. A State is not an Execute receipt. See help packages for limits and privacy.'),
    'execute': ('Execute one state-bound Task', 'Before execution Core checks full binding, paths, version, integrity, replay and locks. Payloads are written before the entrypoint runs in the target repository. Partial changes and successful commits remain after later failures; there is no global rollback. --dry-run does not run the script but may publish a Result. --timeout covers the entrypoint, not every publication step. Manual retry of a failed still-matching Task is deliberate; the watcher does not retry it automatically.\n\nExamples:\n  patchharbor execute --dry-run /exchange/task.zip\n  patchharbor execute /exchange/task.zip --timeout 7200\n\nNext: inspect the actual Result and logs before preparing another Task. Use help troubleshooting for errors. The deprecated apply alias uses this same current-package path.'),
    'watcher': ('Optional watcher', "Use watcher poll for timed checks; use the separate patchharbor-watcher executable for native events. The Core-PYZ does not contain the watcher. See 'patchharbor help watcher' for installation, service operation and recovery."),
    'watcher poll': ('Poll Exchanges', 'Requires the full installation and registered repositories with configured Exchanges. Check immediately, then wait --interval seconds after each completed check; no overlap and no filesystem events required. Default 4 seconds; finite positive fractions allowed. Ctrl+C stops foreground polling. Next: observe with monitor from another terminal. Never start a second controller for the same repositories.'),
    'runtime': ('Installed Core runtime', 'Use runtime export --output-dir DIRECTORY to obtain the canonical runtime of this installation. No downloads or installation occur.'),
    'runtime export': ('Export canonical Core-PYZ', 'DIRECTORY must be an explicit existing output directory. Exports only the loaded installation\'s verified, canonical Core-PYZ; never an arbitrary nearby runtime. Existing different bytes are not replaced. Unprepared or changed source installations report unavailability. Wheel/sdist and the exported PYZ use identical canonical bytes.\n\nNext: python -I -S -B /returned/patchharbor-VERSION.pyz --help\n\nThe full installation is still required for the watcher. JSON reports complete identity, warnings and any published path.'),
    'monitor': ('Observe repositories and Exchanges', "Use --once outside a terminal; --json requires --once. --repo accepts a full ID or path; --exchange selects a configured directory. No repository changes or execution are performed.\n\nExamples:\n  patchharbor monitor --view live\n  patchharbor monitor --once --json\n\nPress ? inside the viewer for English key help. All keys, status meanings and observation limits: patchharbor help monitor."),
    'fs': ('Independent deprecated script runner', 'Use fs run --help for files, directories, ZIP ScriptBundles and stdin. This is separate from repository-bound Tasks and creates no State/Result or replay receipt.'),
    'fs run': ('Run an explicit ScriptBundle', 'Each script must contain the exact # PATCHHARBOR marker. PATH may be a script, ZIP ScriptBundle or directory; omitted PATH reads stdin. Directory mode selects among valid candidates. ZIP payloads are byte-exact and scripts execute in archive entry order; see patchharbor help scripts for the full input/interpreter/message contract. Runs in CWD, without repository binding or Result publication. --log preserves merged output and metadata in a temporary log. Exit codes retain the child outcome.\n\nExamples:\n  patchharbor fs run /private/script.sh\n  patchharbor fs run /private/scripts.zip --log\n\nNext: read the actual output/log. For repository work use the workflow described by patchharbor help workflow.'),
}

ARGUMENT_HELP = {
    'name': 'one portable archive folder name; empty disables archival',
    'task_zip': 'explicit current Task Bundle ZIP; suffix does not determine its type',
    'repository': 'registered repository path for a fresh binding check',
    'reference_bundle': 'explicit current State or Result ZIP to validate and bind against',
    'content_directory': 'private directory containing only the intended payloads and entrypoint',
    'entrypoint': 'relative path of the marked Bash or PowerShell script inside contents',
    'output': 'exact new Task ZIP path; its parent must exist outside contents',
    'output_dir': 'existing explicit destination directory; no implicit install or overwrite',
    'modes': 'repeatable explicit POSIX mode for a distinct payload path, e.g. run.sh=0755',
    'json_output': 'write the versioned machine-readable result without decoration',
    'view': 'initial view (default: overview); keys 1 through 7 switch views',
    'interval': 'repository refresh interval in seconds, 1..3600 (default: 5)',
    'query_timeout': 'per-source query timeout in seconds, 0.1..60 (default: 10)',
    'once': 'print one observation and exit; required with --json',
}


def help_topic(topic: str) -> str:
    """Return installed documentation without importing or observing Core state."""
    return dedent(TOPICS[topic]).strip() + '\n'


def complete_parser_help(parser: argparse.ArgumentParser) -> None:
    """Attach the one canonical command manual to the actual parser grammar."""
    parser.formatter_class = argparse.RawDescriptionHelpFormatter
    name = parser.prog.removeprefix('patchharbor ')
    if name in COMMAND_GUIDES:
        title, guide = COMMAND_GUIDES[name]
        parser.description = title + '\n\n' + (parser.description or '')
        parser.epilog = '\n\n'.join(part for part in (parser.epilog, guide) if part)
    seen = set()
    for action in parser._actions:
        if action.help is None and not isinstance(action, argparse._SubParsersAction):
            action.help = ARGUMENT_HELP[action.dest]
        if isinstance(action, argparse._SubParsersAction):
            for child in action.choices.values():
                if id(child) not in seen:
                    seen.add(id(child))
                    complete_parser_help(child)
