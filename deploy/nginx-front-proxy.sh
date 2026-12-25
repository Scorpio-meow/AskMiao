#!/bin/sh
set -eu
if [ -n "$FRONT_PROXY_IP" ]; then
  cat > /etc/nginx/conf.d/00-front-proxy.conf <<CONF
set_real_ip_from $FRONT_PROXY_IP;
real_ip_header X-Forwarded-For;
real_ip_recursive on;
geo \$realip_remote_addr \$from_front_proxy {
    default 0;
    $FRONT_PROXY_IP 1;
}
map \$from_front_proxy \$forwarded_proto {
    default \$scheme;
    1 \$http_x_forwarded_proto;
}
CONF
else
  cat > /etc/nginx/conf.d/00-front-proxy.conf <<CONF
map \$scheme \$forwarded_proto {
    default \$scheme;
}
CONF
fi