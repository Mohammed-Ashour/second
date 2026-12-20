# Use Second from your phone and other devices

Second runs on one computer and can be reached from your own devices over Tailscale.

## How it works

Second runs on one computer - a laptop, desktop, home server or small VPS - and listens only on
`127.0.0.1:8765`. [Tailscale Serve](https://tailscale.com/kb/1312/serve) puts it on your private
tailnet over HTTPS, so your own devices can reach it from anywhere and nobody else can.

Second has no login, so never expose it to the public internet.

## Run Second permanently on the host

Install the service and leave Second running:

```bash
second service install
```

On Linux this is a systemd user service; on macOS it is a launchd agent. On Linux, also run this once
so the service keeps running after you log out:

```bash
loginctl enable-linger "$USER"
```

Check that it is up:

```bash
systemctl --user status second
curl -I http://127.0.0.1:8765
```

## Install Tailscale

Install Tailscale on the host and on the devices you want to use
(https://tailscale.com/download). On Linux, run:

```bash
sudo tailscale up
```

Sign in with the same account on every device.

In the Tailscale admin console, enable **MagicDNS** and **HTTPS certificates** on the DNS page
(https://login.tailscale.com/admin/dns). Serve needs both to give you an HTTPS name.

## Serve it

On the host, expose Second on port 8443:

```bash
tailscale serve --bg --https=8443 http://127.0.0.1:8765
```

This gives you `https://<machine>.<tailnet>.ts.net:8443`. The `--bg` flag keeps Serve running in the
background and makes it survive reboots.

You can use port 443 instead if nothing else is served there. Then the URL has no port.

Check the configuration with:

```bash
tailscale serve status
```

Stop it with:

```bash
tailscale serve --https=8443 off
```

On Linux you may need `sudo` for these commands, or you can run `sudo tailscale set --operator=$USER`
once to let your user manage Serve without sudo.

## On your phone

Install the Tailscale app, sign in with the same account, and open the URL. Add it to your home screen:
Second ships an apple-touch-icon, so it gets the knight icon.

## Don't use Funnel

`tailscale funnel` makes Second public on the internet. Don't use it here: Second has no login, and
anyone could reach your games and use your teacher's model budget.

## Sharing with a friend or family member (optional)

Tailscale node sharing (https://tailscale.com/kb/1084/sharing) shares just this machine with someone
else's tailnet. Remember that everyone shares one Second, with one set of games and settings.

## Other options, briefly

- **Same network only:** run `second serve --host 0.0.0.0` on a trusted home network. Anyone on that
  Wi-Fi can open it.
- **Docker:** `compose.yaml` publishes `127.0.0.1:8765`, so Serve works the same way.

## Troubleshooting

- **The URL doesn't load:** check `tailscale status` on both devices and `tailscale serve status` on the
  host, and make sure HTTPS certificates are enabled in the admin console.
- **502 from Serve:** Second isn't running. Check `systemctl --user status second` and
  `journalctl --user -u second -f`.
- **The certificate takes a moment the first time.** Wait a little and reload the page.
