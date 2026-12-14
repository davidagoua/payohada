# Sauvegardes PayOHADA : base PostgreSQL (pg_dump) et fichiers des cabinets
# (bucket S3 externe), chiffrées par rclone (crypt) et envoyées vers un stockage
# S3 externe. Voir docs/exploitation/sauvegardes.md.
#
# Image postgres:17 : pg_dump et pg_restore ont la version du serveur.
FROM postgres:17-alpine

RUN apk add --no-cache rclone curl tzdata

COPY commun.sh sauvegarder.sh restaurer.sh planifier.sh sante.sh /usr/local/bin/
RUN chmod +x /usr/local/bin/*.sh

USER postgres
WORKDIR /tmp
HEALTHCHECK --interval=5m --timeout=10s --start-period=1m CMD ["sante.sh"]
ENTRYPOINT ["planifier.sh"]
