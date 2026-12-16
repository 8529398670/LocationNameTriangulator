"""TomTom POI Search: https://developer.tomtom.com/search-api/documentation"""
from __future__ import annotations

import urllib.parse

from app.places.base import Area , Ask , Found , Place , query , request_json

LIMIT = 100


def search( text: str , area: Area , ask: Ask ) -> Found:
    params = query( { "limit": LIMIT , "topLeft": f"{area.north},{area.west}" , "btmRight": f"{area.south},{area.east}" , "key": ask.key } )
    answer = request_json( f"https://api.tomtom.com/search/2/poiSearch/{urllib.parse.quote( text , safe='' )}.json?{params}" , timeout=ask.timeout )
    rows = answer.get( "results" , [] )
    places = []
    for raw in rows:
        spot = raw.get( "position" ) or {}
        if "lat" in spot and "lon" in spot:
            places.append( Place( str( raw.get( "id" , "" ) ) , str( ( raw.get( "poi" ) or {} ).get( "name" , "" ) ) ,
                                  str( ( raw.get( "address" ) or {} ).get( "freeformAddress" , "" ) ) , float( spot[ "lat" ] ) , float( spot[ "lon" ] ) ) )
    return Found( places , limited=len( rows ) >= LIMIT )
