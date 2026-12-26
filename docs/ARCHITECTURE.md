# Authentication architecture

Next.js calls the versioned Django REST API with session cookies and CSRF protection. PostgreSQL holds users, verification hashes and encrypted outbox records.

Registration wraps user creation and verification issuance in one transaction. Resends reuse the locked issuance service. Recovery uses Django reset tokens and a cache cooldown. Password updates, verification invalidation and notification creation commit together.

After commit, Celery receives a job UUID on gather.email. Workers claim leases, validate recipients and token state, then deliver. Beat requeues due or abandoned work. Lease recovery cannot guarantee exactly-once delivery if a worker stops after provider acceptance but before recording success.
