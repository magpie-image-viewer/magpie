"""LAN address helpers of the rater server.

The rater is served to a phone on the Wi-Fi network, so it binds to the laptop's Wi-Fi address and never to 0.0.0.0 (that
would also expose it on every other interface). wifi_address() finds the address; check_host() refuses a wildcard address;
ufw_command() returns the firewall rule the user has to run once (the kit never runs sudo).
"""

import ipaddress
import os
import re
import socket
import subprocess


def interfaces():
    """[(interface name, IPv4 address, prefix length)] of the up interfaces with an IPv4 address (Linux: `ip -4 -o addr`;
    elsewhere: the addresses of the host name with prefix 24)"""
    out = []
    try:
        txt = subprocess.run(['ip', '-4', '-o', 'addr', 'show'], capture_output=True, text=True, timeout=5).stdout
        for ln in txt.splitlines():
            m = re.match(r'\d+:\s+(\S+)\s+inet\s+(\d+\.\d+\.\d+\.\d+)/(\d+)', ln)
            if m:
                out.append((m.group(1), m.group(2), int(m.group(3))))
    except (OSError, subprocess.SubprocessError):
        pass
    if not out:
        try:
            for a in socket.gethostbyname_ex(socket.gethostname())[2]:
                out.append(('host', a, 24))
        except OSError:
            pass
    return out


def is_wifi(name):
    """True when the interface is wireless (/sys/class/net/<name>/wireless exists, or the name starts with wl or wlan)"""
    return os.path.isdir('/sys/class/net/%s/wireless' % name) or name.startswith(('wl', 'wlan'))


def default_route_address():
    """the address the machine uses to reach an outside host (a UDP connect sends no packet); None when there is none"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('192.0.2.1', 9))
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def wifi_address():
    """the laptop's Wi-Fi IPv4 address: the first wireless interface that has one, else the default-route address, else
    None. Loopback is never returned."""
    for name, addr, _ in interfaces():
        if is_wifi(name) and not addr.startswith('127.'):
            return addr
    a = default_route_address()
    return a if a and not a.startswith('127.') else None


def check_host(host):
    """host unchanged when it is a usable bind address; SystemExit for an empty or wildcard address (0.0.0.0, ::, *)"""
    h = (host or '').strip()
    bad = h in ('', '*', '0', '::', '0.0.0.0')
    if not bad:
        try:
            bad = ipaddress.ip_address(h).is_unspecified
        except ValueError:
            pass  # a host name: the OS resolves it at bind time
    if bad:
        raise SystemExit(
            'refusing to bind %r: give the Wi-Fi address (python -m raterkit serve <dir> --host auto)' % host
        )
    return h


def resolve_host(host):
    """'auto' (or empty) becomes wifi_address(); anything else goes through check_host(). SystemExit when no address"""
    if host in (None, '', 'auto'):
        a = wifi_address()
        if not a:
            raise SystemExit('no Wi-Fi address found: give --host <address>')
        return a
    return check_host(host)


def ufw_command(host, port):
    """(allow command, remove command) of the ufw rule for the host's /24 (or its real prefix), or None for loopback"""
    if host.startswith('127.') or host == 'localhost':
        return None
    prefix = 24
    for _, addr, p in interfaces():
        if addr == host:
            prefix = p
    try:
        net = ipaddress.ip_interface('%s/%d' % (host, prefix)).network
    except ValueError:
        return None
    base = 'from %s to any port %d proto tcp' % (net, port)
    return 'sudo ufw allow ' + base, 'sudo ufw delete allow ' + base
