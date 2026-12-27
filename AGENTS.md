# Gather backend

Read docs/PROJECT_STATUS.md before continuing. Keep milestones small and preserve API contracts, CSRF, session security and account privacy. Review git diff after each milestone.

Run from the backend root with local PostgreSQL available.

    .venv/bin/python manage.py check
    .venv/bin/python manage.py makemigrations --check --dry-run
    .venv/bin/python manage.py test apps.accounts --settings=config.settings.testing --keepdb --verbosity=2

Use gather_test_db for tests. Never reset development data, delete migrations, expose credentials or log live links. Keep secrets out of Git. Obtain approval before destructive operations, deployment or billing. Record changes, results, limitations and next steps in docs/PROJECT_STATUS.md.

Include apps.trips and apps.anywhere alongside apps.accounts in regression runs. Never use guest links or personal budgets in log output or screenshots. Validate poll ownership, revocation and duplicate submissions.
