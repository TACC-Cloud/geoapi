Devops files for `geoapi-database` (the external PostGIS VM).

The database runs `taccwma/geoapi-postgis:18-3.7-alpine`, built from `./Dockerfile`:
upstream `postgis/postgis:18-3.7-alpine` (pinned by digest) plus `apk upgrade`, with
the Go-based `gosu` replaced by Alpine's `su-exec` so the image scans clean with Trivy.

## Make targets

```
make build    # build taccwma/geoapi-postgis:18-3.7-alpine
make scan     # trivy scan of the built image (expect 0 vulnerabilities)
make push     # push to Docker Hub (needs push rights to taccwma)
make start    # docker compose up -d (detached)
make logs     # follow container logs (Ctrl-C only stops the log view)
make stop     # docker compose down
```

Override the image with `make build IMAGE=... TAG=...`.

## Host layout

- Repo checked out at `/opt/geoapi`; run make from `/opt/geoapi/devops/database`.
- Credentials in `/opt/geoapi/secret.env` (`env_file: ../../secret.env`, git-ignored, `chmod 600`):
  `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`. They must match `DB_USERNAME` / `DB_PASSWORD`
  in the geoapi services' and workers' `secrets.env`. `POSTGRES_*` are only applied when the data
  directory is first initialized; changing them later requires `ALTER USER`.
- Data in `/database` on the host (mounted at `/var/lib/postgresql`; PGDATA is `/var/lib/postgresql/18/docker`).
- `postgresql.conf` is mounted read-only at `/etc/postgresql/postgresql.conf` and loaded with
  `-c config_file=...`. Because it sits outside PGDATA, first-time init works with no extra steps and
  the entrypoint never tries to chown it. `pg_hba.conf` still comes from PGDATA.

## Build and publish (from a workstation)

```
cd devops/database
make build && make scan
docker login
make push
```

## Deploy / upgrade on the database host

```
ssh <db host>; sudo -i
cd /opt/geoapi && git pull
cd devops/database
docker pull taccwma/geoapi-postgis:18-3.7-alpine
# existing data: back it up first
docker exec geoapi_postgres pg_dumpall -U <db_user> > /root/pre-upgrade-$(date +%F).sql
make stop && make start
make logs      # wait for "database system is ready to accept connections"
```

After moving an existing cluster to a newer PostGIS minor version, update the extensions in each database:

```
docker exec -it geoapi_postgres psql -U <db_user> -d <db> -c 'ALTER EXTENSION postgis UPDATE;'
```

(also `postgis_topology` / `postgis_raster` if installed).

## Verify

```
docker exec geoapi_postgres ps -o user,args | head -3                 # postgres, not root
docker exec geoapi_postgres psql -U <db_user> -d <db> -c 'SHOW config_file'           # /etc/postgresql/postgresql.conf
docker exec geoapi_postgres psql -U <db_user> -d <db> -c 'SELECT postgis_full_version()'
```
