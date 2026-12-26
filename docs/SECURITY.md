# Account security

Keep tokens out of broker messages, cache values, logs and API responses. Store verification hashes and encrypt outbox payloads with Fernet. Retain old decryption keys until outstanding jobs drain. Use URL fragments for email links. Development console mail exposes links to terminal readers, so use synthetic accounts only.

Verification expires after 24 hours with a 60-second issuance cooldown. Reset tokens expire after 30 minutes. Reset cooldown keys use an email HMAC and store a boolean for 60 seconds. This cache entry can outlive a rolled-back database transaction. Keep responses neutral for unknown addresses.

Preserve CSRF checks, throttling and password validation. Future trips default to private and publication requires explicit consent.

Set GATHER_FRONTEND_URL explicitly to the production HTTPS frontend origin. Origin configuration belongs to trusted operators. Before release replace the disabled transport with an approved service and validate TLS, sender identity and delivery behavior. Never point a production worker at a test database.
