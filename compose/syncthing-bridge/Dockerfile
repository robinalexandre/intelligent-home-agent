# The config sync's bridge (compose/syncthing.yml, profile "bridge"): keeps the Syncthing
# folder and the git repository in step for the computers that can only use git.
FROM alpine:3.22
RUN apk add --no-cache bash git git-crypt jq coreutils findutils grep sed gawk diffutils util-linux \
  && adduser -D -u 10001 bridge
COPY --chmod=755 bridge.sh /usr/local/bin/bridge.sh
USER bridge
ENV HOME=/home/bridge
ENTRYPOINT ["/usr/local/bin/bridge.sh"]
