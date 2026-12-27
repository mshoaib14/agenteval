# Runbook

## Is it healthy?

```bash
docker compose ps
```

```bash
curl http://localhost:3000/api/v1/health/ready
```

`{"status":"ok","database":"ok","redis":"ok"}` means the API can work. The worker reports its own health to Docker.

## Runs stay queued

1. Is the worker running? `docker compose ps worker`, then `docker compose logs --tail 100 worker`.
2. Is it busy? Each worker handles `AGENTEVAL_WORKER_MAX_JOBS` runs at once. Add workers:

   ```bash
   docker compose up --detach --scale worker=3
   ```

3. Runs lost by Redis are queued again within two minutes. Nothing needs to be done by hand.

## A run failed or stopped

The run page shows the reason. To follow it in the logs:

```bash
docker compose logs worker | grep RUN_ID
```

| Message | Do |
| --- | --- |
| The target rejected the credentials | Renew the key under Integrations and test the connection |
| The worker stopped 3 times | Look for memory limits or restarts in the worker's logs. Lower the profile's cases at once |
| Destination blocked | The address is private or not on the allowlist. See [providers.md](providers.md#your-http-endpoint) |

## Someone reports an error with a request id

```bash
docker compose logs api | grep REQUEST_ID
```

## Webhooks do not arrive

Open the webhook under Integrations. It lists each attempt with the status and error. **Send a test** queues a sample event.

## Back up and restore

```bash
docker compose exec -T postgres pg_dump -U agenteval -Fc agenteval > agenteval.dump
```

Restoring replaces everything in the database:

```bash
docker compose stop api worker && docker compose exec -T postgres pg_restore -U agenteval -d agenteval --clean --if-exists < agenteval.dump && docker compose start api worker
```

Keep `AGENTEVAL_ENCRYPTION_KEYS` with the backup, but not in the same place. Redis needs no backup.

## Change keys

**Encryption key.** Put the new key first and keep the old one: `new,old`. New credentials use the new key, and old ones
stay readable. The old key can go only after every stored credential has been entered again.

**Signing key.** Change `AGENTEVAL_SECRET_KEY` and restart. Access tokens stop working and browsers renew them with their
refresh cookie. To sign everybody out as well:

```bash
docker compose exec postgres psql -U agenteval -c "UPDATE refresh_sessions SET revoked_at = now() WHERE revoked_at IS NULL"
```

## A credential leaked

1. Revoke it where it was issued.
2. In AgentEval, enter the new one. For an API key, revoke it under Developer > API keys.
3. Check the audit log for changes you do not recognise.

## Roll back a release

Restore the backup taken before the upgrade, check out the previous version, and start it. Older code is not guaranteed to
work with a newer database.
