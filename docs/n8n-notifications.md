# n8n notification delivery

Import [the inactive example](examples/n8n-notification-events.json) into a
reviewed self-hosted n8n version supporting HTTP Request node 4.4 (n8n 2.5+) and
Schedule Trigger 1.2. Configure both placeholder HTTPS origins and an n8n Header
Auth credential `Authorization: Bearer <secret>`. Create a revocable Vorrat token
with only `notifications:read` and `notifications:ack`, an explicit name and expiry.
The secret is displayed once; keep it in n8n credentials, never workflow JSON.
Do not use a browser cookie, administrator password or general inventory scope.

The daily trigger is 06:00 Europe/Berlin; Vorrat's inventory-day calculation is
UTC. n8n controls downstream channels. The app contains no scheduler, webhook
registration, outbound notification service or paid push dependency.

`GET /api/notification-events?limit=100` returns pending active episodes with stable
`event_id`, increasing `sequence`, `kind`, creation timestamp and minimal shared
inventory `snapshot`. Quantity/date/location are included where relevant; identity,
private preferences, passwords and media are excluded. Follow `next_cursor` with
`after=<cursor>` to drain larger pages. Start each scheduled run without a saved
cursor: an earlier failed unacknowledged event must remain eligible for retry.
The supplied bounded example handles at most 100 per run; backlog drains in later
runs after successful acknowledgements. Extend it with bounded pagination if
required by household size; never silently treat a truncated page as full delivery.

Send each event to a separately configured receiver using `event_id` as its
`Idempotency-Key`. That receiver needs durable deduplication. Only after successful
delivery call `POST /api/notification-events/{event_id}/ack` with the Vorrat token.
Acknowledgement is idempotent and consumer-specific. Failure before delivery or
acknowledgement leaves the event pending; failure after delivery can redeliver the
same UUID. Exactly-once external delivery cannot be guaranteed. A resolved
condition is no longer pending even if it was never acknowledged.

The example retries HTTP errors three times, five seconds apart, stops on failure,
disables redirects and supplies the Vorrat credential only to feed/ack nodes.
Configure downstream authentication independently. Never attach the Vorrat token
to the downstream receiver. Validate TLS; do not enable ignore-SSL or response
logging that captures credentials. Test expiry/revocation and alert on 401/403/503.
Deleting/recreating a token creates a new consumer and may replay active episodes.
Keep downstream deduplication by UUID across credential rotation.

For a daily current expiry/low-stock summary, use the same read scope:

```http
GET /api/notification-summary HTTP/1.1
Host: vorrat.example.invalid
Authorization: Bearer <n8n-managed-secret>
```

Example synthetic response:

```json
{"date":"2028-02-20","timezone":"UTC","truncated":false,"items":[
  {"kind":"expiring","product_name":"Synthetic milk","quantity":2,"unit":"l","date":"2028-02-22","date_kind":"best_before","location":"Pantry","threshold_days":3},
  {"kind":"low_stock","product_name":"Synthetic rice","quantity":1,"unit":"kg","date":null,"location":null,"threshold":2}
]}
```

The summary deliberately has no delivery acknowledgement; n8n can send it daily
with a downstream key such as `household-summary:2028-02-20`. Respect `truncated`.
Do not translate use-by into best-before. Browser personal category switches do
not affect token delivery; household enablement does. Neither scheduled endpoint
renews browser sessions. Token scopes grant no inventory write, media, identity,
backup or private preference access.

The JSON is statically regression-tested; import and actual downstream delivery on
the owner's n8n installation remain manual acceptance, not claimed as passed.
See [HTTP Request documentation](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.httprequest/)
and [Schedule Trigger documentation](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.scheduletrigger/).
