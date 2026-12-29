# Phase 7.5.2

Registration and resend now queue encrypted verification mail atomically. Reset requests queue encrypted links. Password changes queue token-free notices with a 24-hour delivery window. All publish only job IDs after commit. API response formats are unchanged.

Changed under apps/accounts/ in the verification step were views.py, emails.py and test_auth_outbox.py. Recovery added changes to password_reset.py, password_reset_emails.py, password_reset_views.py and another rollback test in test_auth_outbox.py. Added AGENTS.md and docs/{PRODUCT_STRATEGY,DESIGN_SYSTEM,ARCHITECTURE,PROJECT_STATUS,API_INTEGRATIONS,SECURITY,ROADMAP}.md.

On gather_test_db the baseline passed 84/84, the focused verification run passed 25/25 and the final accounts suite passed 89/89 in 64.219 seconds. Django checks passed and no migrations were needed.

No failing tests. The cache cooldown can delay a reset retry for 60 seconds after rollback. Tests used eager Celery and memory mail. Existing worker recovery was inspected but live infrastructure was not retested.

Next run an isolated non-eager worker and Beat smoke test with synthetic accounts and a private mail sink. Check commit timing, broker outage recovery and stale job cancellation before connecting a transactional provider.

## Phase 7.5.3 — local delivery and isolation

Reverified 89/89 before changes. Celery preferred environment broker settings over testing.py. The initial Beat check timed out and could have published synthetic job IDs or recovery messages on the configured broker. config/settings/testing.py now removes broker URL overrides. apps/accounts/test_auth_outbox.py verifies eager execution and memory read/write brokers.

Run .venv/bin/python scripts/worker_smoke.py from the backend root with an idle gather_test_db and empty outbox. Do not run concurrently with Django tests. The script starts private socket-only Redis, a solo worker and accelerated Beat. It uses a temporary key, a temporary mail sink and a synthetic account, then cleans up its own records and processes.

Final smoke passed with unavailable broker at registration, Beat recovery, stale verification cancellation, verification delivery, reset and change notice. Django checks passed, no model changes detected and 90/90 tests passed in 62.306 seconds. This does not validate external mail, concurrent production loads or exactly-once delivery.

Next configure and validate a trusted production frontend origin and transactional mail settings against a private sink. See together-app/docs/ROADMAP.md for the cross-repository backlog.

## V3 authentication checkpoint

Baseline 90/90. Final 93/93 passed on gather_test_db including production origin and disabled transport tests. Django checks and migration drift passed. Private Redis and Celery smoke passed during simulated broker outage with three file deliveries and stale cancellation.

Changed config/mail.py, config/settings/{development,production}.py and apps/accounts/test_mail_settings.py. Production requires a trusted HTTPS GATHER_FRONTEND_URL. Sending is deliberately disabled until approved, so do not deploy the queue against this transport. Development trusts the two local Next origins on port 3000 for CSRF. Next validate the same-origin account UI and email fragment flows.

## V3 browser verification

Backend b38d5e5, frontend 17cca89 and add7c7a. Two consecutive browser runs passed against the isolated Django server, including CSRF-protected writes, account links, cooldown and expired sessions. The worker smoke passed again after changing scripts/worker_smoke.py to avoid similarity between generated passwords and UUID emails. Password validators are unchanged. Real mail remains disabled. Next build private trips and enforce owner membership and cross-account denial before invitations.

## Gather Anywhere comparison and voting

Baseline 93 accounts tests and the separate Redis worker smoke passed. Added apps/anywhere/{engine,models,views,urls,tests}.py, migration 0001_initial and app/URL registration in config/settings/base.py and config/urls.py. The migration adds Shortlist and Ballot and was applied locally to gather_db. Test data remained in gather_test_db.

Django checks and migration drift passed. 104/104 accounts and Anywhere tests passed. Browser checks verified separate guest and organizer sessions, anonymous voting, refresh, closure and the existing account lifecycle. One expected cost difference in a new test was corrected after independent arithmetic.

No live travel data. Budgets are transient. Expired records require a retention policy. Next implement an explicitly confirmed conversion to a private trip with membership authorization and duplicate conversion protection.

## Owner-only trips and confirmed conversion

Added apps/trips models, views, URL configuration, tests and 0001_initial plus registration in config/settings/base.py and config/urls.py. The migration only creates the trips table and was applied locally. The owner's authenticated session scopes creation, listing, reading and editing. Active polls require a single confirmed leader. A transaction closes voting and creates one trip per poll. Ballot guests receive no membership.

111/111 tests passed on gather_test_db, including date constraints, CSRF, cross-account denial, rollback, ties, stale results, expiry and idempotency. System and migration checks passed. The browser test verified owner conversion, private notes surviving reload and a separate guest being denied. Next design explicit membership invitations and RSVP. Group mode currently records intent only.

## Private profile thumbnails

Frontend 1474487 uses the owner profile PATCH endpoint for photo updates and removal. Updated apps/accounts models.py, serializers.py, avatar.py, test_avatar.py, requirements.txt and additive migration 0004_user_avatar. Applied the blank avatar column locally. Pillow validates a bounded JPEG and re-encodes a 384px thumbnail. An initial test caught retained JPEG comments. Clearing metadata before encoding fixed it. Final system checks, migration drift and 113/113 tests passed. Browser tests exercised save, reload and removal. No public media endpoint. Thumbnails increase authenticated response sizes. Consider separate private storage as usage grows.

## Local planner and community discovery

Added apps/trips/discovery.py, fares.py, test_discovery.py and the additive 0002_city_posts migration. Updated models, serializers in views.py, URLs and the sample development environment. Applied the migration locally. The local planner forwards up to two previous exchanges and the selected destination to a loopback inference service with a private runtime key. It has no tools or access to the account record. No persistent conversation history. Run with the sibling together-app checkout as described in its docs/LOCAL_TESTING.md.

Private trips never create a listing by default. Only the owner can post or withdraw. Other signed-in members who look up that destination can see a theme and month for upcoming groups or a theme and rating for past trips. Changes to destination, mode or dates remove the listing. Self-reported reviews do not verify attendance. The latest 12 matches per category are shown. Badges derive from the owner's polls, conversions and published reviews.

119 backend tests passed on gather_test_db. No migration drift. The UI exercised real opt-in sharing, reviews and awards. The optional Travelpayouts integration accepts only airport codes and sends the provider credential as a header. Price results are indicative. The upstream responses were simulated in tests because no approved token is configured. Next verify authorized provider access, moderation and consent before any broader rollout.

## Trip Match

Added apps/anywhere/swipes.py, test_swipes.py, models.SwipeRound, the swipes URL and additive migration 0002_swipe_round. Applied locally. Hosts create one active 2–8 seat round. A signed 48-hour invitation admits guests. A row lock reserves a host seat and makes duplicate identical submissions idempotent. Only submitted players receive the leading destinations after the last vote. Ties are preserved and a match needs at least two likes. Ending a round clears ballots and revokes the link. Expiry denies access but does not purge rows.

122 Django tests passed with no migration drift. Integrated Chromium validated independent votes and revocation. Guest identity is session-based. A forwarded link or extra browser profile can consume a seat. Use private invitations only. Before a public release add automated retention cleanup, abuse controls, and consider individually revocable seats. No remote deployment.

## Trip Match preferences

An optional star can select one liked destination to break ties among leaders. Ballots without a star retain the original list format. Reveal still requires all players and at least two likes. No schema changes. Travel DNA and bookmarks remain in the browser. Verified 124 Django tests, plus the isolated browser signup, profile and multiplayer journeys.

## Private trip readiness

Apply trips migration 0003 before running the updated client. Owners can patch completed tasks using transport, stay, activities and payments. GET /api/v1/trips/?upcoming=1 includes ongoing and future trips in departure order. Tasks are private and do not verify reservations or payments. Concurrent edits replace the full checklist.

Django checks, migration drift check and 124 tests passed using isolated PostgreSQL. Browser tests verified persistence and the next trip summary. No existing development database was changed.
