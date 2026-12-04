"""Pure next-step decisions from confirmed outcomes; never performs an action."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class NextAction(str, Enum):
    CHECK_CONFIGURATION = 'check_configuration'
    CONFIGURE_EXCHANGE = 'configure_exchange'
    CAPTURE_STATE = 'capture_state'
    SHARE_STATE = 'share_state'
    CHECK_BINDING = 'check_binding'
    REVIEW_TASK = 'review_task'
    REVIEW_RESULT = 'review_result'
    REVIEW_DIAGNOSTICS = 'review_diagnostics'
    WAIT_FOR_OWNER = 'wait_for_owner'
    REVIEW_REGISTRY = 'review_registry'
    READ_RUNTIME_HELP = 'read_runtime_help'
    READ_WORKFLOW = 'read_workflow'


@dataclass(frozen=True)
class NextStep:
    action: NextAction
    path: str | None = None


def next_step(command: str, *, success: bool, path: str | None = None,
              reason: str | None = None, dry_run: bool = False,
              exchange_configured: bool | None = None) -> NextStep:
    """Use actual outcomes only; never infer script tests, commits or future work."""
    if not success:
        return NextStep(NextAction.WAIT_FOR_OWNER if reason == 'repository_busy'
                        else NextAction.REVIEW_DIAGNOSTICS, path)
    if command == 'register':
        return NextStep(NextAction.CHECK_CONFIGURATION, path)
    if command == 'configure':
        return NextStep(NextAction.CAPTURE_STATE if exchange_configured
                        else NextAction.CONFIGURE_EXCHANGE, path)
    if command == 'context':
        return NextStep(NextAction.CAPTURE_STATE, path)
    if command == 'bundle':
        return NextStep(NextAction.SHARE_STATE, path)
    if command == 'inspect':
        return NextStep(NextAction.CHECK_BINDING, path)
    if command in ('pack', 'validate') or command == 'execute' and dry_run:
        return NextStep(NextAction.REVIEW_TASK, path)
    if command == 'execute':
        return NextStep(NextAction.REVIEW_RESULT if path else NextAction.REVIEW_DIAGNOSTICS, path)
    if command in ('registry', 'unregister'):
        return NextStep(NextAction.REVIEW_REGISTRY)
    if command == 'runtime':
        return NextStep(NextAction.READ_RUNTIME_HELP, path)
    return NextStep(NextAction.READ_WORKFLOW)


def guidance_text(step: NextStep) -> str:
    """Human instructions are descriptions, never executable command strings."""
    descriptions = {
        NextAction.CHECK_CONFIGURATION: 'In this repository, run patchharbor configure show; set exchange-directory if needed.',
        NextAction.CONFIGURE_EXCHANGE: 'Run patchharbor configure exchange-directory DIRECTORY in this repository.',
        NextAction.CAPTURE_STATE: 'Run patchharbor bundle in this repository to capture a fresh State Bundle.',
        NextAction.SHARE_STATE: 'Give this State Bundle to your assistant; read patchharbor help workflow for the handoff.',
        NextAction.CHECK_BINDING: 'Use patchharbor validate with an explicit --repository or --reference-bundle.',
        NextAction.REVIEW_TASK: 'Review the Task. Let the existing watcher handle it, or deliberately choose manual Execute; do not start a competing controller.',
        NextAction.REVIEW_RESULT: 'Read logs/run.json and logs/execution.log in this Result before preparing the next Task.',
        NextAction.REVIEW_DIAGNOSTICS: 'Preserve the actual state and diagnostics; read patchharbor help troubleshooting before retrying.',
        NextAction.WAIT_FOR_OWNER: 'Let the process owning the repository lock finish. Do not delete locks or start another Execute.',
        NextAction.REVIEW_REGISTRY: 'Use patchharbor registry list --json for complete IDs, then inspect the intended repository with context.',
        NextAction.READ_RUNTIME_HELP: 'Run the returned PYZ with Python -I -S -B and --help; it does not install a watcher.',
        NextAction.READ_WORKFLOW: 'Read patchharbor help workflow for the repository workflow.',
    }
    text = descriptions[step.action]
    return text if step.path is None else text + '\nRelated path: ' + step.path
