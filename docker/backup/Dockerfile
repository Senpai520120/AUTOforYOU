# Backup service (task 7.4). The major version of pg_dump matches the server: the same image as db
# in docker-compose.yml (when changing the db version, change it here too, otherwise pg_dump refuses to work).
FROM postgres:18.7-alpine

RUN apk add --no-cache aws-cli curl gnupg tzdata

COPY rotate.sh backup.sh loop.sh healthcheck.sh restore-inner.sh fetch-remote.sh /usr/local/bin/
RUN chmod 755 /usr/local/bin/rotate.sh /usr/local/bin/backup.sh /usr/local/bin/loop.sh \
        /usr/local/bin/healthcheck.sh /usr/local/bin/restore-inner.sh /usr/local/bin/fetch-remote.sh

# The base image starts the Postgres server - it is not needed here.
ENTRYPOINT []
CMD ["/usr/local/bin/loop.sh"]
