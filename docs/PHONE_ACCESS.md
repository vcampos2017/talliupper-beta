# Open TalliUpper from your phone, with the padlock (Tailscale HTTPS)

TalliUpper runs on your computer. To use it from your phone, both away from
home and at home, the simplest safe way is [Tailscale](https://tailscale.com),
a free private network between your own devices. With Tailscale's HTTPS
feature turned on, your phone's browser shows the **padlock** instead of
"Not secure", and nothing is opened to the internet: only devices signed in to
your own Tailscale account can reach TalliUpper.

This works for both kinds of copy:

| Copy | Port on the computer |
| --- | --- |
| Installed with the setup file | 8520 |
| Git copy (`start_receipt_lens.bat`) | 8501 |

The installed copy listens on its own computer only. That is fine here:
Tailscale hands phone requests to it on the computer itself, so no firewall
change is needed.

## Before you start

- Install Tailscale on the computer that runs TalliUpper and on your phone,
  and sign in to the **same** Tailscale account on both
  (<https://tailscale.com/download>).
- Pick a computer name you don't mind being public. HTTPS certificates are
  listed in public certificate logs, so the address
  `<computer-name>.<your-tailnet>.ts.net` can be seen by anyone. Nothing else
  about you or your receipts is. To rename the computer, open the Tailscale
  admin console, **Machines**, the **...** menu next to it, **Edit machine
  name**.

## 1. Turn on HTTPS in Tailscale (once per account)

1. Open the Tailscale admin console DNS page: <https://login.tailscale.com/admin/dns>.
2. Under **MagicDNS**, make sure it is enabled. If you see **Enable MagicDNS**,
   click it.
3. Under **HTTPS Certificates**, click **Enable HTTPS**, then confirm.

## 2. Share TalliUpper over HTTPS (once per computer)

Make sure TalliUpper is running, then open PowerShell on that computer and run
the line for your copy.

Installed copy:

```powershell
tailscale serve --bg 8520
```

Git copy:

```powershell
tailscale serve --bg 8501
```

It prints an address such as `https://my-pc.tail1234.ts.net/`. You can see it
again at any time with:

```powershell
tailscale serve status
```

If it says HTTPS is not enabled for your tailnet, do step 1 first, then run the
line again.

## 3. Open it on your phone

1. Make sure Tailscale is switched on on the phone.
2. In Safari (or any browser), open the `https://...ts.net` address from step 2.
   The very first visit can take up to a minute while the certificate is made.
3. You should see the padlock. To get back quickly, tap **Share**, then
   **Add to Home Screen**.

## Restarts

Nothing extra is needed. Tailscale remembers the `--bg` setting and serves
TalliUpper again after the computer restarts, as soon as both Tailscale and
TalliUpper are running. If TalliUpper is stopped, the address shows an error
until you start it again.

## Turn it off

```powershell
tailscale serve reset
```

## Trouble?

- **Page doesn't load on the phone:** check Tailscale is on on both devices
  (on iPhone, if it shows "MagicSock function not running", switch Tailscale
  off and on again), and that TalliUpper is running on the computer.
- **"502 Bad Gateway" or similar:** TalliUpper isn't running, or the port in
  step 2 doesn't match your copy. Run `tailscale serve reset`, then the right
  line again.
- **The old `http://100.x.x.x:port` address still shows "Not secure":** that
  is expected. Use the `https://...ts.net` address instead.
