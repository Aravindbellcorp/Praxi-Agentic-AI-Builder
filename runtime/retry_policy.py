"""Trusted bounded retry classification; provider/model text cannot grant replay."""
import math
import os
import random

TRANSIENT = {
    'RETRYABLE_INVOCATION_FAILED': 'temporary_provider',
    'MODEL_PROVIDER_RATE_LIMIT': 'rate_limit', 'PROVIDER_RATE_LIMIT': 'rate_limit',
    'MODEL_PROVIDER_CONNECTION': 'connection', 'PROVIDER_CONNECTION': 'connection',
    'MODEL_PROVIDER_UNAVAILABLE': 'temporary_provider', 'PROVIDER_UNAVAILABLE': 'temporary_provider',
    'MODEL_PROVIDER_TIMEOUT': 'timeout', 'MODEL_TIMEOUT': 'timeout', 'TOOL_TIMEOUT': 'timeout',
    'SEARCH_UNAVAILABLE': 'temporary_provider', 'SEARCH_BUSY': 'rate_limit',
    'PROVIDER_CAPACITY_EXHAUSTED': 'capacity',
    'SUBWAY_QUERY_TIMEOUT': 'timeout', 'DATABASE_BUSY': 'storage_contention',
}


def eligible(code, *, external_write=False, retry_safe=False):
    return not external_write and retry_safe and code in TRANSIENT


def delay(attempt, *, retry_after=None, random_value=None):
    base=float(os.getenv('BUILDER_RETRY_BASE_SECONDS','1'))
    cap=float(os.getenv('BUILDER_RETRY_MAX_SECONDS','60'))
    if not all(math.isfinite(v) for v in (base,cap)) or not .01<=base<=cap<=3600:
        raise ValueError('Retry backoff requires .01 <= base <= maximum <= 3600 seconds.')
    bound=min(cap,base*2**min(max(0,attempt-1),20))
    sample=random.random() if random_value is None else random_value
    value=bound*(.5+.5*max(0,min(1,sample)))
    if isinstance(retry_after,(int,float)) and not isinstance(retry_after,bool) and math.isfinite(retry_after):
        if retry_after>cap:
            from .service import RuntimeFailure
            raise RuntimeFailure('RETRY_GUIDANCE_EXCEEDS_LIMIT','Provider retry guidance exceeds the configured bounded retry window.')
        value=max(value,max(0,retry_after))
    return min(cap,value)
