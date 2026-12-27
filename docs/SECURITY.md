# Account security

Keep tokens out of broker messages, cache values, logs and API responses. Store verification hashes and encrypt outbox payloads with Fernet. Retain old decryption keys until outstanding jobs drain. Use URL fragments for email links. Development console mail exposes links to terminal readers, so use synthetic accounts only.

Verification expires after 24 hours with a 60-second issuance cooldown. Reset tokens expire after 30 minutes. Reset cooldown keys use an email HMAC and store a boolean for 60 seconds. This cache entry can outlive a rolled-back database transaction. Keep responses neutral for unknown addresses.

Preserve CSRF checks, throttling and password validation. Future trips default to private and publication requires explicit consent.

Set GATHER_FRONTEND_URL explicitly to the production HTTPS frontend origin. Origin configuration belongs to trusted operators. Before release replace the disabled transport with an approved service and validate TLS, sender identity and delivery behavior. Never point a production worker at a test database.

Ballot links grant one final vote each, expire with their poll after 48 hours and are revoked together on closure. Tokens are random, hashed at rest and never placed in the API path. Apply HTTPS and suppress request-body logging before deployment. The 40/minute throttle is a basic application limit. Set a cleanup window for expired polls before opening public access.

Trip ownership comes from the authenticated request. The API scopes every lookup to this owner. A guest ballot is never a trip permission. Poll conversion locks the owner-scoped shortlist, rechecks the confirmed leader and atomically revokes voting. A unique poll relation prevents duplicate trips.
