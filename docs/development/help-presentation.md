# CLI help presentation contract

The installed English CLI is the operator manual. This engineering contract
describes its rendering boundary, not a second command reference.

The visual reference is the supplied SpecRoad help design 15 (Registerbaum):
alphabetical command groups, tree branches, indented descriptions, section rules
and role-based colors. Help uses apricot headings (#ffcc88), pink command names
(#f4b7ce), periwinkle options (#c3cbff), mint shell programs (#a5e5e0) and muted
rules (#a8849b). It does not change terminal background, font, scrollback or mode.
Color only decorates information also expressed by headings, labels and branches.
No progress indicator or completion claim implies an operation ran while reading help.

## Ownership

- `cli_help_catalog` reads the real parser grammar into immutable help records.
  Aliases, metavars, constraints, defaults and hidden actions come from argparse;
  there is no independently maintained command or option list.
- `cli_help_layout` wraps visible text before coloring, builds the letter register
  and renders both parser help and the existing English operator topics.
- `cli_help_parser` routes help, version output and usage errors to the supplied
  stdout/stderr. Core and standalone watcher share the same help boundary.
- `cli_help` remains the canonical operator prose; `cli_style` owns request-local
  output preferences and the semantic palette. No extra rendering dependency.

Help must not read registrations, inspect repositories, start polling, install
a service, execute a package or fetch data. Parser action/exit behavior and the
machine-result schemas are unaffected by help styling. Root/group help points
to the next command's help; detailed operating guidance stays in the CLI.

## Output policy and acceptance

ANSI is restricted to terminal output and suppressed by `--plain`, `--no-color`,
`NO_COLOR` (including an empty value), or `TERM=dumb`. Plain and redirected help
use ASCII branches. Encodings without box drawing use ASCII branches too;
remaining unsupported characters are visibly escaped. The policy is scoped to
one invocation, including nested help and flags following `--help`.

Width comes from the actual output terminal when available, otherwise the normal
terminal-size fallback. Wrapping must preserve information and option spellings;
an indivisible long token can exceed the target width. Raw control sequences in
help text must not become terminal actions. Coloring follows wrapping so escape
sequence bytes do not affect alignment.

Acceptance exercises every real command and alias, operator-topic completeness,
standalone watcher help without side effects, actual output routing, constraints,
plain/no-color/nonterminal modes, narrow widths and ASCII-only streams. Existing
execution, protocol and distribution gates remain mandatory. No screenshots or
Markdown wording are used as execution or correctness evidence.

## Bundle 142: two W/R/C sequences

| Phase | Change |
| --- | --- |
| HELP-W1 | Alphabetic register and semantic CLI help colors |
| HELP-R1 | Stream routing, color switches, encoding and narrow output |
| HELP-C1 | Separate grammar records, layout and parser output |
| HELP-W2 | Operator topics and standalone watcher use the same presentation |
| HELP-R2 | Expose constraints and verify every public help route |
| HELP-C2 | Remove old line-color heuristics and document the engineering boundary |

Dev performs static analysis only. Apply installs each sequential state, runs
the complete suite with automatic workers, validates evidence/source binding and
only then commits that state. A failed gate preserves progress and stops the
sequence. This bundle does not change the release version, push, tag or release.


## Shared watcher presentation boundary

The standalone watcher console may import only the explicitly named shared help
text, help parser and output policy. Services and the isolated worker retain their
existing public Core boundaries. A separate static architecture gate follows the
complete project dependency closure of those three presentation entry modules;
only the named presentation modules and their passive data dependencies are
allowed. Indirect Core API, repository, Git, execution or watcher dependencies
are rejected too. This is not permission for watcher orchestration to import CLI
implementation or for help rendering to observe a repository.

Bundle 143 resumes the failed fourth state of bundle 142, retains its three
accepted commits and all pending changes, and includes the unexecuted HELP-R2
and HELP-C2 states with the architecture correction preserved in both. The
private draft has no new acceptance claim; each remaining state still requires
its own full-suite Apply gate before its commit.
