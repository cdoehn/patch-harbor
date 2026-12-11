# PatchHarbor 2.0.5 — Work, Right, Clean

Prepared against the verified native Result at d1c8fff4dd93271f228dbc332d2795fa9bf86de1.
The requested scope is the open issues #5, #6, #7 and #8. Development uses static
analysis only. The Apply bundle runs the full automatic-worker suite before
each actual commit; it preserves successful commits and any failed working state.
No push, tag, publication or running watcher change is part of preparation.

## Commit sequence

1. W1: standalone chat output CLI, schemas and machine rendering (#5).
2. R1: pin both helpers in current bundle metadata and distribution recipes (#5).
3. C1: shorten chat instructions to tool references and document the contract (#5).
4. W2: distinguish the selected execution bundle using the existing palette (#8).
5. W3: build an offline DEB from the checked wheel; generated completion/manpages (#7).
6. R3: installed-package acceptance on Ubuntu 22.04, 24.04 and 26.04 AMD64 (#7).
7. W4: signed immutable APT inventory and packaging revision support (#7).
8. R4a: six-file release inventory and distinct Debian revision tags (#7).
9. R4b: bind DEB acceptance, original bytes and attestations to release publication (#7).
10. W5: commit-bound test status badge with a metadata-only refresh workflow (#6).
11. C2: release 2.0.5 version, English installation guidance and complete static review.

Each step includes the tests required by its behavior. Core-PYZ, wheel and sdist
retain their existing gates. The release adds DEB verification; Windows testing
remains independent. No package install starts or enables a watcher. Personal
pipx/venv installations and application-owned PYZ files remain supported.

## Release prerequisites

The repository currently has no GitHub Pages site or APT signing secrets.
Publication requires Pages configured for GitHub Actions and a dedicated
APT signing key/fingerprint configured for the publisher. Preparation writes
neither a private key nor a public deployment. Missing signing configuration
must fail publication clearly, never produce an unsigned repository.

A successful local Apply is followed by explicit GitHub prepare/acceptance,
artifact verification, authorized tag and publication. Issues stay open until
their actual acceptance and deployment requirements have been met.
