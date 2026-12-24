"""Bounded public HTTP fetches, robots policy, redirects and DNS pinning."""
import http.client
import ipaddress
import socket
import ssl
import threading
import time
import urllib.robotparser
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

USER_AGENT = "TenderScoutKZ/1.0 (local product comparison)"
MAX_BYTES = 6 * 1024 * 1024


class FetchError(Exception):
    pass


def public_address(url):
    try:
        p = urlsplit(url)
        if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password:
            raise FetchError("Нужна публичная ссылка http или https")
        port = p.port or (443 if p.scheme == "https" else 80)
        if port not in (80, 443):
            raise FetchError("Допустимы только стандартные порты HTTP/HTTPS")
        host = p.hostname.encode("idna").decode("ascii")
        addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        ips = list(dict.fromkeys(a[4][0] for a in addresses))
        if not ips or any(not ipaddress.ip_address(ip).is_global for ip in ips):
            raise FetchError("Локальные и служебные адреса недоступны для парсинга")
        return host, port, ips[0]
    except (ValueError, UnicodeError, socket.gaierror) as exc:
        raise FetchError("Не удалось определить публичный адрес сайта") from exc


class Network:
    def __init__(self):
        self.robots = {}
        self.lock = threading.Lock()
        self.last_request = {}

    def _request(self, url, timeout=12, redirect_check=None, binary=False):
        for _ in range(5):
            host, port, ip = public_address(url)
            p = urlsplit(url)
            path = urlunsplit(("", "", quote(p.path or "/", safe="/%:@!$&'()*+,;=-._~"), quote(p.query, safe="%=&/:?+@,;-._~"), ""))
            connection_type = http.client.HTTPSConnection if p.scheme == "https" else http.client.HTTPConnection
            connection = connection_type(host, port, timeout=timeout)
            # Pin the validated public address, preserve hostname for TLS verification/SNI.
            connection._create_connection = lambda address, timeout=timeout, source_address=None, **kw: socket.create_connection((ip, port), timeout, source_address)
            try:
                connection.request("GET", path, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/json,application/xml,text/plain;q=0.9", "Accept-Language": "ru-RU,ru;q=0.9", "Accept-Encoding": "identity"})
                response = connection.getresponse()
                if response.status in (301, 302, 303, 307, 308):
                    location = response.getheader("Location")
                    if not location:
                        raise FetchError("Сайт вернул переадресацию без адреса")
                    url = urljoin(url, location)
                    if redirect_check:
                        redirect_check(url)
                    continue
                if response.status == 404:
                    return "", url, 404
                if response.status in (401, 403, 429, 498):
                    raise FetchError(f"Сайт ограничил автоматический доступ (HTTP {response.status})")
                if response.status >= 400:
                    raise FetchError(f"Сайт вернул HTTP {response.status}")
                raw = response.read(MAX_BYTES + 1)
                if len(raw) > MAX_BYTES:
                    raise FetchError("Страница больше допустимых 6 МБ")
                if response.getheader("Content-Encoding", "identity") not in ("identity", ""):
                    raise FetchError("Сайт вернул неподдерживаемое сжатие")
                if binary:
                    return raw, url, response.status
                charset = response.headers.get_content_charset() or "utf-8"
                try:
                    text = raw.decode(charset, errors="replace")
                except LookupError:
                    text = raw.decode("utf-8", errors="replace")
                return text, url, response.status
            except FetchError:
                raise
            except (OSError, http.client.HTTPException, ssl.SSLError) as exc:
                raise FetchError("Сайт не ответил или соединение недоступно") from exc
            finally:
                connection.close()
        raise FetchError("Слишком много переадресаций")

    def policy(self, url):
        public_address(url)
        p = urlsplit(url)
        origin = f"{p.scheme}://{p.netloc}"
        with self.lock:
            cached = self.robots.get(origin)
        if not cached or time.monotonic() - cached[0] > 3600:
            body, _, status = self._request(origin + "/robots.txt")
            rp = urllib.robotparser.RobotFileParser()
            rp.parse(body.splitlines() if status != 404 else [])
            cached = (time.monotonic(), rp)
            with self.lock:
                self.robots[origin] = cached
        rp = cached[1]
        if not rp.can_fetch(USER_AGENT, url):
            raise FetchError("Автоматическое чтение этой страницы запрещено robots.txt")
        delay = rp.crawl_delay(USER_AGENT) or rp.crawl_delay("*") or 1
        if delay > 10:
            raise FetchError("Сайт требует большой интервал запросов; используйте прайс-лист")
        return delay

    def get(self, url, *, robots=True):
        return self._get(url, robots=robots)

    def get_bytes(self, url, *, robots=True):
        return self._get(url, robots=robots, binary=True)

    def _get(self, url, *, robots=True, binary=False):
        delay = self.policy(url) if robots else 1
        p = urlsplit(url)
        origin = f"{p.scheme}://{p.netloc}"
        with self.lock:
            at = max(time.monotonic(), self.last_request.get(origin, 0) + delay)
            self.last_request[origin] = at
        if at > time.monotonic():
            time.sleep(at - time.monotonic())
        body, final, status = self._request(url, redirect_check=self.policy if robots else None, binary=binary)
        if status == 404:
            raise FetchError("Страница не найдена (HTTP 404)")
        return body, final
