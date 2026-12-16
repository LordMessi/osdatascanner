#!/bin/sh
# Runs once, when the database volume is created: loads the demo data.
set -e
for db in osds_admin osds_report; do
  createdb -U "$POSTGRES_USER" "$db"
done
pg_restore -U "$POSTGRES_USER" -d osds_admin --no-owner --role="$POSTGRES_USER" /dumps/admin.dump
pg_restore -U "$POSTGRES_USER" -d osds_report --no-owner --role="$POSTGRES_USER" /dumps/report.dump
