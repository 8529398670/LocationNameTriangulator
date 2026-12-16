"""What every search provider shares: the shapes they answer with, and HTTP.

A provider is search( text , area , ask ) -> Found. ask carries its key and
the settings it needs. It raises ProviderError with a message fit for the
screen; a key never appears in one."""
from __future__ import annotations

import json
import math
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass , field
from pathlib import Path
from typing import Any

USER_AGENT = "LocationNameTriangulator/1.0 (self-hosted place search)"
EARTH_RADIUS_M = 6371000.0
METERS_PER_DEGREE = 111320.0


class ProviderError( Exception ):
    """The provider could not answer: a refused key, a quota, no reply."""


@dataclass( frozen=True )
class Area:
    """A box on the map."""

    south: float
    west: float
    north: float
    east: float
    name: str = ""

    @property
    def center( self ) -> tuple[ float , float ]:
        return ( self.south + self.north ) / 2 , ( self.west + self.east ) / 2

    def contains( self , lat: float , lon: float ) -> bool:
        return self.south <= lat <= self.north and self.west <= lon <= self.east

    def covers( self , other: Area ) -> bool:
        return self.south <= other.south and self.west <= other.west and self.north >= other.north and self.east >= other.east

    def quarters( self ) -> list[ Area ]:
        lat , lon = self.center
        return [
            Area( self.south , self.west , lat , lon ) , Area( self.south , lon , lat , self.east ) ,
            Area( lat , self.west , self.north , lon ) , Area( lat , lon , self.north , self.east ) ,
        ]


@dataclass( frozen=True )
class Place:
    id: str
    name: str
    address: str
    lat: float
    lon: float
    # Google's own id for it, from the providers that give one.
    google_place_id: str = ""


@dataclass( frozen=True )
class Found:
    """What a search found. limited: the provider had more than it would
    give, so places in the area may be missing."""

    places: list[ Place ]
    limited: bool = False


@dataclass( frozen=True )
class Ask:
    key: str = field( default="" , repr=False )
    timeout: float = 25.0
    overpass_urls: tuple[ str , ... ] = ()
    app_dir: Path = Path( "." )


def distance( a: Place , b: Place ) -> float:
    return meters( a.lat , a.lon , b.lat , b.lon )


def meters( lat1: float , lon1: float , lat2: float , lon2: float ) -> float:
    """Great-circle distance."""
    one , two = math.radians( lat1 ) , math.radians( lat2 )
    half = math.sin( ( two - one ) / 2 ) ** 2 + math.cos( one ) * math.cos( two ) * math.sin( math.radians( lon2 - lon1 ) / 2 ) ** 2
    return 2 * EARTH_RADIUS_M * math.asin( min( 1.0 , math.sqrt( half ) ) )


def box_around( lat: float , lon: float , half_meters: float , name: str = "" ) -> Area:
    high = half_meters / METERS_PER_DEGREE
    wide = high / max( 0.05 , math.cos( math.radians( lat ) ) )
    return Area( max( -90.0 , lat - high ) , max( -180.0 , lon - wide ) , min( 90.0 , lat + high ) , min( 180.0 , lon + wide ) , name )


def query( params: dict[ str , Any ] ) -> str:
    return urllib.parse.urlencode( params )


def request_json( url: str , * , body: Any = None , form: dict[ str , str ] | None = None , headers: dict[ str , str ] | None = None , timeout: float = 25.0 ) -> Any:
    """GET, or POST when body (JSON) or form is given. An error answer becomes
    a ProviderError with the provider's own words, never the address asked,
    which can hold a key."""
    data = None
    sent = { "User-Agent": USER_AGENT , "Accept": "application/json" }
    if body is not None:
        data = json.dumps( body ).encode( "utf-8" )
        sent[ "Content-Type" ] = "application/json"
    elif form is not None:
        data = urllib.parse.urlencode( form ).encode( "utf-8" )
    sent.update( headers or {} )
    request = urllib.request.Request( url , data=data , headers=sent )
    try:
        with urllib.request.urlopen( request , timeout=timeout ) as response:  # noqa: S310 -- fixed or validated https addresses
            return json.loads( response.read() )
    except urllib.error.HTTPError as error:
        raise ProviderError( _refusal( error ) ) from None
    except TimeoutError:
        raise ProviderError( "no answer in time" ) from None
    except urllib.error.URLError as error:
        raise ProviderError( "no answer in time" if isinstance( error.reason , TimeoutError ) else "could not be reached" ) from None
    except ( OSError , ValueError ):
        raise ProviderError( "sent an answer that could not be read" ) from None


def _refusal( error: urllib.error.HTTPError ) -> str:
    try:
        said = _message( json.loads( error.read()[ :8000 ] ) )
    except ( OSError , ValueError ):
        said = ""
    plain = { 401: "the key was refused" , 403: "the key was refused" , 429: "too many requests; try again soon" }
    plain.update( dict.fromkeys( ( 502 , 503 , 504 ) , "its server is busy; try again soon" ) )
    words = said or plain.get( error.code , "it refused the request" )
    return f"{words} (HTTP {error.code})"


def _message( value: Any ) -> str:
    """The first human message in an error answer, whatever its shape."""
    if isinstance( value , str ):
        return value[ :200 ]
    if isinstance( value , dict ):
        for name in ( "message" , "detail" , "detailedError" , "error" , "errorText" ):
            if value.get( name ):
                return _message( value[ name ] )
    return ""
