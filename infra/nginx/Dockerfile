# Local/development Nginx reverse proxy for UTS OpsPilot.
#
# The official entrypoint processes /etc/nginx/templates/*.template through
# envsubst into /etc/nginx/conf.d/ before starting Nginx. It substitutes only
# environment variables that are set, so Nginx variables such as $host and
# $remote_addr are preserved.
FROM nginx:1.27-alpine

# Remove the stock default server so only the reviewed OpsPilot server blocks
# listen on 80/443.
RUN rm -f /etc/nginx/conf.d/default.conf

COPY nginx.conf /etc/nginx/nginx.conf
COPY templates/ /etc/nginx/templates/
