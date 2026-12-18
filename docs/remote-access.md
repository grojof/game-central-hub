---
type: how-to
title: "Reach the panel from outside your network"
description: "How to use the panel from outside the local network safely: a VPN (Tailscale), Cloudflare Tunnel, or Caddy as an HTTPS proxy on the same machine with a second password; what each one protects and what it does not."
tags: [security, remote-access, https, caddy, tailscale, vpn, ddns]
audience: operator
related: [configuration.md, deploy.md, ../SECURITY.md]
---

# Reach the panel from outside your network

The panel is a web page on port 9090 that serves plain HTTP and controls the server as
`LocalSystem`. **Never forward port 9090 on your router**: your password would cross the internet
unencrypted, and it would be the only thing between anyone on the internet and your server.

There are three safe ways, best first.

## 1. A VPN: Tailscale (recommended)

Nothing is opened on the router, and nobody on the internet even sees the panel.

1. Create a free account at [tailscale.com](https://tailscale.com) and install Tailscale on the
   server (it works on Windows Server and Server Core) and on your PC or phone, with the same account.
2. Open `http://<server's Tailscale name>:9090` from your device, as you do at home.

Only devices signed in to your Tailscale account can reach it, and the traffic is encrypted.

## 2. Cloudflare Tunnel

The server opens an outgoing tunnel to Cloudflare, so again nothing is opened on the router.
Cloudflare serves the panel over HTTPS at a name in your Cloudflare domain, and **Cloudflare Access**
can ask for a code sent to your email before anyone reaches the panel's login. It needs a domain
managed by Cloudflare; follow Cloudflare's own guide for "Cloudflare Tunnel" and "Access".

## 3. Caddy: HTTPS on your own name

Caddy is a small web server that runs on the same machine in front of the panel: it gets a free
certificate (Let's Encrypt), serves HTTPS to the internet, and passes each request to the panel on
`127.0.0.1:9090`. The panel recognises it: behind it, cookies are sent only over HTTPS, the browser
is told to use HTTPS only, and the login lock sees the real address of whoever tries to log in.

### What you need

- **A name that follows your public IP.** Either your router's own dynamic DNS (for example a TP-Link
  router's `something.tplinkdns.com`, which the router keeps up to date by itself), or
  [DuckDNS](https://www.duckdns.org) (see [configuration.md](configuration.md#public-address-and-detect)
  for the name in the panel).
- **On the router:** forward **TCP 443** and **TCP 80** to the server. Caddy needs 80 to get and
  renew the certificate. Make sure the router's own remote management does not use them.
- **A public IP of your own.** If your provider uses CGNAT (one public IP shared by several
  customers), nothing from outside reaches you, with or without Caddy: use Tailscale or Cloudflare
  Tunnel.

### Steps

1. **Make the panel listen only on this machine**, so port 9090 cannot be reached from the network.
   In `C:\gamehub\data\config.yaml` (see [configuration.md](configuration.md)):

   ```yaml
   app:
     host: "127.0.0.1"
   ```

   Restart the service `gamehub_service`. From now on, on the local network too, you use the panel
   through Caddy (`https://your-name/`), or `http://127.0.0.1:9090` on the server itself.
2. **Download Caddy** for Windows (amd64) from [caddyserver.com](https://caddyserver.com/download)
   and put `caddy.exe` in `C:\caddy`. Caddy is not part of Game Central Hub: keep it up to date
   yourself.
3. **Create the second password's hash.** In PowerShell on the server:

   ```powershell
   C:\caddy\caddy.exe hash-password
   ```

   Type the password (it is not shown) and copy the line it prints. This password is asked by your
   browser before the panel's own login page, so someone who does not know it never reaches the
   panel. Use a different one from the panel's.
4. **Create `C:\caddy\Caddyfile`** with your name, a user name of your choice and the hash:

   ```
   your-name.tplinkdns.com {
       basic_auth {
           admin PASTE-THE-HASH-HERE
       }
       reverse_proxy 127.0.0.1:9090
   }
   ```

   Write `127.0.0.1`, not `localhost`: the panel trusts forwarded addresses only from `127.0.0.1`.
5. **Install Caddy as a Windows service** (as Administrator):

   ```powershell
   sc.exe create caddy start= auto binPath= "C:\caddy\caddy.exe run --config C:\caddy\Caddyfile"
   sc.exe start caddy
   ```

   After changing the Caddyfile, run `C:\caddy\caddy.exe reload --config C:\caddy\Caddyfile`.
6. **Allow Caddy in Windows Firewall** for TCP 80 and 443:

   ```powershell
   New-NetFirewallRule -DisplayName "Caddy (HTTPS for Game Central Hub)" -Direction Inbound -Program "C:\caddy\caddy.exe" -Protocol TCP -LocalPort 80,443 -Action Allow
   ```
7. **Check it** from a phone on mobile data (not your Wi-Fi): `https://your-name/` asks for the
   second password, then shows the panel's login. The live console and the server pages update as
   at home.

### Going back

Stop and delete the service (`sc.exe stop caddy`, `sc.exe delete caddy`), remove the firewall rule
and the router's forwards, and set `app.host` back to `"0.0.0.0"`. Browsers that used the HTTPS name
remember for a year to use HTTPS only for it; if you reuse the name without HTTPS, clear it in the
browser's site settings.

## What this protects, and what it does not

- **Protected:** your passwords and session travel encrypted; strangers meet the second password
  before the panel; a stolen session cookie is never sent over plain HTTP; other sites cannot embed
  the panel to trick a click; repeated wrong passwords lock the attacker's address, not Caddy's.
- **Not protected:** the panel and the games still run as `LocalSystem`. Whoever gets past both
  passwords controls the server, so keep them strong and different. Running the games under a
  limited account is a planned change. The game ports you forward for players are exposed in any
  case, as before.
