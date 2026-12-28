"""Requests to other computers: where a redirect may lead."""
import http.client, ipaddress, socket, urllib.parse, urllib.request

from . import i18n

PORTS = {"http": 80, "https": 443}


def origin(url):
    """(protocol, computer, port) of an address."""
    u = urllib.parse.urlsplit(url)
    return u.scheme, u.hostname, u.port or PORTS.get(u.scheme)


class SameAddress(urllib.request.HTTPRedirectHandler):
    """urllib sends the token or key along to wherever a redirect points. So only within one address:
    the same protocol, computer and port."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if req.get_method() != "GET" or "@" in urllib.parse.urlsplit(newurl).netloc or origin(newurl) != origin(req.full_url):
            raise RuntimeError(i18n.t("the server redirects to another address; enter the final address in Settings"))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def refuse():
    raise RuntimeError(i18n.t("the address redirects to a place that is not followed; enter the final address in Settings"))


def internet(address):
    """Refuses an IP address of this computer or the home network."""
    ip = ipaddress.ip_address(address.partition("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    if not ip.is_global or ip.is_multicast:
        refuse()


class Elsewhere(urllib.request.HTTPRedirectHandler):
    """For TV guides and logos. They carry no token and public ones often redirect. The address the user gave is
    trusted; any other one only when it is on the internet, so a redirect cannot reach what only the server can."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old, new = origin(req.full_url), origin(newurl)
        if new[0] not in PORTS or (old[0] == "https" and new[0] != "https"):
            refuse()
        request = super().redirect_request(req, fp, code, msg, headers, newurl)
        if request is not None:
            request.given = getattr(req, "given", old)
            request.must_be_public = new != request.given
        return request


def checked(connection):
    """The same connection, which looks at where it really got to before anything is sent: a name can answer
    with another address the second time."""
    class Checked(connection):
        def connect(self):
            super().connect()
            try:
                internet(self.sock.getpeername()[0])
            except RuntimeError:
                self.close()
                raise

    return Checked


def connection(req, plain):
    if not getattr(req, "must_be_public", False):
        return plain
    if req.host != urllib.parse.urlsplit(req.full_url).netloc:  # through a proxy: the name has to do
        for *_, address in socket.getaddrinfo(urllib.parse.urlsplit(req.full_url).hostname, None):
            internet(address[0])
        return plain
    return checked(plain)


class HTTP(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(connection(req, http.client.HTTPConnection), req)


class HTTPS(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(connection(req, http.client.HTTPSConnection), req)


SERVERS = urllib.request.build_opener(SameAddress)  # requests with a token or key
PUBLIC = urllib.request.build_opener(Elsewhere, HTTP, HTTPS)  # TV guides and logos
