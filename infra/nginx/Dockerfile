# Local/development Nginx reverse proxy for UTS OpsPilot.
#
# The official entrypoint processes /etc/nginx/templates/*.template through
# envsubst into /etc/nginx/conf.d/ before starting Nginx. It substitutes only
# environment variables that are set, so Nginx variables such as $host and
# $remote_addr are preserved.
FROM nginx:1.27-alpine

# OIDC-start abuse limit defaults. The official entrypoint substitutes only
# environment variables that are defined, so a default must exist in the image.
# Override at run time with `-e OIDC_START_RATE=... -e OIDC_START_BURST=...`.
# 2r/m is 20 started logins per source per 10 minutes; burst 20 preserves
# normal retries. Tune from measured load, not by removing the limit.
ENV OIDC_START_RATE=2r/m \
    OIDC_START_BURST=20

# Remove the stock default server so only the reviewed OpsPilot server blocks
# listen on 80/443.
RUN rm -f /etc/nginx/conf.d/default.conf

COPY nginx.conf /etc/nginx/nginx.conf
COPY templates/ /etc/nginx/templates/
