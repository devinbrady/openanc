# Moving the production database from Fly Managed Postgres to Neon

A one-time changeover. Once it is done, [README.md](../README.md) describes the running setup.

Fly Managed Postgres costs about $38.50 a month, roughly 85% of the Fly bill. Neon's free tier
(1 GB storage, 100 compute-hours a month) covers OpenANC: production only writes Suggestions,
and Neon suspends the database after 5 idle minutes. Fly's health check uses `/healthz`, which
never touches the database, so it doesn't keep Neon awake. Deploy that change before you start.

1. **Create the Neon project** at neon.com, region **AWS US East 1 (N. Virginia)**, next to the
   `iad` machine. Match the Postgres major version to production:

   ```bash
   flyctl ssh console -a openanc -C "python manage.py shell -c \"from django.db import connection; print(connection.cursor().connection.info.server_version)\""
   ```

   From the Neon dashboard's **Connect** dialog, copy two strings: the **pooled** one (host
   contains `-pooler`) for the app, and the **direct** one for the restore.

2. **Dump production.** You need the user, password and database name from the current
   `DATABASE_URL`:

   ```bash
   flyctl ssh console -a openanc -C "printenv DATABASE_URL"
   ```

   In a second terminal, open a tunnel to the cluster and leave it running:

   ```bash
   flyctl mpg proxy d1zj5omk3k7ryqkv
   ```

   Then dump through it to a file outside the repo (it holds Suggestion submitters' emails):

   ```bash
   pg_dump -Fc --no-owner --no-acl -f ~/openanc-mpg.dump "postgresql://USER:PASSWORD@127.0.0.1:16380/DBNAME"
   ```

3. **Restore into Neon** using the direct string:

   ```bash
   pg_restore --no-owner --no-acl -d "NEON_DIRECT_URL" ~/openanc-mpg.dump
   ```

4. **Switch the app.** Setting the secret redeploys both machines; the release command's
   `migrate` should find nothing to do.

   ```bash
   flyctl secrets set -a openanc DATABASE_URL="NEON_POOLED_URL"
   ```

5. **Verify.** `status` should match local just as it did before the switch. Any Suggestion
   that arrived between the dump and the switch is only in the old cluster: compare the latest
   Suggestion id in both before going on.

   ```bash
   ops/sync_production.sh status
   ```

   After the site has sat idle for a while, the Neon dashboard should show the compute as
   Idle (suspended).

6. **Keep the old cluster a week, then destroy it.** Billing only stops at this step, and it
   can't be undone, so keep `~/openanc-mpg.dump` until you're sure:

   ```bash
   flyctl mpg destroy d1zj5omk3k7ryqkv
   ```
