"""The area box: "Dayton, OH", an address or "lat, lon" -> a box on the map,
by a Nominatim server (places.geocoder_url). Its usage policy asks for one
request a second at most, a User-Agent and caching, so all three are here."""
from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict

from app.places.base import Area , ProviderError , box_around , query , request_json

# Half the side of the box around a point: 10 km across.
NEAR_HALF_M = 5000
# A place this small (a building, a corner) is treated as a point.
POINT_DEGREES = 0.004
MIN_INTERVAL = 1.05
CACHE_SECONDS = 24 * 3600
CACHE_SIZE = 500

_COORDS = re.compile( r"^\s*(-?\d{1,2}(?:\.\d+)?)\s*[, ]\s*(-?\d{1,3}(?:\.\d+)?)\s*$" )

_lock = threading.Lock()
_last_call = 0.0
_cache: OrderedDict[ tuple[ str , str ] , tuple[ float , Area | None ] ] = OrderedDict()


def near( lat: float , lon: float ) -> Area:
    return box_around( lat , lon , NEAR_HALF_M , f"{lat:.5f}, {lon:.5f}" )


def find( base_url: str , text: str , timeout: float ) -> Area | None:
    """None when nothing has that name."""
    global _last_call
    typed = _COORDS.match( text )
    if typed and abs( float( typed.group( 1 ) ) ) <= 90 and abs( float( typed.group( 2 ) ) ) <= 180:
        return near( float( typed.group( 1 ) ) , float( typed.group( 2 ) ) )
    marker = ( base_url , " ".join( text.lower().split() ) )
    with _lock:
        hit = _cache.get( marker )
        if hit and time.time() - hit[ 0 ] < CACHE_SECONDS:
            return hit[ 1 ]
        wait = _last_call + MIN_INTERVAL - time.monotonic()
        if wait > 0:
            time.sleep( wait )
        _last_call = time.monotonic()
        rows = request_json( f"{base_url.rstrip( '/' )}/search?{query( { 'q': text , 'format': 'jsonv2' , 'limit': 1 } )}" , timeout=timeout )
        area = _area( rows[ 0 ] ) if rows else None
        _cache[ marker ] = ( time.time() , area )
        while len( _cache ) > CACHE_SIZE:
            _cache.popitem( last=False )
        return area


def _area( row: dict ) -> Area:
    try:
        south , north , west , east = ( float( value ) for value in row[ "boundingbox" ] )
        lat , lon , name = float( row[ "lat" ] ) , float( row[ "lon" ] ) , str( row.get( "display_name" , "" ) )
    except ( KeyError , TypeError , ValueError ):
        raise ProviderError( "sent an answer that could not be read" ) from None
    if north - south < POINT_DEGREES and east - west < POINT_DEGREES:
        return box_around( lat , lon , NEAR_HALF_M , name )
    return Area( south , west , north , east , name )
