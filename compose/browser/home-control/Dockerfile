# The control server beside browser-home (compose/browser-home.yml): the Tailscale CLI and
# Python's standard library, nothing else. It runs as root only to reach Tailscale's socket
# and write the chosen exit node in its state folder; it has no capability, and listens on
# the internal network, for the agent's address alone.
FROM tailscale/tailscale:stable@sha256:72c1e19e0aedca96b8533bbb0b4368564410ff20b17e53b804eb6c1f04a31be4
RUN apk add --no-cache python3
COPY control.py /usr/local/bin/control.py
ENTRYPOINT ["python3", "/usr/local/bin/control.py"]
