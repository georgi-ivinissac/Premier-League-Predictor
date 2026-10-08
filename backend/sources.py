"""Conservative source retrieval with immutable raw files and verified cache reads."""

import hashlib
import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def timestamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


@dataclass
class SourceResult:
    data: bytes
    metadata: dict


class SourceStore:
    def __init__(self, config, offline=None, opener=urlopen, sleep=time.sleep, clock=time.time):
        self.config = config
        self.offline = config.offline if offline is None else offline
        self.opener = opener
        self.sleep = sleep
        self.clock = clock
        self.last_request = {}

    def _manifest_path(self, provider, source):
        key = hashlib.sha256(source.encode("utf-8")).hexdigest()
        return self.config.cache.directory / provider.id / (key + ".json")

    def _cached(self, provider, source):
        path = self._manifest_path(provider, source)
        if not path.exists():
            return None
        try:
            metadata = json.loads(path.read_text(encoding="utf-8"))
            if metadata['source'] != source or metadata['provider'] != provider.id:
                return None
            stale = self.clock() - metadata['retrieved_at_seconds'] >= min(
                self.config.cache.ttl_seconds, provider.refresh_seconds['results'])
            if metadata['status'] == 'ok':
                digest = metadata['sha256']
                if len(digest) != 64 or any(char not in '0123456789abcdef' for char in digest):
                    return None
                raw_path = self.config.raw_directory / provider.id / (digest + '.raw')
                data = raw_path.read_bytes()
                if hashlib.sha256(data).hexdigest() != digest:
                    return None
                metadata['raw_path'] = str(raw_path)
            elif metadata['status'] == 'missing_source':
                data = b''
            else:
                return None
            metadata.update(from_cache=True, stale=stale)
            return SourceResult(data, metadata)
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _result(self, provider, source, status, data=b'', **extra):
        now = self.clock()
        metadata = {'provider': provider.id, 'source': source, 'status': status,
                    'retrieved_at': timestamp(now), 'retrieved_at_seconds': now,
                    'terms_reference': provider.terms_reference,
                    'access_policy': provider.access_policy, 'from_cache': False,
                    'stale': False, **extra}
        if status == 'ok':
            digest = hashlib.sha256(data).hexdigest()
            path = self.config.raw_directory / provider.id / (digest + '.raw')
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                temporary = path.with_suffix('.tmp')
                temporary.write_bytes(data)
                temporary.replace(path)
            metadata.update(sha256=digest, raw_path=str(path), byte_count=len(data))
        if provider.kind != 'local_text' and status in ('ok', 'missing_source'):
            write_json(self._manifest_path(provider, source), metadata)
        log = self.config.raw_directory / provider.id / 'retrievals.jsonl'
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(metadata, ensure_ascii=False) + '\n')
        return SourceResult(data, metadata)

    def retrieve(self, provider, source):
        # Restriction applies to cached data too: do not enable training imports by
        # merely placing restricted files in a cache or using offline mode.
        if provider.access_policy not in ('public_domain', 'licensed'):
            return self._result(provider, source, 'blocked_terms')
        if provider.kind == 'local_text':
            try:
                return self._result(provider, source, 'ok', Path(source).read_bytes())
            except FileNotFoundError:
                return self._result(provider, source, 'missing_source')
            except OSError:
                return self._result(provider, source, 'local_read_error')
        cached = self._cached(provider, source)
        if self.offline:
            return cached or self._result(provider, source, 'offline_missing')
        if self.config.cache.enabled and cached and not cached.metadata['stale']:
            return cached
        if provider.credential_env:
            # Current adapters are public endpoints. Do not silently ignore keys
            # or guess an authentication scheme for a future paid provider.
            return self._result(provider, source, 'unsupported_authentication')
        host = urlsplit(source).netloc
        for attempt in range(1, provider.max_attempts + 1):
            delay = max(0, provider.min_request_interval_seconds
                        - (self.clock() - self.last_request.get(host, float('-inf'))))
            if delay:
                self.sleep(delay)
            self.last_request[host] = self.clock()
            request = Request(source, headers={'User-Agent': 'FootballPredictor/0.1 (historical results import)'})
            try:
                with self.opener(request, timeout=provider.timeout_seconds) as response:
                    data = response.read()
                    return self._result(provider, source, 'ok', data,
                                        attempts=attempt, http_status=response.status)
            except HTTPError as exc:
                exc.close()
                if exc.code == 404:
                    return self._result(provider, source, 'missing_source', attempts=attempt, http_status=404)
                retryable = exc.code in (429, 500, 502, 503, 504)
                wait = min(2 ** (attempt - 1), 30)
                retry_after = exc.headers.get('Retry-After') if exc.headers else None
                if retry_after:
                    try:
                        wait = max(wait, float(retry_after))
                    except ValueError:
                        try:
                            wait = max(wait, parsedate_to_datetime(retry_after).timestamp() - self.clock())
                        except (TypeError, ValueError, OverflowError):
                            pass
                if not retryable or attempt == provider.max_attempts:
                    return self._result(provider, source, 'http_error', attempts=attempt, http_status=exc.code)
                if wait > 60:
                    return self._result(provider, source, 'deferred_rate_limit', attempts=attempt,
                                        http_status=exc.code, retry_at=timestamp(self.clock() + wait))
                self.sleep(wait)
            except (URLError, TimeoutError, OSError):
                if attempt == provider.max_attempts:
                    return self._result(provider, source, 'network_error', attempts=attempt)
                self.sleep(min(2 ** (attempt - 1), 30))
